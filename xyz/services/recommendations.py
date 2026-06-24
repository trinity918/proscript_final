"""
Evidence-first recommendation engine.

Flow:  Evidence  ->  structured candidate generation  ->  GPT summarization

Instead of asking GPT to invent recommendations and then tracing them after the
fact, we build evidence-backed candidates FIRST (from safety findings, OpenFDA
labels, OpenFDA adverse events, ade.csv condition mapping, and FAISS similar
cases). GPT is used only to phrase the risk-summary narrative from those
structured findings -- it can no longer introduce free-form list items.

Every recommendation item carries:
    {"text": ..., "confidence": ..., "source_type": ..., "evidence_sources": [...]}

Allowed source_type values: openfda | faiss | safety_engine | ade_csv | llm_inference
"""
import os
import re
import json
import logging
import openai
import pandas as pd
from data_sources.loader import get_drug_info

logger = logging.getLogger(__name__)

# Cross-reactivity groups are owned by the safety engine; reuse, do not duplicate.
from services.safety import ALLERGY_CROSS_REACTIVITY

ADE_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "ade.csv")
_ADE_CACHE = None

# Confidence derived deterministically from the source that produced the item.
SOURCE_CONFIDENCE = {
    "openfda": "high",
    "safety_engine": "high",   # downgraded to medium if no OpenFDA backing (see _confidence_for)
    "faiss": "high",           # downgraded to medium if only one supporting case
    "ade_csv": "medium",
    "llm_inference": "low",
}

# Phrases in OpenFDA free text that signal a monitoring instruction.
_MONITOR_PATTERN = re.compile(
    r"\b(monitor|periodic(ally)?|should be (checked|measured|assessed|monitored|obtained)"
    r"|obtain.*(level|test|count)|regular monitoring|laboratory test)\b",
    re.IGNORECASE,
)


def _load_ade():
    global _ADE_CACHE
    if _ADE_CACHE is None:
        if os.path.exists(ADE_PATH):
            _ADE_CACHE = pd.read_csv(ADE_PATH)
        else:
            _ADE_CACHE = pd.DataFrame()
    return _ADE_CACHE


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def generate_recommendation(
    prescription: dict,
    safety_result: dict,
    drug_facts: list,
    similar_cases: list = None,
) -> dict:
    """Build evidence-backed candidates, then let GPT phrase the summary only."""
    similar_cases = similar_cases or []

    candidates = _build_evidence_candidates(
        prescription, safety_result, drug_facts, similar_cases
    )

    # GPT summarization layer: rephrases the risk_summary narrative from the
    # structured findings. It does NOT add alternatives/monitoring/follow-ups.
    narrative = None
    llm_used = False
    try:
        narrative = _llm_summarize(prescription, safety_result, candidates)
        llm_used = True
    except Exception as e:
        logger.warning(f"OpenAI summarization failed, using deterministic summary: {e}")

    result = _assemble(candidates, narrative, llm_used)

    if prescription.get("pregnant", False):
        result = _validate_pregnancy_alternatives(result)

    return result


# --------------------------------------------------------------------------- #
# Evidence-first candidate builders
# Each builder returns a list of dicts: {"text", "source_type", "evidence_sources"}
# --------------------------------------------------------------------------- #
def _build_evidence_candidates(prescription, safety_result, drug_facts, similar_cases):
    findings = safety_result.get("rule_findings", [])
    flagged = [f for f in findings if f.get("flag")]
    risk_level = safety_result.get("risk_level", "unknown")

    return {
        "risk_summary": _cand_risk_summary(risk_level, flagged),
        "rationale": _cand_rationale(flagged),
        "monitoring_suggestions": _cand_monitoring(drug_facts),
        "safer_alternatives": _cand_alternatives(prescription, flagged, similar_cases),
        "follow_up_questions": _cand_followup(flagged, drug_facts),
    }


