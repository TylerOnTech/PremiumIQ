"""Load generated raw extracts into DuckDB (local) or BigQuery (primary target).

Both loaders:

* read the CSV extracts with an explicit Arrow schema (decimal128 for money),
* add an ``ingested_at`` timestamp,
* replace the table contents for the batch (extracts are full snapshots), and
* record a SHA-256 checksum per table in ``_load_audit`` so re-running the same
  extract is a no-op unless ``force`` is set.
"""

from __future__ import annotations

import hashlib
import logging
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from premiumiq.schemas import RAW_TABLES, Column, TableSchema

log = logging.getLogger(__name__)

ARROW_TYPES = {
    "STRING": pa.string(),
    "DATE": pa.date32(),
    "TIMESTAMP": pa.timestamp("us"),
    "INT64": pa.int64(),
}


def arrow_type(col: Column) -> pa.DataType:
    if col.type == "NUMERIC":
        return pa.decimal128(col.precision or 38, col.scale or 9)
    return ARROW_TYPES[col.type]


def duckdb_type(col: Column) -> str:
    if col.type == "NUMERIC":
        return f"DECIMAL({col.precision},{col.scale})"
    return {"STRING": "VARCHAR", "DATE": "DATE", "TIMESTAMP": "TIMESTAMP", "INT64": "BIGINT"}[
        col.type
    ]


def file_checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_extract(directory: Path, schema: TableSchema, loaded_at: datetime) -> pa.Table:
    path = directory / f"{schema.name}.csv"
    if not path.exists():
        raise FileNotFoundError(
            f"required source file {path} not found; run `make generate controls inject`"
        )
    column_types = {c.name: arrow_type(c) for c in schema.file_columns}
    table = pacsv.read_csv(
        path,
        convert_options=pacsv.ConvertOptions(
            column_types=column_types,
            include_columns=[c.name for c in schema.file_columns],
            strings_can_be_null=True,
            quoted_strings_can_be_null=True,
        ),
    )
    for col in schema.file_columns:
        if col.required and table[col.name].null_count:
            raise ValueError(f"{schema.name}.{col.name} is required but has nulls")
    stamp = pa.array([loaded_at] * table.num_rows, type=pa.timestamp("us"))
    return table.append_column("ingested_at", stamp)


def _select_tables(tables: list[str] | None) -> list[TableSchema]:
    names = tables or list(RAW_TABLES)
    unknown = set(names) - set(RAW_TABLES)
    if unknown:
        raise ValueError(f"unknown tables: {sorted(unknown)}")
    return [RAW_TABLES[n] for n in names]


def load_duckdb(
    directory: Path,
    db_path: Path,
    schema_name: str = "raw",
    tables: list[str] | None = None,
    force: bool = False,
) -> dict[str, str]:
    import duckdb

    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    results: dict[str, str] = {}
    try:
        con.execute(f"create schema if not exists {schema_name}")
        con.execute(f"""
            create table if not exists {schema_name}._load_audit (
                table_name varchar, batch_id varchar, source_path varchar, checksum varchar,
                row_count bigint, loaded_at timestamp, status varchar, message varchar)""")
        loaded_at = datetime.now(UTC).replace(tzinfo=None)
        for schema in _select_tables(tables):
            path = directory / f"{schema.name}.csv"
            checksum = file_checksum(path) if path.exists() else None
            previous = con.execute(
                f"""select checksum from {schema_name}._load_audit
                    where table_name = ? and status = 'LOADED'
                    order by loaded_at desc limit 1""",
                [schema.name],
            ).fetchone()
            if not force and previous and previous[0] == checksum:
                log.info("%s unchanged since last load; skipping", schema.name)
                results[schema.name] = "SKIPPED_UNCHANGED"
                continue
            try:
                arrow = read_extract(directory, schema, loaded_at)
                cols = ", ".join(f"{c.name} {duckdb_type(c)}" for c in schema.all_columns)
                con.execute(f"create or replace table {schema_name}.{schema.name} ({cols})")
                con.register("incoming", arrow)
                con.execute(f"insert into {schema_name}.{schema.name} select * from incoming")
                con.unregister("incoming")
                batch = arrow["batch_id"][0].as_py() if arrow.num_rows else None
                con.execute(
                    f"insert into {schema_name}._load_audit values (?,?,?,?,?,?,?,?)",
                    [
                        schema.name,
                        batch,
                        str(path),
                        checksum,
                        arrow.num_rows,
                        loaded_at,
                        "LOADED",
                        None,
                    ],
                )
                log.info("loaded %s (%d rows)", schema.name, arrow.num_rows)
                results[schema.name] = f"LOADED {arrow.num_rows}"
            except Exception as exc:
                con.execute(
                    f"insert into {schema_name}._load_audit values (?,?,?,?,?,?,?,?)",
                    [
                        schema.name,
                        None,
                        str(path),
                        checksum,
                        0,
                        loaded_at,
                        "FAILED",
                        str(exc)[:500],
                    ],
                )
                log.error("failed to load %s: %s", schema.name, exc)
                raise
    finally:
        con.close()
    return results


