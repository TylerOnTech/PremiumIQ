# Deployment

PremiumIQ runs entirely on a laptop with DuckDB. BigQuery is the primary target the SQL is
written for, and the steps below describe how to run it there.

> **Status of the BigQuery path.** The project parses for the BigQuery target
> (`dbt parse --target bigquery`) and the loader, profile and adapter-specific macros are
> written for it. It has **not** been compiled or executed against BigQuery: compiling
> needs credentials, and none were used while building this project. Expect to fix
> dialect issues on the first run. The DuckDB path is fully built and tested.

## Local (DuckDB)

Requirements: Python 3.11+, `make`.

```bash
make install
```

```bash
make demo
```

```bash
make dashboard
```

`make demo` generates the clean baseline, computes control totals, injects defects, loads
DuckDB (`data/premiumiq.duckdb`), runs `dbt build` (seeds, models, unit tests, data tests)
and writes `reports/evaluation_defects.md`. `make demo-clean` does the same for the clean
baseline. On the default profile `make demo` took about 15 seconds on the Apple Silicon laptop
it was developed on (after `make install`).

## BigQuery

No step below creates paid resources automatically. You create the project and datasets
yourself and decide on budgets.

### 1. Project and authentication

1. Use a Google Cloud project with the BigQuery API enabled and billing configured as
   you see fit. The default profile volume is small (about 441,000 raw rows), but set a
   budget alert anyway.
2. Authenticate with Application Default Credentials:

   ```bash
   gcloud auth application-default login
   ```

   No service account key file is needed or supported by this repository. Never commit one.
3. Install the BigQuery extras:

   ```bash
   .venv/bin/pip install -e ".[dbt,bigquery,dashboard,dev]"
   ```

### 2. Configuration

Copy `.env.example` to `.env` and set:

| Variable | Example | Purpose |
|---|---|---|
| `PREMIUMIQ_TARGET` | `bigquery` | dbt target and loader target |
| `GCP_PROJECT_ID` | your project id | project for loads and models |
| `BQ_LOCATION` | `US` | dataset and job location |
| `BQ_RAW_DATASET` | `premiumiq_raw` | where extracts are loaded |
| `PREMIUMIQ_RAW_SCHEMA` | `premiumiq_raw` | where dbt reads sources (same as above) |
| `BQ_DBT_DATASET` | `premiumiq` | prefix for model datasets |
| `BQ_MAXIMUM_BYTES_BILLED` | `10000000000` | per-query cap; queries above it fail |

The Makefile reads `.env` automatically.

### 3. Datasets

The loader refuses to create datasets. Create the raw dataset explicitly:

```bash
bq --location=US mk --dataset YOUR_PROJECT:premiumiq_raw
```

dbt creates the model datasets (`premiumiq_staging`, `premiumiq_intermediate`,
`premiumiq_marts`, `premiumiq_reference`, `premiumiq_snapshots`) on first run; the
authenticated identity needs `bigquery.datasets.create` for that, or create them yourself
the same way.

Minimum roles for the identity: BigQuery Job User on the project, and BigQuery Data Editor
on the datasets.

### 4. Load and build

```bash
make generate controls inject
```

```bash
make ingest-bigquery VARIANT=defects
```

```bash
make build-bigquery
```

The loader writes each extract as Parquet with an explicit schema, `WRITE_TRUNCATE`,
partitioning and clustering from `src/premiumiq/schemas.py`, and records each load in
`premiumiq_raw._load_audit`. An unchanged file is skipped unless `--force` is given
(`make ingest-bigquery` passes it).

The evaluation script and the dashboard read DuckDB only. To evaluate a BigQuery build,
export the exception mart or point a DuckDB BigQuery extension at it; this is not wired up.

### 5. Cost controls

* `maximum_bytes_billed` on every dbt query (profile).
* Facts partitioned by month and clustered on join keys; marts are small aggregates.
* `fct_policy_transactions` is incremental (`merge`); the other models are tables
  rebuilt each run, which is cheap at these volumes. Revisit for larger profiles.

## Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request: ruff, sqlfluff, pytest,
then the full pipeline on the **small** profile in DuckDB (generate, controls, inject,
load, `dbt build`, evaluation for both datasets, integration tests).

`.github/workflows/integration.yml` is a manually triggered BigQuery run. It authenticates
with **workload identity federation**, with no keys in GitHub. It needs these repository
settings:

| Setting | Type | Value |
|---|---|---|
| `GCP_PROJECT_ID` | variable | project id |
| `GCP_WORKLOAD_IDENTITY_PROVIDER` | variable | `projects/…/locations/global/workloadIdentityPools/…/providers/…` |
| `GCP_SERVICE_ACCOUNT` | variable | service account email to impersonate |
| `BQ_LOCATION` | variable | e.g. `US` |

Without them the job stops at its first step with an explanatory message. The `ci`
workflow runs on every push (see the Actions tab for current results); the BigQuery
workflow has not been run.
