# ADR-0003 · Quarantine instead of delete

**Status:** accepted

## Context

Filtering invalid records out of staging makes reported totals look clean while silently
disagreeing with the source and the ledger, and leaves nothing to investigate.

## Decision

Keep every first-delivered record in its fact table. Records that fail a blocking rule get
`is_trusted = false` and a `quarantine_reason`; trusted reporting reads only trusted rows.
Duplicate deliveries are kept in staging (with `delivery_sequence > 1`) and reported, but
excluded from facts. Term-level failures cascade to all transactions on the term.

## Consequences

* Source-to-fact completeness (REC005) can be proven every run.
* Control variances can be explained by quarantined amounts (REC006) instead of failing.
* Every consumer must filter on `is_trusted` or use trusted columns
  (`trusted_written_premium_amount`); marts do this for them.
