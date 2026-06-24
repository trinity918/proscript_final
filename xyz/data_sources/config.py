"""
Dataset configuration and schema definitions.

Sources:
  1. OpenFDA Drug Labels — https://api.fda.gov/drug/label.json
     Structured drug label data: warnings, interactions, contraindications, dosage.
  2. OpenFDA Adverse Events (FAERS) — https://api.fda.gov/drug/event.json
     Post-market adverse event reports with drug-reaction pairs.
  3. OpenFDA Drug-Drug Interactions — derived from label "drug_interactions" field.

Final processed schemas:

  drug_labels.json — one record per drug:
    { generic_name, brand_names[], warnings, contraindications, drug_interactions,
      adverse_reactions, dosage_and_administration, pregnancy_warning,
      pediatric_use, geriatric_use }

  adverse_events.json — aggregated by drug:
    { drug_name, total_reports, reactions: [{ term, count }], serious_count,
      death_count, hospitalization_count }

  drug_interactions.json — pairwise:
    { drug_a, drug_b, description, severity, source }
"""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "raw")
PROCESSED_DIR = os.path.join(BASE_DIR, "processed")
CACHE_DIR = os.path.join(BASE_DIR, "cache")

OPENFDA_BASE = "https://api.fda.gov/drug"
OPENFDA_LABELS_URL = f"{OPENFDA_BASE}/label.json"
OPENFDA_EVENTS_URL = f"{OPENFDA_BASE}/event.json"

DRUGS_PER_BATCH = 100
MAX_LABEL_RECORDS = 5000
MAX_EVENT_RECORDS = 10000

DRUG_LABEL_FIELDS = [
    "openfda.generic_name",
    "openfda.brand_name",
    "warnings",
    "contraindications",
    "drug_interactions",
    "adverse_reactions",
    "dosage_and_administration",
    "pregnancy",
    "nursing_mothers",
    "pediatric_use",
    "geriatric_use",
    "warnings_and_cautions",
]


class DatasetInfo:
    DRUG_LABELS = "drug_labels.json"
    ADVERSE_EVENTS = "adverse_events.json"
    DRUG_INTERACTIONS = "drug_interactions.json"
    DRUG_NAME_INDEX = "drug_name_index.json"
