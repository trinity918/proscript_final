"""One-shot audit script: runs 20 prescriptions through both LLM and fallback paths."""
from dotenv import load_dotenv
load_dotenv()

import sys, io, json, traceback
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from services.safety import run_safety_assessment
from services.recommendations import generate_recommendation, _fallback_recommendation

TESTS = [
    {"name": "01_penicillin_allergy_amox", "rx": {"drugs": "amoxicillin", "dosage": "500", "frequency": "3", "age": 30, "sex": "male", "allergy": "penicillin", "pregnant": False, "condition": "Upper Respiratory Infection"}},
    {"name": "02_warfarin_aspirin", "rx": {"drugs": "warfarin,aspirin", "dosage": "5,75", "frequency": "1,1", "age": 65, "sex": "male", "allergy": "", "pregnant": False, "condition": "Atrial Fibrillation"}},
    {"name": "03_simvastatin_amlodipine", "rx": {"drugs": "simvastatin,amlodipine", "dosage": "40,5", "frequency": "1,1", "age": 55, "sex": "male", "allergy": "", "pregnant": False, "condition": "Hyperlipidemia"}},
    {"name": "04_isotretinoin_pregnant", "rx": {"drugs": "isotretinoin", "dosage": "40", "frequency": "2", "age": 25, "sex": "female", "allergy": "", "pregnant": True, "condition": "Acne Vulgaris"}},
    {"name": "05_amox_5000mg_overdose", "rx": {"drugs": "amoxicillin", "dosage": "5000", "frequency": "3", "age": 30, "sex": "male", "allergy": "", "pregnant": False, "condition": "Infection"}},
    {"name": "06_safe_amox_500_tid", "rx": {"drugs": "amoxicillin", "dosage": "500", "frequency": "3", "age": 30, "sex": "male", "allergy": "", "pregnant": False, "condition": "Upper Respiratory Infection"}},
    {"name": "07_metformin_diabetes", "rx": {"drugs": "metformin", "dosage": "500", "frequency": "2", "age": 45, "sex": "female", "allergy": "", "pregnant": False, "condition": "Type 2 Diabetes"}},
    {"name": "08_atorvastatin_cholesterol", "rx": {"drugs": "atorvastatin", "dosage": "20", "frequency": "1", "age": 52, "sex": "female", "allergy": "penicillin", "pregnant": False, "condition": "Hyperlipidemia"}},
    {"name": "09_lisinopril_hctz", "rx": {"drugs": "lisinopril,hydrochlorothiazide", "dosage": "10,25", "frequency": "1,1", "age": 62, "sex": "male", "allergy": "ibuprofen", "pregnant": False, "condition": "Hypertension"}},
    {"name": "10_doxycycline_acne", "rx": {"drugs": "doxycycline", "dosage": "100", "frequency": "2", "age": 19, "sex": "male", "allergy": "", "pregnant": False, "condition": "Acne Vulgaris"}},
    {"name": "11_sumatriptan_migraine", "rx": {"drugs": "sumatriptan,propranolol", "dosage": "50,40", "frequency": "1,2", "age": 35, "sex": "male", "allergy": "", "pregnant": False, "condition": "Migraine"}},
    {"name": "12_levothyroxine", "rx": {"drugs": "levothyroxine", "dosage": "50", "frequency": "1", "age": 42, "sex": "female", "allergy": "", "pregnant": False, "condition": "Hypothyroidism"}},
    {"name": "13_omeprazole", "rx": {"drugs": "omeprazole", "dosage": "20", "frequency": "1", "age": 50, "sex": "male", "allergy": "", "pregnant": False, "condition": "GERD"}},
    {"name": "14_gabapentin_pain", "rx": {"drugs": "gabapentin", "dosage": "300", "frequency": "3", "age": 60, "sex": "female", "allergy": "", "pregnant": False, "condition": "Neuropathic Pain"}},
    {"name": "15_sulfa_allergy_sulfameth", "rx": {"drugs": "sulfamethoxazole", "dosage": "800", "frequency": "2", "age": 40, "sex": "male", "allergy": "sulfa", "pregnant": False, "condition": "UTI"}},
    {"name": "16_pregnant_metformin", "rx": {"drugs": "metformin", "dosage": "500", "frequency": "2", "age": 30, "sex": "female", "allergy": "", "pregnant": True, "condition": "Gestational Diabetes"}},
    {"name": "17_elderly_polypharm", "rx": {"drugs": "lisinopril,metformin,atorvastatin", "dosage": "10,500,20", "frequency": "1,2,1", "age": 75, "sex": "male", "allergy": "", "pregnant": False, "condition": "Hypertension with Diabetes"}},
    {"name": "18_cetirizine_simple", "rx": {"drugs": "cetirizine", "dosage": "10", "frequency": "1", "age": 28, "sex": "female", "allergy": "", "pregnant": False, "condition": "Allergic Rhinitis"}},
    {"name": "19_ibuprofen_allergy_aspirin", "rx": {"drugs": "aspirin", "dosage": "75", "frequency": "1", "age": 55, "sex": "male", "allergy": "ibuprofen", "pregnant": False, "condition": "Cardiovascular Prevention"}},
    {"name": "20_ferrous_sulfate_anemia", "rx": {"drugs": "ferrous sulfate,vitamin c", "dosage": "65,250", "frequency": "3,1", "age": 31, "sex": "female", "allergy": "", "pregnant": False, "condition": "Iron Deficiency Anemia"}},
]

results = []
for t in TESTS:
    try:
        safety = run_safety_assessment(t["rx"])

        # LLM recommendation
        try:
            llm_rec = generate_recommendation(
                prescription=t["rx"],
                safety_result=safety["safety"],
                drug_facts=safety["drug_facts"],
                similar_cases=[],
            )
        except Exception as e:
            llm_rec = {"error": str(e), "source": "llm_failed"}

        # Fallback recommendation (deterministic)
        fallback_rec = _fallback_recommendation(safety["safety"], safety["drug_facts"])

        results.append({
            "name": t["name"],
            "risk_level": safety["safety"]["risk_level"],
            "risk_score": safety["safety"]["weighted_risk_score"],
            "flagged_checks": [c["check_name"] for c in safety["safety"]["rule_findings"] if c["flag"]],
            "llm_rec": llm_rec,
            "fallback_rec": fallback_rec,
        })
        print(f"  {t['name']}: risk={safety['safety']['risk_level']}, llm={llm_rec.get('source','?')}")
    except Exception as e:
        print(f"  {t['name']}: ERROR - {e}")
        traceback.print_exc()

with open("audit_results.json", "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, default=str)
print(f"\nSaved {len(results)} results to audit_results.json")
