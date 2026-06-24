"""
FAISS recommendation QUALITY audit (live path).
Does NOT test infrastructure. Evaluates clinical relevance of FAISS-sourced
safer_alternatives only.

Run with the app venv:  ./venv/Scripts/python.exe faiss_quality_audit.py
"""
from dotenv import load_dotenv
load_dotenv()

import sys, json, re
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import services.embeddings as emb
from services.safety import run_safety_assessment
from services.recommendations import generate_recommendation

# Same 20-case suite as audit_runner_v4.py, inlined to avoid import side effects.
TESTS = [
    {"name": "01_penicillin_allergy_amox", "rx": {"drugs": "amoxicillin", "dosage": "500", "frequency": "3", "age": 30, "sex": "male", "allergy": "penicillin", "pregnant": False, "condition": "Upper Respiratory Infection"}},
    {"name": "02_warfarin_aspirin", "rx": {"drugs": "warfarin,aspirin", "dosage": "5,75", "frequency": "1,1", "age": 65, "sex": "male", "allergy": "", "pregnant": False, "condition": "Atrial Fibrillation"}},
    {"name": "03_simvastatin_amlodipine", "rx": {"drugs": "simvastatin,amlodipine", "dosage": "40,5", "frequency": "1,1", "age": 55, "sex": "male", "allergy": "", "pregnant": False, "condition": "Hyperlipidemia"}},
    {"name": "04_isotretinoin_pregnant", "rx": {"drugs": "isotretinoin", "dosage": "40", "frequency": "2", "age": 25, "sex": "female", "allergy": "", "pregnant": True, "condition": "Acne"}},
    {"name": "05_amox_5000mg", "rx": {"drugs": "amoxicillin", "dosage": "5000", "frequency": "3", "age": 30, "sex": "male", "allergy": "", "pregnant": False, "condition": "Upper Respiratory Infection"}},
    {"name": "06_safe_amox_500", "rx": {"drugs": "amoxicillin", "dosage": "500", "frequency": "3", "age": 30, "sex": "male", "allergy": "", "pregnant": False, "condition": "Upper Respiratory Infection"}},
    {"name": "07_metformin", "rx": {"drugs": "metformin", "dosage": "500", "frequency": "2", "age": 45, "sex": "female", "allergy": "", "pregnant": False, "condition": "Diabetes"}},
    {"name": "08_atorvastatin", "rx": {"drugs": "atorvastatin", "dosage": "20", "frequency": "1", "age": 52, "sex": "female", "allergy": "penicillin", "pregnant": False, "condition": "Hyperlipidemia"}},
    {"name": "09_lisinopril_hctz", "rx": {"drugs": "lisinopril,hydrochlorothiazide", "dosage": "10,25", "frequency": "1,1", "age": 62, "sex": "male", "allergy": "ibuprofen", "pregnant": False, "condition": "Hypertension"}},
    {"name": "10_doxycycline", "rx": {"drugs": "doxycycline", "dosage": "100", "frequency": "2", "age": 19, "sex": "male", "allergy": "", "pregnant": False, "condition": "Acne"}},
    {"name": "11_sumatriptan_propranolol", "rx": {"drugs": "sumatriptan,propranolol", "dosage": "50,40", "frequency": "1,2", "age": 35, "sex": "male", "allergy": "", "pregnant": False, "condition": "Migraine"}},
    {"name": "12_levothyroxine", "rx": {"drugs": "levothyroxine", "dosage": "50", "frequency": "1", "age": 42, "sex": "female", "allergy": "", "pregnant": False, "condition": "Hypothyroidism"}},
    {"name": "13_omeprazole", "rx": {"drugs": "omeprazole", "dosage": "20", "frequency": "1", "age": 50, "sex": "male", "allergy": "", "pregnant": False, "condition": "GERD"}},
    {"name": "14_gabapentin", "rx": {"drugs": "gabapentin", "dosage": "300", "frequency": "3", "age": 60, "sex": "female", "allergy": "", "pregnant": False, "condition": "Neuropathic Pain"}},
    {"name": "15_sulfa_allergy", "rx": {"drugs": "sulfamethoxazole", "dosage": "800", "frequency": "2", "age": 40, "sex": "male", "allergy": "sulfa", "pregnant": False, "condition": "Urinary Tract Infection"}},
    {"name": "16_pregnant_metformin", "rx": {"drugs": "metformin", "dosage": "500", "frequency": "2", "age": 30, "sex": "female", "allergy": "", "pregnant": True, "condition": "Diabetes"}},
    {"name": "17_elderly_polypharm", "rx": {"drugs": "lisinopril,metformin,atorvastatin", "dosage": "10,500,20", "frequency": "1,2,1", "age": 75, "sex": "male", "allergy": "", "pregnant": False, "condition": "Hypertension"}},
    {"name": "18_cetirizine", "rx": {"drugs": "cetirizine", "dosage": "10", "frequency": "1", "age": 28, "sex": "female", "allergy": "", "pregnant": False, "condition": "Allergic Rhinitis"}},
    {"name": "19_aspirin_ibu_allergy", "rx": {"drugs": "aspirin", "dosage": "75", "frequency": "1", "age": 55, "sex": "male", "allergy": "ibuprofen", "pregnant": False, "condition": "Angina"}},
    {"name": "20_ferrous_vitc", "rx": {"drugs": "ferrous sulfate,vitamin c", "dosage": "65,250", "frequency": "3,1", "age": 31, "sex": "female", "allergy": "", "pregnant": False, "condition": "Anemia"}},
]


