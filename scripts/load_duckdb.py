"""Load generated extracts into the local DuckDB warehouse (schema `raw`)."""

import argparse
import json

import _bootstrap  # noqa: F401

from premiumiq.config import WarehouseConfig, dataset_dir
from premiumiq.ingest import load_duckdb

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--variant", choices=["clean", "defects"], default="defects")
parser.add_argument("--table", action="append", help="load only this raw table (repeatable)")
parser.add_argument("--force", action="store_true", help="reload even if the file is unchanged")
args = parser.parse_args()

cfg = WarehouseConfig.from_env()
result = load_duckdb(dataset_dir(args.variant), cfg.duckdb_path, "raw", args.table, args.force)
print(json.dumps(result, indent=2))
