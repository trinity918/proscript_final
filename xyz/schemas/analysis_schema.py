from pydantic import BaseModel
from typing import Optional, List, Dict, Any


class RuleBasedFinding(BaseModel):
    check_name: str
    flag: bool
    severity: str  # "none", "low", "moderate", "high", "critical"
    message: str
    source: str = "rule_based"


class SafetyResult(BaseModel):
    rule_findings: List[RuleBasedFinding]
    weighted_risk_score: float  # 0.0 to 1.0
    risk_level: str  # "safe", "low", "moderate", "high", "critical"
    risk_explanation: str


class SimilarCase(BaseModel):
    patient_name: str
    diagnosis: str
    medications: List[str]
    effectiveness: float
    side_effects: List[str]
    similarity_score: float


class AIRecommendation(BaseModel):
    risk_summary: str
    safer_alternatives: List[str]
    monitoring_suggestions: List[str]
    follow_up_questions: List[str]
    rationale: str
    evidence_used: List[str]
    source: str = "llm_generated"


class FullAnalysisResult(BaseModel):
    safety: SafetyResult
    similar_cases: List[SimilarCase]
    recommendation: Optional[AIRecommendation] = None
    drug_facts: List[Dict[str, Any]] = []
