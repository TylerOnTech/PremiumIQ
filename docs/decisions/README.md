# Architecture decision records

| ADR | Decision |
|---|---|
| [0001](0001-integer-cents-and-rounding.md) | Integer cents and half-away-from-zero rounding for all financial arithmetic |
| [0002](0002-cumulative-allocation-on-a-month-spine.md) | Cumulative allocation evaluated on a month spine, not daily rows |
| [0003](0003-quarantine-instead-of-delete.md) | Quarantine invalid records in facts instead of filtering them out |
| [0004](0004-two-reporting-perspectives.md) | Report both accounting as-of and effective-date perspectives; never restate closed periods |
| [0005](0005-independent-control-engine.md) | Compute control totals with an independent Python engine from the clean extract |
| [0006](0006-duckdb-fallback-with-adapter-dispatch.md) | BigQuery as the target, DuckDB as the local fallback, via dispatched macros |
