"""Audit runner v2: tests annotated recommendations with confidence scoring."""
from dotenv import load_dotenv
load_dotenv()

import sys, io, json, traceback
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from services.safety import run_safety_assessment
from services.recommendations import generate_recommendation, _fallback_recommendation

TESTS = [
    {"name": "01_penicillin_allergy_amox", "rx": {"drugs": "amoxicillin", "dosage": "500", "frequency": "3", "age": 30, "sex": "male", "allergy": "penicillin", "pregnant": False, "condition": "URI"}},
    {"name": "02_warfarin_aspirin", "rx": {"drugs": "warfarin,aspirin", "dosage": "5,75", "frequency": "1,1", "age": 65, "sex": "male", "allergy": "", "pregnant": False, "condition": "Atrial Fibrillation"}},
    {"name": "03_simvastatin_amlodipine", "rx": {"drugs": "simvastatin,amlodipine", "dosage": "40,5", "frequency": "1,1", "age": 55, "sex": "male", "allergy": "", "pregnant": False, "condition": "Hyperlipidemia"}},
    {"name": "04_isotretinoin_pregnant", "rx": {"drugs": "isotretinoin", "dosage": "40", "frequency": "2", "age": 25, "sex": "female", "allergy": "", "pregnant": True, "condition": "Acne Vulgaris"}},
    {"name": "05_amox_5000mg", "rx": {"drugs": "amoxicillin", "dosage": "5000", "frequency": "3", "age": 30, "sex": "male", "allergy": "", "pregnant": False, "condition": "Infection"}},
    {"name": "06_safe_amox_500", "rx": {"drugs": "amoxicillin", "dosage": "500", "frequency": "3", "age": 30, "sex": "male", "allergy": "", "pregnant": False, "condition": "URI"}},
    {"name": "07_metformin", "rx": {"drugs": "metformin", "dosage": "500", "frequency": "2", "age": 45, "sex": "female", "allergy": "", "pregnant": False, "condition": "Type 2 Diabetes"}},
    {"name": "08_atorvastatin", "rx": {"drugs": "atorvastatin", "dosage": "20", "frequency": "1", "age": 52, "sex": "female", "allergy": "penicillin", "pregnant": False, "condition": "Hyperlipidemia"}},
    {"name": "09_lisinopril_hctz", "rx": {"drugs": "lisinopril,hydrochlorothiazide", "dosage": "10,25", "frequency": "1,1", "age": 62, "sex": "male", "allergy": "ibuprofen", "pregnant": False, "condition": "Hypertension"}},
    {"name": "10_doxycycline", "rx": {"drugs": "doxycycline", "dosage": "100", "frequency": "2", "age": 19, "sex": "male", "allergy": "", "pregnant": False, "condition": "Acne"}},
    {"name": "11_sumatriptan", "rx": {"drugs": "sumatriptan,propranolol", "dosage": "50,40", "frequency": "1,2", "age": 35, "sex": "male", "allergy": "", "pregnant": False, "condition": "Migraine"}},
    {"name": "12_levothyroxine", "rx": {"drugs": "levothyroxine", "dosage": "50", "frequency": "1", "age": 42, "sex": "female", "allergy": "", "pregnant": False, "condition": "Hypothyroidism"}},
    {"name": "13_omeprazole", "rx": {"drugs": "omeprazole", "dosage": "20", "frequency": "1", "age": 50, "sex": "male", "allergy": "", "pregnant": False, "condition": "GERD"}},
    {"name": "14_gabapentin", "rx": {"drugs": "gabapentin", "dosage": "300", "frequency": "3", "age": 60, "sex": "female", "allergy": "", "pregnant": False, "condition": "Neuropathic Pain"}},
    {"name": "15_sulfa_allergy", "rx": {"drugs": "sulfamethoxazole", "dosage": "800", "frequency": "2", "age": 40, "sex": "male", "allergy": "sulfa", "pregnant": False, "condition": "UTI"}},
    {"name": "16_pregnant_metformin", "rx": {"drugs": "metformin", "dosage": "500", "frequency": "2", "age": 30, "sex": "female", "allergy": "", "pregnant": True, "condition": "Gestational Diabetes"}},
    {"name": "17_elderly_polypharm", "rx": {"drugs": "lisinopril,metformin,atorvastatin", "dosage": "10,500,20", "frequency": "1,2,1", "age": 75, "sex": "male", "allergy": "", "pregnant": False, "condition": "HTN+DM"}},
    {"name": "18_cetirizine", "rx": {"drugs": "cetirizine", "dosage": "10", "frequency": "1", "age": 28, "sex": "female", "allergy": "", "pregnant": False, "condition": "Allergic Rhinitis"}},
    {"name": "19_ibu_allergy_aspirin", "rx": {"drugs": "aspirin", "dosage": "75", "frequency": "1", "age": 55, "sex": "male", "allergy": "ibuprofen", "pregnant": False, "condition": "CV Prevention"}},
    {"name": "20_ferrous_sulfate", "rx": {"drugs": "ferrous sulfate,vitamin c", "dosage": "65,250", "frequency": "3,1", "age": 31, "sex": "female", "allergy": "", "pregnant": False, "condition": "Iron Deficiency Anemia"}},
]


