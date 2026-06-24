"""
Prescription OCR extraction with confidence scoring.
Uses GPT-4o vision for image-to-structured-data extraction.
"""
import os
import json
import base64
import imghdr
import logging
import openai
from io import BytesIO
from PIL import Image

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """You are a medical prescription extraction system. Analyze this prescription image carefully.

Extract ALL medical information into this EXACT JSON format:

{
  "patient_name": {"value": "...", "confidence": "high|medium|low"},
  "age": {"value": 0, "confidence": "high|medium|low"},
  "sex": {"value": "male|female|unknown", "confidence": "high|medium|low"},
  "allergy": {"value": "comma,separated,list or empty string", "confidence": "high|medium|low"},
  "condition": {"value": "primary diagnosis", "confidence": "high|medium|low"},
  "drugs": {"value": "medication1,medication2", "confidence": "high|medium|low"},
  "dosage": {"value": "100,50", "confidence": "high|medium|low"},
  "frequency": {"value": "2,1", "confidence": "high|medium|low"},
  "pregnancy_category": {"value": 0, "confidence": "high|medium|low"},
  "warnings": ["list of any warnings, illegible sections, or ambiguous content"]
}

CRITICAL RULES:
1. If text is illegible or unclear, set confidence to "low" and note it in warnings.
2. NEVER invent or guess missing values. Use empty string or 0 for genuinely missing fields.
3. If a drug name is partially readable, include your best reading and set confidence to "medium".
4. For dosages: extract numerical values in mg only.
5. For frequency: extract as number of times per day.
6. Preserve the original text even if misspelled — do not auto-correct drug names.
7. Flag any section where handwriting is ambiguous in the warnings array.
8. Return ONLY valid JSON. No additional text."""

MARKDOWN_PROMPT = """Convert this medical prescription image into detailed Markdown format.
Preserve ALL text exactly as written, including:
- Patient information
- Doctor information
- All medications with dosages
- Any handwritten notes
- Signatures or stamps
Mark any illegible sections with [ILLEGIBLE] and uncertain readings with [UNCERTAIN: best guess].
Do not omit or summarize any content."""


class OCRService:
    def __init__(self):
        self.client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self.model = os.getenv("MODEL_NAME", "gpt-4o")

    async def extract_prescription(self, file_bytes: bytes, mime_type: str = None):
        if not mime_type:
            img_format = imghdr.what(None, h=file_bytes)
            mime_type = f"image/{img_format}" if img_format else "image/jpeg"

        base64_image = base64.b64encode(file_bytes).decode("utf-8")

        markdown_response = self.client.chat.completions.create(
            model=self.model,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": MARKDOWN_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_image}"}},
                ],
            }],
            max_tokens=2000,
        )
        markdown_output = markdown_response.choices[0].message.content.strip()

        structured_response = self.client.chat.completions.create(
            model=self.model,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "text", "text": EXTRACTION_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_image}"}},
                ],
            }],
            response_format={"type": "json_object"},
            max_tokens=2000,
        )
        raw_json = json.loads(structured_response.choices[0].message.content)

        return self._build_result(markdown_output, raw_json)

    def _build_result(self, markdown_output, raw_json):
        warnings = raw_json.pop("warnings", [])
        field_confidence = {}
        json_output = {}
        uncertain_fields = []

        for field, val in raw_json.items():
            if isinstance(val, dict) and "value" in val:
                json_output[field] = val["value"]
                conf = val.get("confidence", "medium")
                field_confidence[field] = {
                    "value": str(val["value"]),
                    "confidence": conf,
                    "uncertain": conf == "low",
                    "note": None,
                }
                if conf == "low":
                    uncertain_fields.append(field)
                    warnings.append(f"Field '{field}' has low confidence extraction")
            else:
                json_output[field] = val
                field_confidence[field] = {
                    "value": str(val),
                    "confidence": "medium",
                    "uncertain": False,
                    "note": None,
                }

        return {
            "markdown_output": markdown_output,
            "json_output": json_output,
            "field_confidence": field_confidence,
            "uncertain_fields": uncertain_fields,
            "warnings": warnings,
            "raw_text": markdown_output,
        }
