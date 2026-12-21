from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, UploadFile, File, Body
from fastapi.responses import JSONResponse
from schemas.prescription_schema import PrescriptionRequest, PrescriptionResponse
from schemas.schemas import ImageAnalysisRequest, ImageAnalysisResponse, ErrorResponse
from fastapi.middleware.cors import CORSMiddleware
import os
import logging
import uuid
from typing import List

from services.models import (
    age_check,
    sex_check,
    dosage_check,
    frequency_check,
    drugs_check,
    pregnancy_check,
    allergy_check,
    check,
)
from services.image_processor import ImageProcessor
from services.ocr import OCRService
from services.safety import run_safety_assessment
from services.recommendations import generate_recommendation
from services import embeddings

import json
from utils.helpers import load_data

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_required_env = ["OPENAI_API_KEY"]
_missing = [k for k in _required_env if not os.environ.get(k)]
if _missing:
    raise RuntimeError(f"Missing required environment variables: {', '.join(_missing)}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("=== AI Service Startup ===")

    # Eagerly load embedding model so it's ready for first request
    logger.info("Warming up embedding model...")
    embeddings._get_embedding_model()
    embeddings._get_faiss()

    # Try loading a persisted FAISS index
    loaded = embeddings.load_saved_index()
    if loaded:
        logger.info("Startup: FAISS index loaded from disk")
    else:
        logger.info("Startup: No saved FAISS index found — will build on first /build-index call")

    status = embeddings.get_status()
    logger.info(f"Startup status: {status}")
    logger.info("=== AI Service Ready ===")
    yield


app = FastAPI(lifespan=lifespan)

ade, prescription = load_data()
frontend_origin = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

processor = ImageProcessor()
ocr_service = OCRService()


@app.post("/check-prescription", response_model=PrescriptionResponse)
async def check_prescription(request: PrescriptionRequest):
    try:
        new_row = {
            "patient_name": request.patient_name,
            "age": request.age,
            "sex": request.sex,
            "allergy": request.allergy,
            "condition": request.condition,
            "drugs": request.drugs,
            "dosage": request.dosage,
            "frequency": request.frequency,
            "pregnancy_category": request.pregnancy_category,
        }
        prescription.loc[len(prescription)] = new_row
        index = len(prescription) - 1

        age_flag, age_messages = age_check(index, prescription, ade)
        sex_flag, sex_messages = sex_check(index, prescription, ade)
        dosage_flag, dosage_messages = dosage_check(index, prescription, ade)
        frequency_flag, frequency_messages = frequency_check(index, prescription, ade)
        drugs_flag, drugs_messages = drugs_check(index, prescription, ade)
        pregnancy_flag, pregnancy_messages = pregnancy_check(index, prescription, ade)
        allergy_flag, allergy_messages = allergy_check(index, prescription, ade)
        flag = check(index, prescription)

        messages = (
            age_messages + sex_messages + dosage_messages + frequency_messages
            + drugs_messages + pregnancy_messages + allergy_messages
        )

        return PrescriptionResponse(
            age_flag=age_flag,
            sex_flag=sex_flag,
            dosage_flag=dosage_flag,
            frequency_flag=frequency_flag,
            drugs_flag=drugs_flag,
            pregnancy_flag=pregnancy_flag,
            allergy_flag=allergy_flag,
            flag=flag,
            messages=messages,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/check-prescription-v2")
async def check_prescription_v2(request: PrescriptionRequest):
    """Enhanced prescription check with weighted risk scoring and drug facts."""
    try:
        prescription_dict = {
            "patient_name": request.patient_name,
            "age": request.age,
            "sex": request.sex,
            "allergy": request.allergy,
            "condition": request.condition,
            "drugs": request.drugs,
            "dosage": request.dosage,
            "frequency": request.frequency,
            "pregnancy_category": request.pregnancy_category,
            "pregnant": request.pregnancy_category == 1,
        }

        result = run_safety_assessment(prescription_dict)

        similar_cases = embeddings.find_similar_cases(prescription_dict)

        recommendation = generate_recommendation(
            prescription=prescription_dict,
            safety_result=result["safety"],
            drug_facts=result["drug_facts"],
            similar_cases=similar_cases,
        )

        return {
            "safety": result["safety"],
            "drug_facts": result["drug_facts"],
            "similar_cases": similar_cases,
            "recommendation": recommendation,
        }
    except Exception as e:
        logger.error(f"Error in v2 check: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/analyze-file")
async def analyze_uploaded_file(file: UploadFile = File(...)):
    try:
        processor = ImageProcessor()
        markdown_result = await processor.process_uploaded_file(file)
        json_result = processor.generate_json(markdown_result)
        return {"markdown_output": markdown_result, "json_output": json_result}
    except Exception as e:
        logger.error(f"Error in endpoint: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/analyze-file-v2")
async def analyze_uploaded_file_v2(file: UploadFile = File(...)):
    """Enhanced OCR with per-field confidence and uncertain field detection."""
    try:
        file_bytes = await file.read()
        result = await ocr_service.extract_prescription(file_bytes, file.content_type)
        return result
    except Exception as e:
        logger.error(f"Error in v2 OCR: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/full-analysis")
async def full_analysis(file: UploadFile = File(...)):
    """End-to-end: OCR → safety check → similar cases → recommendation."""
    try:
        file_bytes = await file.read()
        ocr_result = await ocr_service.extract_prescription(file_bytes, file.content_type)

        prescription_data = dict(ocr_result["json_output"])
        prescription_data.setdefault("pregnant", prescription_data.get("pregnancy_category") == 1)

        safety_result = run_safety_assessment(prescription_data)

        similar_cases = embeddings.find_similar_cases(prescription_data)

        recommendation = generate_recommendation(
            prescription=prescription_data,
            safety_result=safety_result["safety"],
            drug_facts=safety_result["drug_facts"],
            similar_cases=similar_cases,
        )

        return {
            "ocr": ocr_result,
            "safety": safety_result["safety"],
            "drug_facts": safety_result["drug_facts"],
            "similar_cases": similar_cases,
            "recommendation": recommendation,
        }
    except Exception as e:
        logger.error(f"Error in full analysis: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/build-index")
async def build_similarity_index(records: List[dict] = Body(...)):
    """Build FAISS index from patient records (called by backend with MongoDB data)."""
    try:
        logger.info(f"/build-index called with {len(records)} records")
        if not records:
            return {"status": "skipped", "reason": "empty records list"}
        success = embeddings.initialize_index(records)
        status = embeddings.get_status()
        if success:
            return {"status": "ok", **status}
        return {"status": "unavailable", "reason": "sentence-transformers or faiss not installed", **status}
    except Exception as e:
        logger.error(f"Error building index: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/seed-index")
async def seed_index_from_backend(records: List[dict] = Body(...)):
    """Called by backend on startup to pre-populate the FAISS index.
    Same as /build-index but with a distinct name for clarity."""
    return await build_similarity_index(records)


@app.post("/analyze-url", response_model=ImageAnalysisResponse)
async def analyze_image_url(request: ImageAnalysisRequest):
    try:
        temp_path = f"temp/{uuid.uuid4()}.jpg"
        processor._download_image(request.image_url, temp_path)
        markdown_result = processor.analyze_image(temp_path, request.prompt)
        json_result = processor.generate_json(markdown_result)
        os.remove(temp_path)
        return {"markdown_output": markdown_result, "json_output": json_result}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/health")
def health_check():
    status = embeddings.get_status()
    return {
        "status": "ok",
        "service": "ai",
        **status,
    }


@app.get("/")
def read_root():
    return {"message": "Medical Image Processor API"}
