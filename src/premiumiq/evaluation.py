"""Evaluate warehouse exception detection against the synthetic defect manifest.

The manifest is read only here, after dbt has run; no SQL model reads it.
A manifest entry is detected when an exception exists with the expected rule
and the same (source_table, source_record_id).
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from premiumiq.defects import EXPECTED_RULE

MART_SCHEMA_DUCKDB = "main_marts"
INTERMEDIATE_SCHEMA_DUCKDB = "main_intermediate"
# Rules that report legitimate business exceptions or explained variances; they
# are not defect detectors and are excluded from precision.
NON_DETECTOR_RULES = {"DQ023", "REC006"}


@dataclass
class EvaluationResult:
    by_category: list[dict[str, Any]]
    by_rule: list[dict[str, Any]]
    overall: dict[str, Any]
    checks: list[dict[str, Any]]
    periods: list[dict[str, Any]]

    def as_dict(self) -> dict[str, Any]:
        return {
            "overall": self.overall,
            "by_category": self.by_category,
            "by_rule": self.by_rule,
            "reconciliation_checks": self.checks,
            "period_status": self.periods,
        }


def fetch_duckdb(db_path: Path) -> tuple[list[dict], list[dict], list[dict]]:
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:

        def rows(sql: str) -> list[dict]:
            cur = con.execute(sql)
            names = [d[0] for d in cur.description]
            return [dict(zip(names, r, strict=True)) for r in cur.fetchall()]

        exceptions = rows(f"""select rule_id, severity, source_table, source_record_id
                              from {MART_SCHEMA_DUCKDB}.mart_financial_quality_exceptions""")
        checks = rows(f"""select check_family, check_status, count(*) as checks,
                                 sum(abs(variance_amount)) as abs_variance,
                                 sum(abs(unexplained_variance_amount)) as abs_unexplained_variance
                          from {INTERMEDIATE_SCHEMA_DUCKDB}.int_reconciliation_checks
                          group by 1, 2 order by 1, 2""")
        periods = rows(f"""select period_status, count(*) as periods
                           from {MART_SCHEMA_DUCKDB}.mart_month_end_close group by 1 order by 1""")
    finally:
        con.close()
    return exceptions, checks, periods


def read_manifest(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


def evaluate(
    exceptions: list[dict], manifest: list[dict], checks: list[dict], periods: list[dict]
) -> EvaluationResult:
    found = {(e["rule_id"], e["source_table"], e["source_record_id"]) for e in exceptions}
    manifest_keys = {
        (m["expected_rule_id"], m["source_table"], m["source_record_id"]) for m in manifest
    }

    by_category = []
    for category in sorted({m["defect_category"] for m in manifest}):
        entries = [m for m in manifest if m["defect_category"] == category]
        detected = sum(
            (m["expected_rule_id"], m["source_table"], m["source_record_id"]) in found
            for m in entries
        )
        by_category.append(
            {
                "defect_category": category,
                "expected_rule_id": EXPECTED_RULE[category],
                "injected": len(entries),
                "detected": detected,
                "recall": round(detected / len(entries), 4) if entries else None,
            }
        )

    exceptions_by_rule: dict[str, list[dict]] = defaultdict(list)
    for e in exceptions:
        exceptions_by_rule[e["rule_id"]].append(e)
    detector_rules = set(EXPECTED_RULE.values())
    by_rule = []
    for rule_id in sorted(exceptions_by_rule):
        rule_exceptions = exceptions_by_rule[rule_id]
        entry: dict[str, Any] = {"rule_id": rule_id, "exceptions": len(rule_exceptions)}
        if rule_id in detector_rules:
            tp = sum(
                (rule_id, e["source_table"], e["source_record_id"]) in manifest_keys
                for e in rule_exceptions
            )
            entry.update(
                true_positives=tp,
                false_positives=len(rule_exceptions) - tp,
                precision=round(tp / len(rule_exceptions), 4) if manifest else None,
            )
        else:
            entry["precision"] = (
                "not a defect detector"
                if rule_id in NON_DETECTOR_RULES
                else "reconciliation consequence (no manifest mapping)"
            )
        by_rule.append(entry)

    detector_exceptions = [e for e in exceptions if e["rule_id"] in detector_rules]
    tp_total = sum(
        (e["rule_id"], e["source_table"], e["source_record_id"]) in manifest_keys
        for e in detector_exceptions
    )
    detected_total = sum(c["detected"] for c in by_category)
    overall = {
        "manifest_entries": len(manifest),
        "detected_entries": detected_total,
        "recall": round(detected_total / len(manifest), 4) if manifest else None,
        "detector_exceptions": len(detector_exceptions),
        "true_positives": tp_total,
        "precision": round(tp_total / len(detector_exceptions), 4)
        if detector_exceptions and manifest
        else None,
        "exceptions_total": len(exceptions),
        "exceptions_by_severity": dict(Counter(e["severity"] for e in exceptions)),
    }
    return EvaluationResult(by_category, by_rule, overall, checks, periods)


def to_markdown(result: EvaluationResult, variant: str) -> str:
    lines = [f"# Reconciliation and detection evaluation ({variant} dataset)", ""]
    o = result.overall
    lines += [
        f"- Exceptions reported: {o['exceptions_total']} {o['exceptions_by_severity']}",
        f"- Manifest entries: {o['manifest_entries']}; detected: {o['detected_entries']}; "
        f"recall: {o['recall']}",
        f"- Detector-rule exceptions: {o['detector_exceptions']}; true positives: "
        f"{o['true_positives']}; precision: {o['precision']}",
        "",
        "## Reconciliation checks",
        "",
        "| family | status | checks | abs variance | abs unexplained variance |",
        "|---|---|---:|---:|---:|",
    ]
    lines += [
        f"| {c['check_family']} | {c['check_status']} | {c['checks']} | "
        f"{c['abs_variance']} | {c['abs_unexplained_variance']} |"
        for c in result.checks
    ]
    lines += ["", "## Month-end period status", "", "| status | periods |", "|---|---:|"]
    lines += [f"| {p['period_status']} | {p['periods']} |" for p in result.periods]
    if result.by_category:
        lines += [
            "",
            "## Detection by defect category",
            "",
            "| category | rule | injected | detected | recall |",
            "|---|---|---:|---:|---:|",
        ]
        lines += [
            f"| {c['defect_category']} | {c['expected_rule_id']} | {c['injected']} | "
            f"{c['detected']} | {c['recall']} |"
            for c in result.by_category
        ]
    lines += [
        "",
        "## Exceptions by rule",
        "",
        "| rule | exceptions | precision |",
        "|---|---:|---|",
    ]
    lines += [f"| {r['rule_id']} | {r['exceptions']} | {r['precision']} |" for r in result.by_rule]
    return "\n".join(lines) + "\n"


def write_reports(result: EvaluationResult, out_dir: Path, variant: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"evaluation_{variant}.json"
    md_path = out_dir / f"evaluation_{variant}.md"
    json_path.write_text(json.dumps(result.as_dict(), indent=2, default=str))
    md_path.write_text(to_markdown(result, variant))
    return json_path, md_path
