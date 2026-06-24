"""
Patient similarity search using sentence-transformers and FAISS.
Embeds patient prescriptions and finds similar historical cases.
Falls back gracefully if models aren't available.
"""
import os
import json
import logging
import numpy as np
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = None
FAISS_INDEX = None
PATIENT_STORE: List[dict] = []
_model_loaded = False
_faiss_loaded = False
_initialized = False

DEFAULT_INDEX_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data_sources", "processed")
DEFAULT_INDEX_PATH = os.path.join(DEFAULT_INDEX_DIR, "faiss_patients.index")
DEFAULT_STORE_PATH = os.path.join(DEFAULT_INDEX_DIR, "faiss_patients_store.json")


def _get_index_path():
    return os.getenv("FAISS_INDEX_PATH") or DEFAULT_INDEX_PATH


def _get_store_path():
    idx = _get_index_path()
    return idx.replace(".index", "_store.json") if idx.endswith(".index") else idx + "_store.json"


def _get_embedding_model():
    global EMBEDDING_MODEL, _model_loaded
    if EMBEDDING_MODEL is not None:
        return EMBEDDING_MODEL
    try:
        from sentence_transformers import SentenceTransformer
        model_name = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")
        logger.info(f"Loading embedding model: {model_name}...")
        EMBEDDING_MODEL = SentenceTransformer(model_name)
        _model_loaded = True
        dim = getattr(EMBEDDING_MODEL, 'get_embedding_dimension', EMBEDDING_MODEL.get_sentence_embedding_dimension)()
        logger.info(f"Embedding model loaded: {model_name} (dim={dim})")
        return EMBEDDING_MODEL
    except ImportError:
        logger.warning("sentence-transformers not installed. Similarity search disabled.")
        return None
    except Exception as e:
        logger.warning(f"Failed to load embedding model: {e}")
        return None


def _get_faiss():
    global _faiss_loaded
    try:
        import faiss
        _faiss_loaded = True
        return faiss
    except ImportError:
        logger.warning("faiss-cpu not installed. Similarity search disabled.")
        return None


def _prescription_to_text(prescription: dict) -> str:
    parts = []
    if prescription.get("condition"):
        parts.append(f"Diagnosis: {prescription['condition']}")
    if prescription.get("drugs"):
        parts.append(f"Medications: {prescription['drugs']}")
    if prescription.get("age"):
        parts.append(f"Age: {prescription['age']}")
    if prescription.get("sex"):
        parts.append(f"Sex: {prescription['sex']}")
    if prescription.get("allergy"):
        parts.append(f"Allergies: {prescription['allergy']}")
    if prescription.get("dosage"):
        parts.append(f"Dosage: {prescription['dosage']}")
    return ". ".join(parts) if parts else "Unknown prescription"


def initialize_index(patient_records: List[dict]):
    """Build FAISS index from historical patient records (called from MongoDB data)."""
    global FAISS_INDEX, PATIENT_STORE, _initialized

    logger.info(f"Building FAISS index from {len(patient_records)} patient records...")

    model = _get_embedding_model()
    faiss = _get_faiss()
    if model is None:
        logger.error("Cannot build index: embedding model unavailable")
        _initialized = False
        return False
    if faiss is None:
        logger.error("Cannot build index: faiss unavailable")
        _initialized = False
        return False

    texts = [_prescription_to_text(r) for r in patient_records]
    if not texts:
        logger.warning("Cannot build index: no patient records provided")
        _initialized = False
        return False

    embeddings = model.encode(texts, show_progress_bar=False, convert_to_numpy=True)
    dim = embeddings.shape[1]
    logger.info(f"Encoded {len(texts)} records into {dim}-dim embeddings")

    index = faiss.IndexFlatIP(dim)
    faiss.normalize_L2(embeddings)
    index.add(embeddings)

    FAISS_INDEX = index
    PATIENT_STORE = patient_records
    _initialized = True

    index_path = _get_index_path()
    store_path = _get_store_path()
    try:
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        faiss.write_index(index, index_path)
        with open(store_path, "w") as f:
            json.dump(patient_records, f, default=str)
        logger.info(f"Saved FAISS index ({index.ntotal} vectors) to {index_path}")
    except Exception as e:
        logger.warning(f"Could not persist FAISS index to disk: {e}")

    logger.info(f"FAISS index ready: {index.ntotal} records, dim={dim}")
    return True


def load_saved_index() -> bool:
    """Load a previously saved FAISS index from disk."""
    global FAISS_INDEX, PATIENT_STORE, _initialized

    faiss = _get_faiss()
    if faiss is None:
        logger.info("Skipping index load: faiss not available")
        return False

    index_path = _get_index_path()
    store_path = _get_store_path()

    if not os.path.exists(index_path):
        logger.info(f"No saved FAISS index found at {index_path}")
        return False

    try:
        FAISS_INDEX = faiss.read_index(index_path)
        if os.path.exists(store_path):
            with open(store_path, "r") as f:
                PATIENT_STORE = json.load(f)
        _initialized = True
        logger.info(f"Loaded saved FAISS index from {index_path}: {FAISS_INDEX.ntotal} vectors, {len(PATIENT_STORE)} records")
        return True
    except Exception as e:
        logger.warning(f"Failed to load FAISS index from {index_path}: {e}")
        return False


def find_similar_cases(
    prescription: dict,
    top_k: int = None,
) -> List[Dict[str, Any]]:
    """Find similar patient cases for the given prescription."""
    if not _initialized or FAISS_INDEX is None:
        return []

    model = _get_embedding_model()
    faiss = _get_faiss()
    if model is None or faiss is None:
        return []

    top_k = top_k or int(os.getenv("RETRIEVAL_TOP_K", "5"))
    top_k = min(top_k, FAISS_INDEX.ntotal)
    if top_k == 0:
        return []

    query_text = _prescription_to_text(prescription)
    query_vec = model.encode([query_text], convert_to_numpy=True)
    faiss.normalize_L2(query_vec)

    distances, indices = FAISS_INDEX.search(query_vec, top_k)

    results = []
    for dist, idx in zip(distances[0], indices[0]):
        if idx < 0 or idx >= len(PATIENT_STORE):
            continue
        record = PATIENT_STORE[idx]
        results.append({
            "patient_name": record.get("patient_name", "Anonymous"),
            "diagnosis": record.get("condition", "Unknown"),
            "medications": [m.strip() for m in record.get("drugs", "").split(",") if m.strip()],
            "completed": record.get("completed", False),
            "effectiveness": record.get("effectiveness", 0.0),
            "side_effects": [s.strip() for s in record.get("side_effects_reported", "").split(",") if s.strip()],
            "similarity_score": round(float(dist), 3),
        })

    logger.info(f"Similarity search returned {len(results)} results for query: {query_text[:80]}...")
    return results


def get_status() -> dict:
    """Detailed status for health endpoint."""
    return {
        "embedding_model_loaded": _model_loaded,
        "faiss_loaded": _faiss_loaded,
        "index_loaded": _initialized and FAISS_INDEX is not None,
        "records_indexed": FAISS_INDEX.ntotal if FAISS_INDEX is not None else 0,
    }


def is_available() -> bool:
    return _initialized and FAISS_INDEX is not None