def _finding_sources(finding):
    """Return evidence_sources for a safety finding, tagging OpenFDA backing."""
    src = finding.get("source", "rule_based")
    tag = f"safety_finding:{finding['check_name']}"
    sources = [tag]
    if "openfda" in src:
        sources.append(f"openfda:{finding['check_name']}")
    elif "ade.csv" in src:
        sources.append(f"ade_csv:{finding['check_name']}")
    return sources


def _cand_risk_summary(risk_level, flagged):
    if not flagged:
        text = (
            f"Risk level: {risk_level}. All rule-based safety checks passed; no "
            f"contraindications, interactions, dosage, frequency, pregnancy, or "
            f"allergy concerns were detected in the available evidence."
        )
        return [{"text": text, "source_type": "safety_engine",
                 "evidence_sources": ["safety_engine:all_checks_passed"]}]

    concerns = [f["check_name"].replace("_check", "") for f in flagged]
    sources = ["safety_engine:risk_level"]
    for f in flagged:
        sources.extend(_finding_sources(f))
    text = (
        f"Risk level: {risk_level}. {len(flagged)} safety concern(s) detected: "
        f"{', '.join(concerns)}. See rationale for the evidence behind each."
    )
    return [{"text": text, "source_type": "safety_engine",
             "evidence_sources": _dedup(sources)}]


def _cand_rationale(flagged):
    """One rationale item per flagged finding, traceable to its source."""
    items = []
    for f in flagged:
        items.append({
            "text": f"{f['check_name']}: {f['message']}",
            "source_type": "safety_engine",
            "evidence_sources": _finding_sources(f),
        })
    if not items:
        items.append({
            "text": "No safety concerns were identified by the rule-based checks; "
                    "standard clinical judgment applies.",
            "source_type": "safety_engine",
            "evidence_sources": ["safety_engine:all_checks_passed"],
        })
    return items


def _cand_monitoring(drug_facts):
    """Monitoring from OpenFDA label monitoring sentences + FAERS top reactions."""
    items = []
    seen = set()

    for df in drug_facts:
        drug = df.get("drug_name", "")
        label = df.get("openfda_label") or {}

        # (1) Explicit monitoring instructions in OpenFDA free text.
        text_blob = " ".join([
            label.get("warnings") or "",
            label.get("dosage_and_administration") or "",
        ])
        drug_explicit = 0
        for sent in re.split(r"(?<=[.])\s+", text_blob):
            sent = sent.strip()
            if len(sent) < 15 or len(sent) > 220:
                continue
            if _MONITOR_PATTERN.search(sent):
                key = sent.lower()
                if key in seen:
                    continue
                seen.add(key)
                items.append({
                    "text": f"{drug}: {sent}",
                    "source_type": "openfda",
                    "evidence_sources": [f"openfda:warnings:{drug}"],
                })
                drug_explicit += 1
                if drug_explicit >= 2:
                    break  # cap explicit-monitoring items per drug

        # (2) FAERS top adverse events -> watch-for guidance.
        events = df.get("adverse_events") or {}
        reactions = events.get("reactions") or []
        for rxn in reactions[:2]:
            term = rxn.get("term", "").strip()
            if not term:
                continue
            key = f"{drug}:{term}".lower()
            if key in seen:
                continue
            seen.add(key)
            items.append({
                "text": f"Watch for {term} in {drug} therapy "
                        f"(among the most-reported adverse events in OpenFDA FAERS).",
                "source_type": "openfda",
                "evidence_sources": [f"openfda:adverse_events:{drug}:{term}"],
            })

    return items