def toks(s):
    return {w for w in re.findall(r"[a-z]{4,}", str(s).lower())}


def overlap_pct(a, b):
    """Overlap coefficient: |A∩B| / min(|A|,|B|)  (0..100)."""
    a, b = set(a), set(b)
    if not a or not b:
        return 0
    return round(100 * len(a & b) / min(len(a), len(b)))


def jaccard_pct(a, b):
    a, b = set(a), set(b)
    if not a and not b:
        return 0
    return round(100 * len(a & b) / len(a | b))


def norm_meds(meds):
    return {m.strip().lower() for m in meds if m.strip()}


def main():
    assert emb.load_saved_index(), "index failed to load"

    rows = []
    for t in TESTS:
        rx = t["rx"]
        safety = run_safety_assessment(rx)
        cases = emb.find_similar_cases(rx)
        rec = generate_recommendation(
            prescription=rx,
            safety_result=safety["safety"],
            drug_facts=safety["drug_facts"],
            similar_cases=cases,
        )
        # index retrieved cases by patient name for lookup
        by_patient = {c["patient_name"]: c for c in cases}

        rx_drugs = norm_meds(rx.get("drugs", "").split(","))
        rx_cond = rx.get("condition", "")

        for alt in rec.get("safer_alternatives", []):
            if alt.get("source_type") != "faiss":
                continue
            # evidence_sources: ["faiss:similar_case:<patient>:<diagnosis>"]
            src = alt["evidence_sources"][0]
            _, _, patient, diagnosis = src.split(":", 3)
            case = by_patient.get(patient, {})
            case_meds = norm_meds(case.get("medications", []))
            rows.append({
                "case": t["name"],
                "rx_condition": rx_cond,
                "rx_drugs": sorted(rx_drugs),
                "alternative": alt["text"],
                "from_patient": patient,
                "patient_diagnosis": diagnosis,
                "diagnosis_match_pct": overlap_pct(toks(rx_cond), toks(diagnosis)),
                "med_overlap_pct": overlap_pct(rx_drugs, case_meds),
                "patient_meds": sorted(case_meds),
                "case_effectiveness": case.get("effectiveness"),
                "case_completed": case.get("completed"),
                "similarity": case.get("similarity_score"),
            })

    print(f"TOTAL FAISS-sourced alternatives (live, condition-filtered): {len(rows)}\n")
    print(f"{'case':<26}{'alt':<16}{'from':<16}{'dxMatch':>8}{'medOvlp':>8}{'sim':>7}")
    for r in rows:
        print(f"{r['case']:<26}{r['alternative']:<16}{r['from_patient'].split()[0]:<16}"
              f"{r['diagnosis_match_pct']:>7}%{r['med_overlap_pct']:>7}%{r['similarity']:>7}")

    with open("faiss_quality_audit.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, default=str)
    print("\nsaved faiss_quality_audit.json")


if __name__ == "__main__":
    main()
