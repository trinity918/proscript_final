"""
Preprocesses raw OpenFDA data into normalized, retrieval-ready datasets.
"""
import os
import json
import re
import logging
from collections import defaultdict
from .config import DATA_DIR, PROCESSED_DIR, DatasetInfo

logger = logging.getLogger(__name__)


def _ensure_dir(path):
    os.makedirs(path, exist_ok=True)


def _clean_text(text_list):
    if not text_list:
        return ""
    text = " ".join(text_list) if isinstance(text_list, list) else str(text_list)
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:5000]


SALT_SUFFIXES = [
    "besylate", "hydrochloride", "hcl", "maleate", "fumarate",
    "tartrate", "mesylate", "sulfate", "succinate", "sodium",
    "potassium", "calcium", "acetate", "phosphate", "citrate",
    "nitrate", "bromide", "chloride", "dihydrate",
]


def _normalize_drug_name(name):
    if not name:
        return ""
    name = name.lower().strip()
    name = re.sub(r'\s*\(.*?\)\s*', '', name)
    name = re.sub(r'\s+', ' ', name)
    return name


def _base_drug_name(normalized):
    """Strip common salt suffixes to get the base active ingredient name."""
    parts = normalized.split()
    if len(parts) <= 1:
        return None
    for suffix in SALT_SUFFIXES:
        if normalized.endswith(" " + suffix):
            base = normalized[: -(len(suffix) + 1)].strip()
            if base:
                return base
    return None


def process_drug_labels(raw_labels):
    _ensure_dir(PROCESSED_DIR)

    processed = {}
    name_index = defaultdict(set)

    for record in raw_labels:
        openfda = record.get("openfda", {})
        generic_names = openfda.get("generic_name", [])
        brand_names = openfda.get("brand_name", [])

        if not generic_names:
            continue

        primary_name = _normalize_drug_name(generic_names[0])
        if not primary_name or primary_name in processed:
            continue

        for gn in generic_names:
            norm_gn = _normalize_drug_name(gn)
            name_index[norm_gn].add(primary_name)
            base = _base_drug_name(norm_gn)
            if base:
                name_index[base].add(primary_name)
        for bn in brand_names:
            norm_bn = _normalize_drug_name(bn)
            name_index[norm_bn].add(primary_name)
            base = _base_drug_name(norm_bn)
            if base:
                name_index[base].add(primary_name)

        processed[primary_name] = {
            "generic_name": primary_name,
            "brand_names": [b.lower() for b in brand_names],
            "warnings": _clean_text(record.get("warnings") or record.get("warnings_and_cautions")),
            "contraindications": _clean_text(record.get("contraindications")),
            "drug_interactions": _clean_text(record.get("drug_interactions")),
            "adverse_reactions": _clean_text(record.get("adverse_reactions")),
            "dosage_and_administration": _clean_text(record.get("dosage_and_administration")),
            "pregnancy_warning": _clean_text(record.get("pregnancy")),
            "pediatric_use": _clean_text(record.get("pediatric_use")),
            "geriatric_use": _clean_text(record.get("geriatric_use")),
        }

    labels_path = os.path.join(PROCESSED_DIR, DatasetInfo.DRUG_LABELS)
    with open(labels_path, "w", encoding="utf-8") as f:
        json.dump(list(processed.values()), f, indent=2)

    index_path = os.path.join(PROCESSED_DIR, DatasetInfo.DRUG_NAME_INDEX)
    serializable_index = {k: list(v) for k, v in name_index.items()}
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(serializable_index, f, indent=2)

    logger.info(f"Processed {len(processed)} drug labels, {len(name_index)} name mappings")
    return processed, serializable_index


def process_adverse_events(raw_events):
    _ensure_dir(PROCESSED_DIR)

    processed = []
    for drug_name, reactions in raw_events.items():
        if not reactions:
            continue

        total_count = sum(r.get("count", 0) for r in reactions)
        reaction_list = [
            {"term": r["term"].lower(), "count": r["count"]}
            for r in reactions
            if "term" in r and "count" in r
        ]
        reaction_list.sort(key=lambda x: x["count"], reverse=True)

        processed.append({
            "drug_name": _normalize_drug_name(drug_name),
            "total_reports": total_count,
            "reactions": reaction_list[:20],
            "top_reaction": reaction_list[0]["term"] if reaction_list else "",
        })

    events_path = os.path.join(PROCESSED_DIR, DatasetInfo.ADVERSE_EVENTS)
    with open(events_path, "w", encoding="utf-8") as f:
        json.dump(processed, f, indent=2)

    logger.info(f"Processed adverse events for {len(processed)} drugs")
    return processed


def extract_drug_interactions(drug_labels):
    _ensure_dir(PROCESSED_DIR)

    interactions = []
    seen = set()

    for drug in drug_labels:
        interaction_text = drug.get("drug_interactions", "")
        if not interaction_text or len(interaction_text) < 20:
            continue

        drug_a = drug["generic_name"]
        sentences = re.split(r'[.;]', interaction_text)

        for sentence in sentences:
            sentence = sentence.strip().lower()
            if len(sentence) < 15:
                continue

            mentioned_drugs = []
            for other_drug in drug_labels:
                other_name = other_drug["generic_name"]
                if other_name != drug_a and other_name in sentence:
                    mentioned_drugs.append(other_name)

            for drug_b in mentioned_drugs:
                pair = tuple(sorted([drug_a, drug_b]))
                if pair in seen:
                    continue
                seen.add(pair)

                severity = "moderate"
                if any(w in sentence for w in ["contraindicated", "fatal", "death", "do not"]):
                    severity = "severe"
                elif any(w in sentence for w in ["caution", "monitor", "may"]):
                    severity = "moderate"
                elif any(w in sentence for w in ["minor", "unlikely"]):
                    severity = "mild"

                interactions.append({
                    "drug_a": pair[0],
                    "drug_b": pair[1],
                    "description": sentence[:500],
                    "severity": severity,
                    "source": "openfda_label",
                })

    path = os.path.join(PROCESSED_DIR, DatasetInfo.DRUG_INTERACTIONS)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(interactions, f, indent=2)

    logger.info(f"Extracted {len(interactions)} drug-drug interactions")
    return interactions


def process_all(raw_labels, raw_events):
    labels, name_index = process_drug_labels(raw_labels)
    events = process_adverse_events(raw_events)
    interactions = extract_drug_interactions(list(labels.values()))
    return {
        "drug_labels": len(labels),
        "name_mappings": len(name_index),
        "adverse_event_drugs": len(events),
        "interactions": len(interactions),
    }
