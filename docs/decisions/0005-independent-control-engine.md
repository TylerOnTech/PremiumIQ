# ADR-0005 · Independent control engine

**Status:** accepted

## Context

Reconciling a warehouse to totals derived from the same SQL proves nothing. Real control
totals come from other systems (general ledger, billing subledger, bank).

## Decision

Compute control totals in Python (`premiumiq.controls`, `premiumiq.premium`) from the clean
extract, before defects are injected, with code that shares nothing with the SQL models.
Load them as a raw table like any other source. Use the same Python engine as the
reference in the warehouse integration test.

## Consequences

* A SQL recognition bug shows up as a control failure on the clean baseline.
* An injected control misstatement shows up as DQ020 on the defects dataset.
* Two implementations must be maintained; the unit tests pin both to the same worked values.
