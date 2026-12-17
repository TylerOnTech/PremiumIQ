# Architecture

## Pipeline

```mermaid
flowchart LR
    subgraph Python["Python (src/premiumiq)"]
        GEN["generator.py<br/>synthetic policy lifecycle"] --> CLEAN[("data/generated/clean<br/>10 raw CSV extracts")]
        CLEAN --> CTRL["controls.py<br/>independent control totals<br/>(Python recognition engine)"]
        CTRL --> CLEAN
        CLEAN --> INJ["defects.py<br/>defect injection + manifest"]
        INJ --> DEF[("data/generated/defects<br/>extracts + defect_manifest.csv")]
    end
    CLEAN & DEF --> LOAD["ingest.py<br/>typed Arrow load + load audit"]
    LOAD --> RAW[("raw schema<br/>DuckDB or BigQuery")]
    subgraph dbt["dbt (dbt_premiumiq)"]
        RAW --> STG["staging<br/>10 views"]
        STG --> INT["intermediate<br/>validation, schedules,<br/>reconciliation"]
        INT --> FACT["facts & dimensions"]
        FACT --> MART["reporting marts"]
        INT --> EXC["exception marts"]
        MART --> SNAP["snapshot<br/>month-end close history"]
    end
    MART & EXC --> DASH["Streamlit dashboard"]
    EXC --> EVAL["evaluate_reconciliation.py<br/>recall / precision vs manifest"]
    DEF -. manifest .-> EVAL
```

Two independent implementations of premium recognition exist on purpose. The SQL engine
(`int_premium_allocation_components` → `int_premium_recognition_schedule`) produces the
reported figures; the Python engine (`premiumiq.premium`) produces the control totals that
the warehouse is reconciled against, and is the reference in
`tests/test_integration_warehouse.py`, which compares the two for every policy term and
month.

## Layers

| Layer | Schema | Materialization | Responsibility |
|---|---|---|---|
| raw | `raw` | loaded tables | Extracts exactly as delivered, plus `ingested_at` and the `_load_audit` table. |
| staging | `staging` | view | Rename, cast money to `NUMERIC(18,2)`, normalise codes, add `delivery_sequence`. No rows removed, no business logic. |
| intermediate | `intermediate` | table | Validation and quarantine, allocation components, monthly schedule, coverage segments, cash and commission reconciliation, control comparison, rule violations. |
| marts: facts | `marts` | table / incremental | One row per business event; trusted and quarantined rows with `is_trusted`. |
| marts: dimensions | `marts` | table | Customer, policy, policy term, agency, product, date, accounting period. |
| marts: reporting | `marts` | table | Premium, unearned rollforward, receivables, billing and commission reconciliation, exceptions, month-end close. |
| reference | `reference` | seed | Commission rate schedule, products, rule catalog. |
| snapshots | `snapshots` | snapshot | `snap_month_end_close`, check strategy on the close figures. |

On DuckDB, dbt prefixes custom schemas with the target schema (`main_staging`,
`main_marts`, …). On BigQuery each becomes a dataset with the profile's dataset prefix.

### Incremental fact

`fct_policy_transactions` is incremental (`merge` on BigQuery, `delete+insert` on DuckDB,
unique key `transaction_id`). A transaction's trust status depends on the other
transactions on its term (reversal pairs, cancellation premium), so an incremental run
**rebuilds every transaction on any term that received rows** within
`incremental_lookback_days` of the latest load already in the table, rather than appending
new rows only. Verified: a second run with no new data reproduces the full-refresh table
exactly (same row count and row hash). A run with newly arriving late transactions has not
been exercised by a test.

### BigQuery physical design

Raw tables are loaded with explicit schemas, partitioned by their main date and clustered by
their join keys (`src/premiumiq/schemas.py`). Fact models partition by month on the
reporting date and cluster on the main join key (`bq_partition` / `bq_cluster` macros,
which return nothing on DuckDB). The profile sets `maximum_bytes_billed`, so a runaway query
fails instead of billing.

### Cross-warehouse SQL

Adapter differences are isolated in dispatched macros (`macros/dates.sql`,
`macros/financial_math.sql`): integer division, date differences, month arithmetic, date
spines and decimal conversion. DuckDB returns `DOUBLE` for decimal division, so amounts are
converted from cents by multiplying by `0.01` in a `DECIMAL` context instead of dividing.

## Entity relationships

```mermaid
erDiagram
    dim_customer ||--o{ dim_policy : holds
    dim_agency ||--o{ dim_policy : writes
    dim_insurance_product ||--o{ dim_policy : "product of"
    dim_policy ||--|{ dim_policy_term : "renews as"
    dim_policy_term ||--o{ fct_policy_transactions : "changed by"
    dim_policy_term ||--o{ fct_monthly_earned_premium : "earns"
    dim_policy_term ||--o{ fct_billing_transactions : "billed by"
    dim_policy ||--|| billing_account : "billed through"
    billing_account ||--o{ fct_payments : "paid by"
    fct_policy_transactions ||--o{ fct_commissions : "commissioned by"
    dim_agency ||--o{ fct_commissions : "paid to"
    dim_accounting_period ||--o{ fct_policy_transactions : "recognized in"
    dim_date ||--o{ dim_accounting_period : contains
```

`billing_account` is not a separate table: each policy has exactly one billing account
(`dim_policy.billing_account_id`, tested unique).

## Policy term lifecycle

```mermaid
stateDiagram-v2
    [*] --> PendingEffective: new business or renewal processed
    PendingEffective --> InForce: effective date reached
    InForce --> InForce: endorsement / reversal
    InForce --> Cancelled: cancellation (customer or nonpayment)
    Cancelled --> InForce: reinstatement (coverage gap earns nothing)
    InForce --> Expired: expiration date reached
    Expired --> [*]
    Expired --> PendingEffective: renewal creates a new term
    Cancelled --> [*]
```

Renewal creates a **new policy term** with its own identifier; history is never
overwritten. The generator processes a renewal 25–35 days before the new term starts and
only if that processing date is on or before the data as-of date.

## Repository layout

```
src/premiumiq/        generator, controls, defect injection, ingestion, evaluation
scripts/              command-line entry points used by the Makefile and CI
dbt_premiumiq/        dbt project: models, macros, seeds, snapshot, tests
dashboard/            Streamlit app (app.py, views/, charts.py, data.py)
tests/                pytest: unit, integration (warehouse), dashboard smoke tests
docs/                 methodology, rules, close process, deployment, tickets, ADRs
```
