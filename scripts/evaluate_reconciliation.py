"""Summarize reconciliation results and score exception detection.

--variant defects  compares exceptions with data/generated/defects/defect_manifest.csv
--variant clean    asserts the clean baseline reconciles: every check passes and
                   the only exceptions are legitimate business exceptions.
Exits non-zero when an assertion fails. Reads the local DuckDB warehouse.
"""

import argparse
import json
import sys

import _bootstrap  # noqa: F401

from premiumiq.config import REPO_ROOT, WarehouseConfig, dataset_dir
from premiumiq.evaluation import (
    NON_DETECTOR_RULES,
    evaluate,
    fetch_duckdb,
    read_manifest,
    write_reports,
)

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--variant", choices=["clean", "defects"], default="defects")
parser.add_argument("--min-recall", type=float, default=0.95)
parser.add_argument("--min-precision", type=float, default=0.95)
args = parser.parse_args()

cfg = WarehouseConfig.from_env()
exceptions, checks, periods = fetch_duckdb(cfg.duckdb_path)
manifest = (
    read_manifest(dataset_dir(args.variant) / "defect_manifest.csv")
    if args.variant == "defects"
    else []
)
result = evaluate(exceptions, manifest, checks, periods)
json_path, md_path = write_reports(result, REPO_ROOT / "reports", args.variant)
print(md_path.read_text())

failures = []
if args.variant == "clean":
    unexpected = [e for e in exceptions if e["rule_id"] not in NON_DETECTOR_RULES]
    if unexpected:
        failures.append(f"{len(unexpected)} exceptions on the clean baseline")
    failed = [c for c in checks if c["check_status"] != "PASS"]
    if failed:
        failures.append(f"non-passing checks on the clean baseline: {failed}")
else:
    o = result.overall
    if o["recall"] is None or o["recall"] < args.min_recall:
        failures.append(f"recall {o['recall']} below {args.min_recall}")
    if o["precision"] is None or o["precision"] < args.min_precision:
        failures.append(f"precision {o['precision']} below {args.min_precision}")
if failures:
    print("EVALUATION FAILED:\n- " + "\n- ".join(failures), file=sys.stderr)
    sys.exit(1)
print(json.dumps({"status": "ok", "report": str(md_path)}))
