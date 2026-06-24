"""
Honest safety assessment using rule-based checks against ade.csv
and OpenFDA data, with weighted risk scoring.
"""
import os
import re
import logging
import pandas as pd
from typing import List, Tuple, Dict, Any
from data_sources.loader import (
    get_drug_info,
    get_drug_adverse_events,
    get_pairwise_interaction,
    get_drug_interactions_for,
)

logger = logging.getLogger(__name__)

ADE_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "ade.csv")

SEVERITY_WEIGHTS = {
    "none": 0.0,
    "low": 0.15,
    "moderate": 0.35,
    "high": 0.65,
    "critical": 1.0,
}

CHECK_WEIGHTS = {
    "age_check": 0.10,
    "sex_check": 0.05,
    "dosage_check": 0.10,
    "frequency_check": 0.10,
    "drug_interaction_check": 0.25,
    "pregnancy_check": 0.20,
    "allergy_check": 0.20,
}

ALLERGY_CROSS_REACTIVITY = {
    "penicillin": ["amoxicillin", "ampicillin", "piperacillin", "nafcillin",
                   "oxacillin", "dicloxacillin", "penicillin"],
    "sulfa": ["sulfamethoxazole", "sulfasalazine", "sulfadiazine"],
    "cephalosporin": ["cephalexin", "cefazolin", "ceftriaxone", "cefdinir",
                      "cefuroxime", "cefepime"],
}


def _load_ade():
    if not os.path.exists(ADE_PATH):
        logger.warning("ade.csv not found")
        return pd.DataFrame()
    return pd.read_csv(ADE_PATH)


def age_check(prescription: dict, ade: pd.DataFrame) -> dict:
    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    age = prescription.get("age", 0)
    flagged = []

    for drug in drugs:
        row = ade[ade["drug_name"] == drug]
        if row.empty:
            continue
        min_age = row["min_age_limit"].values[0]
        max_age = row["max_age_limit"].values[0]
        if not (min_age <= age <= max_age):
            flagged.append(f"{drug} not recommended for age {age} (range: {min_age}-{max_age})")

    if not flagged:
        return {"check_name": "age_check", "flag": False, "severity": "none",
                "message": "All drugs appropriate for patient age", "source": "rule_based:ade.csv"}
    severity = "high" if len(flagged) > 1 else "moderate"
    return {"check_name": "age_check", "flag": True, "severity": severity,
            "message": "; ".join(flagged), "source": "rule_based:ade.csv"}


def sex_check(prescription: dict, ade: pd.DataFrame) -> dict:
    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    sex = prescription.get("sex", "unknown").strip().lower()
    flagged = []

    for drug in drugs:
        row = ade[ade["drug_name"] == drug]
        if row.empty:
            continue
        drug_sex = row["sex"].values[0].strip().lower()
        if drug_sex != "all" and drug_sex != sex:
            flagged.append(f"{drug} not recommended for {sex} patients")

    if not flagged:
        return {"check_name": "sex_check", "flag": False, "severity": "none",
                "message": "All drugs appropriate for patient sex", "source": "rule_based:ade.csv"}
    return {"check_name": "sex_check", "flag": True, "severity": "moderate",
            "message": "; ".join(flagged), "source": "rule_based:ade.csv"}


def dosage_check(prescription: dict, ade: pd.DataFrame) -> dict:
    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    dosages_raw = prescription.get("dosage", "").split(",")
    flagged = []
    max_ratio = 0.0

    for i, drug in enumerate(drugs):
        row = ade[ade["drug_name"] == drug]
        if row.empty or i >= len(dosages_raw):
            continue
        try:
            max_dosage = float(row["dosage"].values[0])
            patient_dosage = float(dosages_raw[i].strip())
        except (ValueError, IndexError):
            continue
        if max_dosage <= 0:
            continue
        ratio = patient_dosage / max_dosage
        if ratio > 1.0:
            max_ratio = max(max_ratio, ratio)
            flagged.append(f"{drug}: prescribed {patient_dosage}mg vs ade.csv reference {max_dosage}mg ({ratio:.1f}x)")

    if not flagged:
        return {"check_name": "dosage_check", "flag": False, "severity": "none",
                "message": "All dosages within ade.csv reference range",
                "source": "rule_based:ade.csv", "confidence": "low"}
    if max_ratio >= 100:
        severity = "critical"
    elif max_ratio >= 10:
        severity = "high"
    elif max_ratio >= 5:
        severity = "moderate"
    else:
        severity = "low"
    return {"check_name": "dosage_check", "flag": True, "severity": severity,
            "message": "; ".join(flagged),
            "source": "rule_based:ade.csv", "confidence": "low"}


