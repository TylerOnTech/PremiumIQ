# ADR-0006 · BigQuery target, DuckDB fallback

**Status:** accepted

## Context

The project targets BigQuery, but must run, test and build in CI with no cloud account,
no credentials and no cost.

## Decision

Support two dbt targets. Isolate dialect differences (date arithmetic, integer division,
spines, decimal conversion) in dispatched macros, and BigQuery physical design
(partitioning, clustering, `merge`) in macros that no-op on DuckDB. CI builds and tests on
DuckDB; a separate, manually triggered workflow runs BigQuery with workload identity
federation.

## Consequences

Everything that runs on a laptop also runs in CI for free. BigQuery-specific SQL is not
exercised by CI. In this repository the BigQuery target parses but has not been compiled
or executed (see [deployment.md](../deployment.md)).