def count_confidence(items):
    """Count confidence levels in a list of annotated items."""
    counts = {"high": 0, "medium": 0, "low": 0}
    for item in items:
        if isinstance(item, dict) and "confidence" in item:
            counts[item["confidence"]] = counts.get(item["confidence"], 0) + 1
    return counts


results = []
total_items = 0
confidence_totals = {"high": 0, "medium": 0, "low": 0}

for t in TESTS:
    try:
        safety = run_safety_assessment(t["rx"])
        rec = generate_recommendation(
            prescription=t["rx"],
            safety_result=safety["safety"],
            drug_facts=safety["drug_facts"],
            similar_cases=[],
        )
        results.append({"name": t["name"], "risk": safety["safety"]["risk_level"], "rec": rec})

        # Count items
        for field in ["risk_summary", "rationale"]:
            val = rec.get(field)
            if isinstance(val, dict) and "confidence" in val:
                total_items += 1
                confidence_totals[val["confidence"]] += 1

        for field in ["safer_alternatives", "monitoring_suggestions", "follow_up_questions"]:
            lst = rec.get(field, [])
            if isinstance(lst, list):
                for item in lst:
                    if isinstance(item, dict) and "confidence" in item:
                        total_items += 1
                        confidence_totals[item["confidence"]] += 1

        print(f"  {t['name']}: risk={safety['safety']['risk_level']}, source={rec.get('source','?')}")
    except Exception as e:
        print(f"  {t['name']}: ERROR - {e}")
        traceback.print_exc()

# Save
with open("audit_results_v2.json", "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, default=str)

print(f"\n=== CONFIDENCE DISTRIBUTION ({total_items} items) ===")
for level, count in sorted(confidence_totals.items()):
    pct = count * 100 // total_items if total_items > 0 else 0
    print(f"  {level}: {count} ({pct}%)")

# Show all low-confidence items
print(f"\n=== LOW-CONFIDENCE ITEMS (llm_inference_only) ===")
for r in results:
    name = r["name"]
    rec = r["rec"]
    for field in ["risk_summary", "rationale"]:
        val = rec.get(field)
        if isinstance(val, dict) and val.get("confidence") == "low":
            print(f"  [{name}] {field}: \"{val['text'][:80]}...\"")
            print(f"    evidence: {val['evidence_sources']}")

    for field in ["safer_alternatives", "monitoring_suggestions", "follow_up_questions"]:
        lst = rec.get(field, [])
        if isinstance(lst, list):
            for item in lst:
                if isinstance(item, dict) and item.get("confidence") == "low":
                    print(f"  [{name}] {field}: \"{item['text'][:80]}...\"")
                    print(f"    evidence: {item['evidence_sources']}")