def frequency_check(prescription: dict, ade: pd.DataFrame) -> dict:
    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    freqs_raw = prescription.get("frequency", "").split(",")
    flagged = []
    max_ratio = 0.0

    for i, drug in enumerate(drugs):
        row = ade[ade["drug_name"] == drug]
        if row.empty or i >= len(freqs_raw):
            continue
        try:
            rec_freq = int(row["frequency"].values[0])
            patient_freq = int(freqs_raw[i].strip())
        except (ValueError, IndexError):
            continue
        if rec_freq <= 0:
            continue
        ratio = patient_freq / rec_freq
        if ratio > 1.0:
            max_ratio = max(max_ratio, ratio)
            flagged.append(f"{drug}: {patient_freq}x/day vs ade.csv reference {rec_freq}x/day ({ratio:.1f}x)")

    if not flagged:
        return {"check_name": "frequency_check", "flag": False, "severity": "none",
                "message": "All frequencies within ade.csv reference range",
                "source": "rule_based:ade.csv", "confidence": "low"}
    if max_ratio >= 5:
        severity = "high"
    elif max_ratio >= 3:
        severity = "moderate"
    else:
        severity = "low"
    return {"check_name": "frequency_check", "flag": True, "severity": severity,
            "message": "; ".join(flagged),
            "source": "rule_based:ade.csv", "confidence": "low"}


def drug_interaction_check(prescription: dict, ade: pd.DataFrame) -> dict:
    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    flagged = []

    for i, drug_a in enumerate(drugs):
        for j in range(i + 1, len(drugs)):
            drug_b = drugs[j]
            interaction = get_pairwise_interaction(drug_a, drug_b)
            if interaction:
                sev = interaction.get("severity", "unknown")
                desc = interaction.get("description", "Interaction detected")
                flagged.append(f"{drug_a} + {drug_b}: {desc} (severity: {sev})")

    source = "rule_based:openfda_interactions"
    if not flagged:
        # Fallback: use the old CSV-based similarity check
        ade_flagged = _csv_drug_compatibility(drugs, ade)
        if ade_flagged:
            flagged = ade_flagged
            source = "rule_based:ade.csv"

    if not flagged:
        return {"check_name": "drug_interaction_check", "flag": False, "severity": "none",
                "message": "No known drug interactions detected", "source": source}

    severity = "high"
    severe_keywords = ["severe", "contraindicated", "fatal", "death", "bleeding",
                       "hemorrhag", "do not use", "do not co-administer"]
    for msg in flagged:
        msg_lower = msg.lower()
        if any(kw in msg_lower for kw in severe_keywords):
            severity = "critical"
            break
    if len(flagged) > 1 and severity != "critical":
        severity = "critical"
    return {"check_name": "drug_interaction_check", "flag": True, "severity": severity,
            "message": "; ".join(flagged), "source": source}


def _csv_drug_compatibility(drugs: list, ade: pd.DataFrame, threshold=50) -> list:
    flagged = []
    for i, d1 in enumerate(drugs):
        r1 = ade[ade["drug_name"] == d1]
        if r1.empty:
            continue
        r1 = r1.iloc[0]
        for j in range(i + 1, len(drugs)):
            d2 = drugs[j]
            r2 = ade[ade["drug_name"] == d2]
            if r2.empty:
                continue
            r2 = r2.iloc[0]
            score = 0
            if r1["medical_condition"] == r2["medical_condition"]:
                score += 25
            if r1["side_effects"] == r2["side_effects"]:
                score += 15
            if r1["drug_classes"] == r2["drug_classes"]:
                score += 15
            if r1["pregnancy_category"] == r2["pregnancy_category"]:
                score += 10
            if r1["alcohol"] == r2["alcohol"]:
                score += 10
            if abs(r1["min_age_limit"] - r2["min_age_limit"]) <= 2:
                score += 10
            if abs(r1["max_age_limit"] - r2["max_age_limit"]) <= 2:
                score += 10
            if r1["sex"] == r2["sex"]:
                score += 5
            if score < threshold:
                flagged.append(f"{d1} and {d2} may be incompatible (similarity score: {score}/100)")
    return flagged


