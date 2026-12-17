"""File-based pipeline steps behind the scripts/ command-line entry points."""

from __future__ import annotations

import csv
import logging
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from premiumiq.config import DefectConfig, GeneratorConfig, dataset_dir
from premiumiq.controls import build_controls
from premiumiq.defects import MANIFEST_COLUMNS, inject
from premiumiq.generator import generate
from premiumiq.tableio import read_table, read_tables, write_tables

log = logging.getLogger(__name__)
CONTROL_TABLE = "raw_accounting_control_totals"


def _metadata_path(directory: Path) -> Path:
    return directory / "_metadata.json"


def load_generator_config(directory: Path) -> GeneratorConfig:
    import json
    from datetime import date

    meta = json.loads(_metadata_path(directory).read_text())["generator_config"]
    for key in ("history_start", "data_as_of"):
        meta[key] = date.fromisoformat(meta[key])
    return GeneratorConfig(**meta)


def run_generate(cfg: GeneratorConfig) -> dict[str, int]:
    tables = generate(cfg)
    out = dataset_dir("clean")
    counts = {k: len(v) for k, v in tables.items()}
    write_tables(
        tables, out, {"generator_config": asdict(cfg), "row_counts": counts, "variant": "clean"}
    )
    log.info("wrote clean baseline to %s", out)
    return counts


def run_controls() -> int:
    clean = dataset_dir("clean")
    cfg = load_generator_config(clean)
    tables = read_tables(
        clean,
        [
            "raw_policies",
            "raw_policy_terms",
            "raw_policy_transactions",
            "raw_billing_transactions",
            "raw_payments",
            "raw_commission_transactions",
        ],
    )
    controls = build_controls(tables, cfg)
    write_tables({CONTROL_TABLE: controls}, clean)
    log.info("wrote %d independent control totals", len(controls))
    return len(controls)


def run_inject(cfg: DefectConfig) -> Counter:
    clean = dataset_dir("clean")
    tables = read_tables(clean)
    controls = tables.pop(CONTROL_TABLE)
    corrupted, manifest = inject(tables, controls, cfg)
    out = dataset_dir("defects")
    import json

    meta = json.loads(_metadata_path(clean).read_text())
    meta["variant"] = "defects"
    meta["row_counts"] = {k: len(v) for k, v in corrupted.items()}
    meta["defect_config"] = asdict(cfg)
    write_tables(corrupted, out, meta)
    with (out / "defect_manifest.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS)
        writer.writeheader()
        writer.writerows(manifest)
    counts = Counter(m["defect_category"] for m in manifest)
    log.info("injected %d defects into %s", len(manifest), out)
    return counts


def ensure_controls_exist(directory: Path) -> None:
    read_table(directory, CONTROL_TABLE)
