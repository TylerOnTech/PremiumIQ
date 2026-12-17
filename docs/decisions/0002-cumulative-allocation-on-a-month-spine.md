# ADR-0002 · Cumulative allocation on a month spine

**Status:** accepted

## Context

Daily pro-rata recognition is often implemented by expanding every term to one row per
day: about 365 rows per layer, hundreds of millions of rows at carrier scale, and rounding
per day.

## Decision

Define one function per premium layer, `cumulative(d)`: the rounded premium allocated to
days before `d`. Join each allocation component to the months its interval overlaps (a
month spine) and compute each slice as `cumulative(slice_end) − cumulative(slice_start)`.
Cancellations and reinstatements are signed components of existing layers, not new
layers.

## Consequences

* 12 or 13 rows per layer instead of 365.
* Slices telescope: they sum exactly to the layer premium, and a cancellation offsets
  exactly what the layer would have earned after it.
* Any other partition (daily, quarterly) produced the same way is consistent with the
  monthly one.
* Assumes at most one cancellation and one reinstatement per term, which covers the
  synthetic data. Multiple cancel/reinstate cycles would need the component logic extended.