def pregnancy_check(prescription: dict, ade: pd.DataFrame) -> dict:
    is_pregnant = prescription.get("pregnant", False)
    if not is_pregnant:
        return {"check_name": "pregnancy_check", "flag": False, "severity": "none",
                "message": "Patient not pregnant", "source": "rule_based"}

    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    flagged = []
    max_severity = "none"

    category_x_pattern = re.compile(r"category\s*x", re.IGNORECASE)
    contraindicated_pattern = re.compile(
        r"(contraindicated.*pregnan|pregnan.*contraindicated|must\s+not\s+be\s+used.*pregnan"
        r"|do\s+not\s+use.*pregnan|pregnan.*do\s+not|should\s+not.*pregnan.*women)", re.IGNORECASE
    )

    for drug in drugs:
        info = get_drug_info(drug)
        if info:
            preg_text = (info.get("pregnancy_warning") or "").lower()
            contra_text = (info.get("contraindications") or "").lower()
            warn_text = (info.get("warnings") or "").lower()
            combined = preg_text + " " + contra_text + " " + warn_text

            if category_x_pattern.search(combined) or contraindicated_pattern.search(combined):
                flagged.append(f"{drug}: CONTRAINDICATED in pregnancy (OpenFDA: pregnancy Category X or equivalent)")
                max_severity = "critical"
            elif "pregnan" in combined and any(w in combined for w in ["risk", "harm", "fetal", "teratogenic"]):
                flagged.append(f"{drug}: pregnancy risk noted in OpenFDA labeling")
                if max_severity != "critical":
                    max_severity = "high"

    if not flagged:
        return {"check_name": "pregnancy_check", "flag": False, "severity": "none",
                "message": "No pregnancy contraindications found in OpenFDA data",
                "source": "rule_based:openfda"}
    return {"check_name": "pregnancy_check", "flag": True, "severity": max_severity,
            "message": "; ".join(flagged), "source": "rule_based:openfda"}


def allergy_check_rule_based(prescription: dict, ade: pd.DataFrame) -> dict:
    """Allergy check using OpenFDA contraindications/warnings + cross-reactivity."""
    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    allergies_raw = prescription.get("allergy", "")
    if not allergies_raw:
        return {"check_name": "allergy_check", "flag": False, "severity": "none",
                "message": "No allergies reported", "source": "rule_based"}

    allergy_keywords = {a.strip().lower() for a in allergies_raw.split(",") if a.strip()}
    flagged = []

    expanded_allergies = set(allergy_keywords)
    for allergy in allergy_keywords:
        for group, members in ALLERGY_CROSS_REACTIVITY.items():
            if allergy == group or allergy in members:
                expanded_allergies.add(group)
                expanded_allergies.update(members)

    for drug in drugs:
        drug_lower = drug.lower()
        if drug_lower in expanded_allergies:
            flagged.append(
                f"{drug}: patient allergic to {', '.join(allergy_keywords)} — "
                f"{drug} belongs to same drug class (cross-reactivity risk)"
            )
            continue

        info = get_drug_info(drug)
        if info:
            contra = (info.get("contraindications") or "").lower()
            warnings = (info.get("warnings") or "").lower()
            combined = contra + " " + warnings
            for allergy in expanded_allergies:
                if allergy in combined:
                    source_field = "contraindications" if allergy in contra else "warnings"
                    flagged.append(
                        f"{drug}: OpenFDA {source_field} mentions '{allergy}' — "
                        f"patient has {', '.join(allergy_keywords)} allergy"
                    )
                    break

        row = ade[ade["drug_name"] == drug]
        if not row.empty and drug not in [f.split(":")[0] for f in flagged]:
            side_effects = str(row["side_effects"].values[0]).lower()
            for allergy in allergy_keywords:
                if allergy in side_effects:
                    flagged.append(f"{drug}: ade.csv side effects mention '{allergy}' matching patient allergy")

    if not flagged:
        return {"check_name": "allergy_check", "flag": False, "severity": "none",
                "message": "No allergy contraindications found",
                "source": "rule_based:openfda+ade.csv"}
    return {"check_name": "allergy_check", "flag": True, "severity": "critical",
            "message": "; ".join(flagged),
            "source": "rule_based:openfda+ade.csv"}


