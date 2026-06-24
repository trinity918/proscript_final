from pydantic import BaseModel
from typing import Optional, Dict, List


class FieldConfidence(BaseModel):
    value: str
    confidence: str  # "high", "medium", "low"
    uncertain: bool = False
    note: Optional[str] = None


class OCRResult(BaseModel):
    markdown_output: str
    json_output: dict
    field_confidence: Dict[str, FieldConfidence]
    uncertain_fields: List[str]
    warnings: List[str]
    raw_text: Optional[str] = None
