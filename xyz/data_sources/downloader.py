"""
Downloads medical datasets from OpenFDA APIs.
No API key required for basic rate limits (240 req/min).
"""
import os
import json
import time
import logging
import requests
from .config import (
    DATA_DIR, OPENFDA_LABELS_URL, OPENFDA_EVENTS_URL,
    DRUGS_PER_BATCH, MAX_LABEL_RECORDS, MAX_EVENT_RECORDS,
)

logger = logging.getLogger(__name__)


def _ensure_dir(path):
    os.makedirs(path, exist_ok=True)


def _fetch_paginated(base_url, params, max_records, label="records"):
    results = []
    skip = 0
    limit = min(DRUGS_PER_BATCH, max_records)

    while skip < max_records:
        p = {**params, "limit": limit, "skip": skip}
        try:
            resp = requests.get(base_url, params=p, timeout=30)
            if resp.status_code == 404:
                break
            resp.raise_for_status()
            data = resp.json()
            batch = data.get("results", [])
            if not batch:
                break
            results.extend(batch)
            logger.info(f"Fetched {len(results)}/{max_records} {label}")
            skip += limit
            time.sleep(0.3)
        except requests.exceptions.RequestException as e:
            logger.warning(f"Request failed at skip={skip}: {e}")
            time.sleep(2)
            skip += limit

    return results


def download_drug_labels(output_dir=None):
    output_dir = output_dir or DATA_DIR
    _ensure_dir(output_dir)
    output_path = os.path.join(output_dir, "raw_drug_labels.json")

    if os.path.exists(output_path):
        logger.info(f"Drug labels already downloaded at {output_path}")
        with open(output_path, "r", encoding="utf-8") as f:
            return json.load(f)

    logger.info("Downloading drug labels from OpenFDA...")
    results = _fetch_paginated(
        OPENFDA_LABELS_URL,
        params={"search": 'openfda.generic_name:*'},
        max_records=MAX_LABEL_RECORDS,
        label="drug labels",
    )

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f)
    logger.info(f"Saved {len(results)} drug labels to {output_path}")
    return results


def download_adverse_events(drug_names, output_dir=None):
    output_dir = output_dir or DATA_DIR
    _ensure_dir(output_dir)
    output_path = os.path.join(output_dir, "raw_adverse_events.json")

    if os.path.exists(output_path):
        logger.info(f"Adverse events already downloaded at {output_path}")
        with open(output_path, "r", encoding="utf-8") as f:
            return json.load(f)

    logger.info("Downloading adverse events from OpenFDA FAERS...")
    all_events = {}

    for i, drug in enumerate(drug_names[:500]):
        try:
            resp = requests.get(
                OPENFDA_EVENTS_URL,
                params={
                    "search": f'patient.drug.openfda.generic_name:"{drug}"',
                    "count": "patient.reaction.reactionmeddrapt.exact",
                    "limit": 20,
                },
                timeout=15,
            )
            if resp.status_code == 200:
                data = resp.json()
                reactions = data.get("results", [])
                all_events[drug] = reactions

            if (i + 1) % 50 == 0:
                logger.info(f"Fetched adverse events for {i + 1}/{min(len(drug_names), 500)} drugs")
            time.sleep(0.3)
        except requests.exceptions.RequestException as e:
            logger.warning(f"Failed to fetch events for {drug}: {e}")
            time.sleep(1)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(all_events, f)
    logger.info(f"Saved adverse events for {len(all_events)} drugs to {output_path}")
    return all_events


def download_all():
    labels = download_drug_labels()

    drug_names = set()
    for label in labels:
        names = label.get("openfda", {}).get("generic_name", [])
        for name in names:
            drug_names.add(name.lower())

    events = download_adverse_events(sorted(drug_names))
    return labels, events
