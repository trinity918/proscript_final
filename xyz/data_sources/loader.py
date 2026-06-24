"""
Loads processed datasets into memory for fast retrieval.
Falls back to the existing ade.csv if OpenFDA data hasn't been downloaded yet.
"""
import os
import json
import logging
from .config import PROCESSED_DIR, DatasetInfo

logger = logging.getLogger(__name__)

_cache = {}


def _load_json(filename):
    if filename in _cache:
        return _cache[filename]
    path = os.path.join(PROCESSED_DIR, filename)
    if not os.path.exists(path):
        logger.warning(f"{filename} not found. Run ingestion first: python -m data_sources.run_ingestion")
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    _cache[filename] = data
    return data


def load_drug_labels():
    return _load_json(DatasetInfo.DRUG_LABELS)


def load_adverse_events():
    return _load_json(DatasetInfo.ADVERSE_EVENTS)


def load_drug_interactions():
    return _load_json(DatasetInfo.DRUG_INTERACTIONS)


def load_drug_name_index():
    return _load_json(DatasetInfo.DRUG_NAME_INDEX)


def resolve_drug_name(name):
    index = load_drug_name_index()
    if not index:
        return name.lower().strip()
    normalized = name.lower().strip()
    matches = index.get(normalized, [])
    if matches:
        return matches[0]
    for key, values in index.items():
        if key.startswith(normalized + " ") or normalized.startswith(key + " "):
            return values[0]
    return normalized


def get_drug_info(drug_name):
    resolved = resolve_drug_name(drug_name)
    labels = load_drug_labels()
    for label in labels:
        if label["generic_name"] == resolved:
            return label
    return None


def get_drug_adverse_events(drug_name):
    resolved = resolve_drug_name(drug_name)
    events = load_adverse_events()
    for entry in events:
        if entry["drug_name"] == resolved:
            return entry
    return None


def get_drug_interactions_for(drug_name):
    resolved = resolve_drug_name(drug_name)
    interactions = load_drug_interactions()
    return [i for i in interactions if resolved in (i["drug_a"], i["drug_b"])]


def get_pairwise_interaction(drug_a, drug_b):
    a = resolve_drug_name(drug_a)
    b = resolve_drug_name(drug_b)
    pair = tuple(sorted([a, b]))
    interactions = load_drug_interactions()
    for i in interactions:
        if tuple(sorted([i["drug_a"], i["drug_b"]])) == pair:
            return i
    return None


def dataset_stats():
    labels = load_drug_labels()
    events = load_adverse_events()
    interactions = load_drug_interactions()
    total_adverse_reports = sum(e.get("total_reports", 0) for e in events)

    return {
        "drugs_indexed": len(labels),
        "adverse_event_drugs": len(events),
        "total_adverse_reports": total_adverse_reports,
        "drug_interactions": len(interactions),
        "data_available": len(labels) > 0,
    }