def bigquery_schema(schema: TableSchema):
    from google.cloud import bigquery

    fields = []
    for c in schema.all_columns:
        kwargs = {}
        if c.type == "NUMERIC":
            kwargs = {"precision": c.precision, "scale": c.scale}
        fields.append(
            bigquery.SchemaField(
                c.name,
                c.type,
                mode="REQUIRED" if c.required else "NULLABLE",
                description=c.description or None,
                **kwargs,
            )
        )
    return fields


def load_bigquery(
    directory: Path,
    project: str,
    dataset: str,
    location: str,
    tables: list[str] | None = None,
    force: bool = False,
) -> dict[str, str]:
    """Load extracts to BigQuery using Application Default Credentials.

    The dataset must already exist (create it explicitly; this loader does not
    provision resources). Each table is loaded with WRITE_TRUNCATE.
    """
    from google.api_core.exceptions import NotFound
    from google.cloud import bigquery

    client = bigquery.Client(project=project, location=location)
    try:
        client.get_dataset(f"{project}.{dataset}")
    except NotFound as exc:
        raise RuntimeError(
            f"BigQuery dataset {project}.{dataset} does not exist. Create it first, e.g. "
            f"`bq --location={location} mk --dataset {project}:{dataset}`"
        ) from exc

    audit_id = f"{project}.{dataset}._load_audit"
    client.query(f"""
        create table if not exists `{audit_id}` (
            table_name string, batch_id string, source_path string, checksum string,
            row_count int64, loaded_at timestamp, status string, message string)""").result()
    loaded_at = datetime.now(UTC).replace(tzinfo=None)
    results: dict[str, str] = {}
    for schema in _select_tables(tables):
        path = directory / f"{schema.name}.csv"
        checksum = file_checksum(path) if path.exists() else None
        rows = list(
            client.query(
                f"""select checksum from `{audit_id}` where table_name = @t and status = 'LOADED'
                order by loaded_at desc limit 1""",
                job_config=bigquery.QueryJobConfig(
                    query_parameters=[bigquery.ScalarQueryParameter("t", "STRING", schema.name)]
                ),
            ).result()
        )
        if not force and rows and rows[0]["checksum"] == checksum:
            results[schema.name] = "SKIPPED_UNCHANGED"
            continue
        arrow = read_extract(directory, schema, loaded_at)
        job_config = bigquery.LoadJobConfig(
            source_format=bigquery.SourceFormat.PARQUET,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
            schema=bigquery_schema(schema),
        )
        if schema.partition_field:
            job_config.time_partitioning = bigquery.TimePartitioning(
                type_=bigquery.TimePartitioningType.MONTH, field=schema.partition_field
            )
        if schema.cluster_fields:
            job_config.clustering_fields = list(schema.cluster_fields)
        table_id = f"{project}.{dataset}.{schema.name}"
        status, message = "LOADED", None
        try:
            with tempfile.NamedTemporaryFile(suffix=".parquet") as tmp:
                pq.write_table(arrow, tmp.name)
                with open(tmp.name, "rb") as fh:
                    client.load_table_from_file(fh, table_id, job_config=job_config).result()
            results[schema.name] = f"LOADED {arrow.num_rows}"
        except Exception as exc:
            status, message = "FAILED", str(exc)[:500]
            raise
        finally:
            client.query(
                f"insert into `{audit_id}` values (@t, @b, @p, @c, @n, @l, @s, @m)",
                job_config=bigquery.QueryJobConfig(
                    query_parameters=[
                        bigquery.ScalarQueryParameter("t", "STRING", schema.name),
                        bigquery.ScalarQueryParameter(
                            "b", "STRING", arrow["batch_id"][0].as_py() if arrow.num_rows else None
                        ),
                        bigquery.ScalarQueryParameter("p", "STRING", str(path)),
                        bigquery.ScalarQueryParameter("c", "STRING", checksum),
                        bigquery.ScalarQueryParameter(
                            "n", "INT64", arrow.num_rows if status == "LOADED" else 0
                        ),
                        bigquery.ScalarQueryParameter("l", "TIMESTAMP", loaded_at),
                        bigquery.ScalarQueryParameter("s", "STRING", status),
                        bigquery.ScalarQueryParameter("m", "STRING", message),
                    ]
                ),
            ).result()
    return results
