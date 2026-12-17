# ADR-0001 · Integer cents and half-away-from-zero rounding

**Status:** accepted

## Context

Premium is split into daily and monthly slices, prorated for cancellations and multiplied
by commission rates. Floating point accumulates binary error; `NUMERIC` division differs
between BigQuery and DuckDB (DuckDB returns `DOUBLE`); and rounding each slice
independently leaves residues that make slices fail to sum to the premium.

## Decision

* Store money as `NUMERIC(18,2)`; compute inside the recognition engine in integer cents.
* Round half away from zero with integer arithmetic only:
  `sign(n) × floor((2·abs(n) + d) / (2·d))`.
* Implement the formula once per language (`macros/financial_math.sql`,
  `premiumiq.money`) and test both against the same hand-computed values.

## Consequences

Results are identical on both warehouses and in Python. Convert back to decimals only at
the mart boundary, by multiplying by 0.01 in a `DECIMAL` context. Integer intermediate
values must fit in `INT64` (premium cents × days is far below the limit).