def _cand_alternatives(prescription, flagged, similar_cases):
    """
    Safer alternatives are only meaningful when a drug is actually flagged.
    Sources:
      (a) FAISS similar successful cases -- medications that worked for a similar
          patient/diagnosis (source_type: faiss)
      (b) ade.csv condition mapping -- drugs treating the same medical_condition,
          excluding cross-reactive/allergic classes (source_type: ade_csv)
    """
    flagged_checks = {f["check_name"] for f in flagged}
    needs_alt = flagged_checks & {"allergy_check", "dosage_check", "drug_interaction_check"}
    if not needs_alt:
        return []  # no flag -> no alternative needed, do not invent one

    drugs = [d.strip().lower() for d in prescription.get("drugs", "").split(",") if d.strip()]
    allergies = {a.strip().lower() for a in prescription.get("allergy", "").split(",") if a.strip()}

    # Build the set of drug names the patient must avoid (allergy cross-reactivity).
    blocked = set(allergies)
    for allergy in allergies:
        for group, members in ALLERGY_CROSS_REACTIVITY.items():
            if allergy == group or allergy in members:
                blocked.add(group)
                blocked.update(members)
    blocked.update(drugs)  # don't re-suggest the flagged drug itself

    items = []
    seen = set()
    ade = _load_ade()

    # Condition tokens of the current prescription, used to keep FAISS
    # alternatives clinically relevant. Whole-patient semantic retrieval can
    # surface neighbours treated for unrelated conditions; harvesting every
    # co-prescribed drug from those would offer, e.g., an asthma inhaler as an
    # "alternative" to an antibiotic. We only adopt medications from similar
    # cases whose diagnosis overlaps the current condition.
    condition_tokens = {w for w in re.findall(r"[a-z]{4,}", prescription.get("condition", "").lower())}

    # Therapeutic-area gate: a candidate alternative is only accepted if it
    # treats the same medical_condition (per ade.csv) as one of the prescribed
    # drugs. This filters out co-prescribed adjuncts of a different category
    # (e.g. an antihistamine offered as a substitute for an antibiotic). We use
    # medical_condition only -- drug_class token matching was measured to add
    # false positives via generic tokens like "inhibitors"/"agents".
    def _ade_condition_tokens(drug_name):
        if ade.empty:
            return set()
        row = ade[ade["drug_name"].str.lower() == drug_name.lower()]
        if row.empty:
            return set()
        return {w for w in re.findall(r"[a-z]{4,}", str(row["medical_condition"].values[0]).lower())}

    rx_condition_tokens = set()
    for d in drugs:
        rx_condition_tokens |= _ade_condition_tokens(d)

    def _therapeutically_relevant(med):
        # If we have no condition anchor for the prescribed drugs, fall back to
        # the (looser) diagnosis-overlap check applied at the case level.
        if not rx_condition_tokens:
            return True
        return bool(_ade_condition_tokens(med) & rx_condition_tokens)

    # (a) FAISS similar successful cases.
    # effectiveness is on a 0-10 scale in the patient store; treat a case as
    # "successful" if it completed or scored at least 5/10.
    for case in similar_cases:
        if not case.get("completed") and case.get("effectiveness", 0) < 5:
            continue
        diag_tokens = {w for w in re.findall(r"[a-z]{4,}", str(case.get("diagnosis", "")).lower())}
        if condition_tokens and diag_tokens:
            # Require >=50% token overlap (coefficient), not just one shared
            # token -- otherwise a generic word like "infection" matches an
            # Upper-Respiratory case to a Urinary-Tract one.
            overlap = len(condition_tokens & diag_tokens) / min(len(condition_tokens), len(diag_tokens))
            if overlap < 0.5:
                continue  # similar patient, but for an unrelated condition -> skip
        for med in case.get("medications", []):
            m = med.strip().lower()
            if not m or m in blocked or m in seen:
                continue
            if not _therapeutically_relevant(m):
                continue  # same diagnosis case, but a different-category adjunct
            seen.add(m)
            items.append({
                "text": med.strip(),
                "source_type": "faiss",
                "evidence_sources": [
                    f"faiss:similar_case:{case.get('patient_name','anon')}:"
                    f"{case.get('diagnosis','')}"
                ],
            })

    # (b) ade.csv same-condition siblings.
    if not ade.empty:
        ade_count = 0
        for drug in drugs:
            row = ade[ade["drug_name"].str.lower() == drug]
            if row.empty:
                continue
            condition = row["medical_condition"].values[0]
            siblings = ade[ade["medical_condition"] == condition]["drug_name"].unique()
            for sib in siblings:
                s = str(sib).strip().lower()
                if not s or s in blocked or s in seen:
                    continue
                if "/" in s:  # skip combination-product brand rows
                    continue
                seen.add(s)
                items.append({
                    "text": str(sib).strip(),
                    "source_type": "ade_csv",
                    "evidence_sources": [f"ade_csv:medical_condition:{condition}"],
                })
                ade_count += 1
                if ade_count >= 4:
                    break
            if ade_count >= 4:
                break

    return items