def get_drug_facts(prescription: dict) -> List[Dict[str, Any]]:
    """Retrieve OpenFDA drug facts for each prescribed drug."""
    drugs = [d.strip() for d in prescription.get("drugs", "").split(",") if d.strip()]
    facts = []
    for drug in drugs:
        info = get_drug_info(drug)
        adverse = get_drug_adverse_events(drug)
        interactions = get_drug_interactions_for(drug)
        facts.append({
            "drug_name": drug,
            "openfda_label": info,
            "adverse_events": adverse,
            "known_interactions": interactions[:5] if interactions else [],
            "data_source": "openfda" if info else "not_found",
        })
    return facts


def run_safety_assessment(prescription: dict) -> dict:
    """Run all rule-based checks and compute weighted risk score."""
    ade = _load_ade()

    checks = [
        age_check(prescription, ade),
        sex_check(prescription, ade),
        dosage_check(prescription, ade),
        frequency_check(prescription, ade),
        drug_interaction_check(prescription, ade),
        pregnancy_check(prescription, ade),
        allergy_check_rule_based(prescription, ade),
    ]

    check_weight_map = {
        "age_check": CHECK_WEIGHTS["age_check"],
        "sex_check": CHECK_WEIGHTS["sex_check"],
        "dosage_check": CHECK_WEIGHTS["dosage_check"],
        "frequency_check": CHECK_WEIGHTS["frequency_check"],
        "drug_interaction_check": CHECK_WEIGHTS["drug_interaction_check"],
        "pregnancy_check": CHECK_WEIGHTS["pregnancy_check"],
        "allergy_check": CHECK_WEIGHTS["allergy_check"],
    }

    weighted_score = 0.0
    for finding in checks:
        weight = check_weight_map.get(finding["check_name"], 0.1)
        severity_val = SEVERITY_WEIGHTS.get(finding["severity"], 0.0)
        weighted_score += weight * severity_val

    weighted_score = min(1.0, weighted_score)

    if weighted_score <= 0.1:
        risk_level = "safe"
    elif weighted_score <= 0.3:
        risk_level = "low"
    elif weighted_score <= 0.55:
        risk_level = "moderate"
    elif weighted_score <= 0.8:
        risk_level = "high"
    else:
        risk_level = "critical"

    SAFETY_CRITICAL_CHECKS = {"pregnancy_check", "allergy_check", "drug_interaction_check"}
    for finding in checks:
        if finding["check_name"] in SAFETY_CRITICAL_CHECKS and finding["severity"] == "critical":
            if risk_level in ("safe", "low", "moderate"):
                risk_level = "high"
                weighted_score = max(weighted_score, 0.75)
            break

    flagged = [c for c in checks if c["flag"]]
    if not flagged:
        explanation = "All rule-based safety checks passed. No concerns detected."
    else:
        parts = [f"- {c['check_name']}: {c['message']}" for c in flagged]
        explanation = f"Found {len(flagged)} concern(s):\n" + "\n".join(parts)

    drug_facts = get_drug_facts(prescription)

    return {
        "safety": {
            "rule_findings": checks,
            "weighted_risk_score": round(weighted_score, 3),
            "risk_level": risk_level,
            "risk_explanation": explanation,
        },
        "drug_facts": drug_facts,
    }
