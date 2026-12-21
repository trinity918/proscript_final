"""
Audit runner v4: LIVE FAISS retrieval path (no synthetic similar cases).

Pipeline under test (the deployed code path):
    SentenceTransformer -> FAISS -> find_similar_cases() -> generate_recommendation()

MUST be run with the application venv interpreter, which has faiss + sentence-
transformers installed:
    ./venv/Scripts/python.exe audit_runner_v4.py
"""
from dotenv import load_dotenv
load_dotenv()

import sys, io, json, traceback

import services.embeddings as emb
from services.safety import run_safety_assessment
from services.recommendations import generate_recommendation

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

LIST_FIELDS = ["safer_alternatives", "monitoring_suggestions", "follow_up_questions"]
SCALAR_FIELDS = ["risk_summary", "rationale"]


def iter_items(rec):
    for f in SCALAR_FIELDS:
        v = rec.get(f)
        if isinstance(v, dict) and "confidence" in v:
            yield f, v
    for f in LIST_FIELDS:
        for v in rec.get(f, []):
            if isinstance(v, dict) and "confidence" in v:
                yield f, v


def run(use_real_cases):
    results = []
    conf = {"high": 0, "medium": 0, "low": 0}
    src = {}
    total = 0
    retrieved_total = 0
    for t in TESTS:
        safety = run_safety_assessment(t["rx"])
        cases = emb.find_similar_cases(t["rx"]) if use_real_cases else []
        retrieved_total += len(cases)
        rec = generate_recommendation(
            prescription=t["rx"],
            safety_result=safety["safety"],
            drug_facts=safety["drug_facts"],
            similar_cases=cases,
        )
        results.append({
            "name": t["name"],
            "risk": safety["safety"]["risk_level"],
            "retrieved": [{"patient": c["patient_name"], "diagnosis": c["diagnosis"],
                           "meds": c["medications"], "sim": c["similarity_score"]} for c in cases],
            "rec": rec,
        })
        for _, item in iter_items(rec):
            total += 1
            conf[item["confidence"]] += 1
            st = item["source_type"]
            src[st] = src.get(st, 0) + 1
    return results, conf, src, total, retrieved_total


def report(label, conf, src, total):
    backed = conf["high"] + conf["medium"]
    print(f"\n=== {label} ({total} items) ===")
    print(f"  evidence-backed (high+medium): {backed} ({backed*100//total if total else 0}%)")
    print(f"  LLM-only (low):                {conf['low']} ({conf['low']*100//total if total else 0}%)")
    print(f"  confidence: {conf}")
    for k, v in sorted(src.items(), key=lambda x: -x[1]):
        print(f"    {k}: {v} ({v*100//total if total else 0}%)")


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    loaded = emb.load_saved_index()
    print("FAISS index loaded:", loaded, "| status:", emb.get_status())
    if not loaded:
        print("ERROR: could not load FAISS index. Aborting.")
        sys.exit(1)

    # A = real similar_cases
    res_a, conf_a, src_a, tot_a, retr_a = run(use_real_cases=True)
    report("A: WITH real FAISS similar_cases", conf_a, src_a, tot_a)
    print(f"  total similar cases retrieved across 20 rx: {retr_a}")
    print(f"  faiss-sourced recommendation items: {src_a.get('faiss', 0)}")

    # B = similar_cases = []
    res_b, conf_b, src_b, tot_b, _ = run(use_real_cases=False)
    report("B: WITHOUT similar_cases (similar_cases=[])", conf_b, src_b, tot_b)

    # Task 1: items that directly reference retrieved patients
    print("\n=== TASK 1: items referencing retrieved patients ===")
    faiss_items = []
    for r in res_a:
        for f, item in iter_items(r["rec"]):
            if item["source_type"] == "faiss":
                faiss_items.append((r["name"], item["text"], item["evidence_sources"]))
    print(f"  {len(faiss_items)} recommendation items are faiss-sourced:")
    for name, text, srcs in faiss_items:
        print(f"    [{name}] '{text}'  <-  {srcs}")

    # Task 2 + 3: A vs B differences
    print("\n=== TASK 2/3: A (real cases) vs B (no cases) ===")
    def alts(results):
        return {r["name"]: [a["text"] for a in r["rec"].get("safer_alternatives", [])] for r in results}
    a_alts, b_alts = alts(res_a), alts(res_b)
    changed = 0
    for name in a_alts:
        if a_alts[name] != b_alts.get(name):
            changed += 1
            added = [x for x in a_alts[name] if x not in b_alts.get(name, [])]
            print(f"    [{name}] alternatives gained from FAISS: {added}")
    print(f"  cases with changed alternatives: {changed}/{len(a_alts)}")
    print(f"  total items A={tot_a} vs B={tot_b} (delta={tot_a-tot_b})")
    faiss_share = src_a.get('faiss', 0) * 100 // tot_a if tot_a else 0
    print(f"\n  ACTUAL FAISS contribution: {src_a.get('faiss',0)}/{tot_a} items = {faiss_share}%")

    with open("audit_results_v4.json", "w", encoding="utf-8") as f:
        json.dump(res_a, f, indent=2, default=str)
    print("\nSaved audit_results_v4.json")