def _cand_followup(flagged, drug_facts):
    """Follow-up questions templated from findings + FAERS reactions (no free GPT)."""
    items = []

    for f in flagged:
        check = f["check_name"]
        if check == "allergy_check":
            q = ("Confirm the nature and severity of the documented allergy "
                 "before dispensing -- is it a true hypersensitivity?")
        elif check == "drug_interaction_check":
            q = ("Is concurrent use of the interacting drugs clinically necessary, "
                 "or can one agent be substituted or separated in timing?")
        elif check == "dosage_check":
            q = ("Verify the intended dose -- the prescribed amount exceeds the "
                 "reference dose in the dataset; was a higher dose intended?")
        elif check == "frequency_check":
            q = ("Verify the intended dosing frequency against the prescribed "
                 "schedule.")
        elif check == "pregnancy_check":
            q = ("Confirm pregnancy status and gestational age; review whether a "
                 "pregnancy-safe alternative is appropriate.")
        elif check == "age_check":
            q = "Confirm the drug is appropriate for the patient's age."
        elif check == "sex_check":
            q = "Confirm the drug is appropriate for the patient's sex."
        else:
            continue
        items.append({
            "text": q,
            "source_type": "safety_engine",
            "evidence_sources": _finding_sources(f),
        })

    # If nothing flagged, anchor a follow-up on the drug's real adverse-event profile.
    if not items:
        for df in drug_facts:
            events = df.get("adverse_events") or {}
            top = events.get("top_reaction")
            if top:
                items.append({
                    "text": f"Has the patient previously tolerated {df['drug_name']}? "
                            f"Its most-reported adverse event in OpenFDA FAERS is {top}.",
                    "source_type": "openfda",
                    "evidence_sources": [
                        f"openfda:adverse_events:{df['drug_name']}:{top}"
                    ],
                })
                break
    return items


# --------------------------------------------------------------------------- #
# GPT summarization layer (phrasing only, no new content)
# --------------------------------------------------------------------------- #
_SUMMARY_PROMPT = """You are a clinical decision-support assistant. Below are the
STRUCTURED safety findings for a prescription, already derived from evidence.

Write a 2-3 sentence plain-language risk summary. You MUST only restate and
connect the findings below. Do NOT introduce any drug name, alternative, lab
test, or claim that is not present in the findings. If there are no concerns,
say so plainly.

RISK LEVEL: {risk_level}

FINDINGS:
{findings}

Respond with JSON: {{"risk_summary": "..."}}"""


def _llm_summarize(prescription, safety_result, candidates):
    client = openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    findings_text = "\n".join(
        f"- {item['text']}" for item in candidates["rationale"]
    )
    prompt = _SUMMARY_PROMPT.format(
        risk_level=safety_result.get("risk_level", "unknown"),
        findings=findings_text or "No concerns detected.",
    )
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        max_tokens=300,
        temperature=0.2,
    )
    data = json.loads(response.choices[0].message.content)
    return data.get("risk_summary")


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #
def _confidence_for(item):
    st = item["source_type"]
    srcs = item.get("evidence_sources", [])
    if st == "safety_engine":
        # High only if an OpenFDA-backed check supports it; ade.csv-only -> medium.
        return "high" if any("openfda" in s for s in srcs) else "medium"
    if st == "faiss":
        return "low" if not srcs else "medium"  # single retrieved case = medium
    return SOURCE_CONFIDENCE.get(st, "low")


