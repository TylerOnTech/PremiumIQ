# ADR-0004 · Two reporting perspectives; closed periods are never restated

**Status:** accepted

## Context

A transaction processed after a period closed changes premium for months already
reported. Accounting needs the books as they were closed; actuarial and planning analysis
needs development by coverage month.

## Decision

* Assign each transaction to an accounting period: its posting month, moved forward to the
  first period open on its processing date (close on day 5 of the following month).
  Late postings are flagged DQ023 as legitimate, not errors.
* Produce every premium mart for both `ACCOUNTING_AS_OF` (recognize in
  `greatest(accounting period, allocation month)`) and `EFFECTIVE_DATE` (recognize in the
  allocation month).
* Compute unearned premium from future allocations, independently of earned.

## Consequences

The two perspectives agree in total and differ in timing. As-of figures for a closed month
never change after close; the snapshot makes any change that does occur visible. Users
must choose a perspective: summing across perspectives double counts.
