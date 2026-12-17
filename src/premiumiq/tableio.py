"""CSV serialization for generated raw tables.

In memory, NUMERIC(18,2) values are integer cents, NUMERIC(9,4) values are
strings, DATE values are ``date`` and TIMESTAMP values are ``datetime``.
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from premiumiq.money import fmt_cents, to_cents
from premiumiq.schemas import RAW_TABLES, Column

Row = dict[str, Any]
Tables = dict[str, list[Row]]


def _serialize(col: Column, value: Any) -> str:
    if value is None:
        return ""
    if col.type == "NUMERIC" and col.scale == 2:
        return fmt_cents(value) if isinstance(value, int) else str(value)
    if col.type == "DATE":
        return value.isoformat() if isinstance(value, date) else str(value)
    if col.type == "TIMESTAMP":
        return value.strftime("%Y-%m-%d %H:%M:%S") if isinstance(value, datetime) else str(value)
    return str(value)


def _parse(col: Column, raw: str) -> Any:
    if raw == "":
        return None
    if col.type == "NUMERIC" and col.scale == 2:
        return to_cents(raw)
    if col.type == "DATE":
        return date.fromisoformat(raw)
    if col.type == "TIMESTAMP":
        return datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    if col.type == "INT64":
        return int(raw)
    return raw


def write_tables(tables: Tables, directory: Path, metadata: dict[str, Any] | None = None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        schema = RAW_TABLES[name]
        with (directory / f"{name}.csv").open("w", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(schema.column_names)
            for row in rows:
                writer.writerow([_serialize(c, row.get(c.name)) for c in schema.file_columns])
    if metadata is not None:
        (directory / "_metadata.json").write_text(json.dumps(metadata, indent=2, default=str))


def read_table(directory: Path, name: str) -> list[Row]:
    schema = RAW_TABLES[name]
    by_name = {c.name: c for c in schema.file_columns}
    path = directory / f"{name}.csv"
    if not path.exists():
        raise FileNotFoundError(f"missing source file {path}; run `make generate` first")
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        missing = set(by_name) - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name} is missing columns: {sorted(missing)}")
        return [{k: _parse(by_name[k], v) for k, v in rec.items()} for rec in reader]


def read_tables(directory: Path, names: list[str] | None = None) -> Tables:
    return {n: read_table(directory, n) for n in (names or list(RAW_TABLES))}
