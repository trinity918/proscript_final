"""
Main ingestion script. Run from the xyz/ directory:
    python -m data_sources.run_ingestion

Downloads OpenFDA drug labels and adverse events, then preprocesses into
retrieval-ready JSON files under data_sources/processed/.
"""
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data_sources.downloader import download_all
from data_sources.preprocessor import process_all
from data_sources.loader import dataset_stats

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def main():
    logger.info("=== Phase 0: Medical Dataset Ingestion ===")
    logger.info("Source: OpenFDA (api.fda.gov)")
    logger.info("")

    logger.info("Step 1: Downloading raw data...")
    raw_labels, raw_events = download_all()
    logger.info(f"  Raw labels: {len(raw_labels)}")
    logger.info(f"  Raw event drugs: {len(raw_events)}")

    logger.info("Step 2: Preprocessing...")
    stats = process_all(raw_labels, raw_events)
    for k, v in stats.items():
        logger.info(f"  {k}: {v}")

    logger.info("Step 3: Verification...")
    final = dataset_stats()
    logger.info("")
    logger.info("=== Dataset Summary ===")
    logger.info(f"  Drugs indexed:         {final['drugs_indexed']}")
    logger.info(f"  Adverse event drugs:   {final['adverse_event_drugs']}")
    logger.info(f"  Total adverse reports:  {final['total_adverse_reports']}")
    logger.info(f"  Drug interactions:     {final['drug_interactions']}")
    logger.info(f"  Data available:        {final['data_available']}")
    logger.info("")
    logger.info("Ingestion complete. Processed files in data_sources/processed/")


if __name__ == "__main__":
    main()
