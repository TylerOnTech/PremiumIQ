"""Load generated extracts into the BigQuery raw dataset.

Requires GCP_PROJECT_ID (and optionally BQ_RAW_DATASET, BQ_LOCATION) in the
environment or .env, and Application Default Credentials
(`gcloud auth application-default login` or workload identity in CI).
"""

import argparse
import json

import _bootstrap  # noqa: F401

from premiumiq.config import WarehouseConfig, dataset_dir
from premiumiq.ingest import load_bigquery

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--variant", choices=["clean", "defects"], default="defects")
parser.add_argument("--table", action="append", help="load only this raw table (repeatable)")
parser.add_argument("--force", action="store_true", help="reload even if the file is unchanged")
args = parser.parse_args()

cfg = WarehouseConfig.from_env()
if not cfg.gcp_project:
    raise SystemExit("GCP_PROJECT_ID is not set. Copy .env.example to .env and fill it in.")
result = load_bigquery(
    dataset_dir(args.variant),
    cfg.gcp_project,
    cfg.bq_raw_dataset,
    cfg.bq_location,
    args.table,
    args.force,
)
print(json.dumps(result, indent=2))