def _finalize_item(item):
    return {
        "text": item["text"],
        "confidence": _confidence_for(item),
        "source_type": item["source_type"],
        "evidence_sources": item.get("evidence_sources") or ["llm_inference_only"],
    }


def _assemble(candidates, narrative, llm_used):
    # risk_summary: use GPT narrative text if available, but keep the structured
    # provenance (content traces to safety_engine findings).
    rs_candidate = candidates["risk_summary"][0]
    if narrative:
        rs_candidate = dict(rs_candidate)
        rs_candidate["text"] = narrative
    risk_summary = _finalize_item(rs_candidate)

    # rationale: join finding rationales into one provenance-tagged narrative.
    rationale_items = candidates["rationale"]
    rationale_text = " ".join(i["text"] for i in rationale_items)
    rationale_sources = _dedup(
        [s for i in rationale_items for s in i["evidence_sources"]]
    )
    rationale = _finalize_item({
        "text": rationale_text,
        "source_type": "safety_engine",
        "evidence_sources": rationale_sources,
    })

    result = {
        "risk_summary": risk_summary,
        "rationale": rationale,
        "safer_alternatives": [_finalize_item(i) for i in candidates["safer_alternatives"]],
        "monitoring_suggestions": [_finalize_item(i) for i in candidates["monitoring_suggestions"]],
        "follow_up_questions": [_finalize_item(i) for i in candidates["follow_up_questions"]],
        "evidence_used": _dedup([
            s.split(":")[0]
            for grp in candidates.values()
            for i in grp
            for s in i["evidence_sources"]
        ]),
        "source": "evidence_first_llm_summary" if llm_used else "evidence_first_deterministic",
    }
    return result


def _dedup(seq):
    seen = set()
    out = []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


# --------------------------------------------------------------------------- #
# Deterministic fallback (kept for callers / OpenAI-down path)
# --------------------------------------------------------------------------- #
def _fallback_recommendation(safety_result: dict, drug_facts: list) -> dict:
    """Deterministic fallback identical in shape to evidence-first output."""
    candidates = _build_evidence_candidates(
        {"drugs": ",".join(df["drug_name"] for df in drug_facts)},
        safety_result, drug_facts, [],
    )
    return _assemble(candidates, None, llm_used=False)


# --------------------------------------------------------------------------- #
# Pregnancy guardrail (unchanged behavior, adapted to annotated items)
# --------------------------------------------------------------------------- #
PREGNANCY_UNSAFE_DRUGS = {
    "isotretinoin", "methotrexate", "warfarin", "thalidomide",
    "misoprostol", "finasteride", "dutasteride", "tretinoin",
    "adapalene", "tazarotene", "acitretin",
    "atorvastatin", "simvastatin", "rosuvastatin", "lovastatin",
    "pravastatin", "fluvastatin", "pitavastatin",
}

_category_x_pattern = re.compile(r"category\s*x", re.IGNORECASE)


def _validate_pregnancy_alternatives(result: dict) -> dict:
    """Remove pregnancy-unsafe drugs from suggested alternatives (annotated items)."""
    alternatives = result.get("safer_alternatives", [])
    if not alternatives:
        return result

    kept = []
    removed = []
    for alt in alternatives:
        alt_text = alt["text"] if isinstance(alt, dict) else alt
        alt_lower = alt_text.lower()
        drug_words = re.findall(r"[a-z]+", alt_lower)
        blocked = any(w in PREGNANCY_UNSAFE_DRUGS for w in drug_words)

        if not blocked and alt_lower:
            info = get_drug_info(alt_lower.split()[0])
            if info:
                preg = (info.get("pregnancy_warning") or "").lower()
                contra = (info.get("contraindications") or "").lower()
                if _category_x_pattern.search(preg + " " + contra):
                    blocked = True

        if blocked:
            removed.append(alt_text)
        else:
            kept.append(alt)

    result["safer_alternatives"] = kept
    if removed:
        result["pregnancy_filtered"] = removed
        logger.info(f"Removed pregnancy-unsafe alternatives: {removed}")
    return result
