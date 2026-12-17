# Financial methodology

This document defines how PremiumIQ recognizes premium, assigns transactions to
accounting periods, and computes the balances it reconciles. It describes a
simplified model of personal lines property and casualty premium accounting, built
for synthetic data. It is not a statement of any carrier's accounting policy and it
is not statutory or GAAP guidance.

## 1. Conventions

| Topic | Convention |
|---|---|
| Money | Stored as `NUMERIC(18,2)` (BigQuery) / `DECIMAL(18,2)` (DuckDB). Calculations inside the recognition engine use **integer cents**; no floating point touches an amount. |
| Rounding | Half away from zero: `sign(n) × floor((2·abs(n) + d) / (2·d))` for an integer ratio `n/d`. Implemented once in SQL (`macros/financial_math.sql`) and once in Python (`premiumiq.money`). |
| Coverage intervals | Half-open `[effective_date, expiration_date)`. A 2025-01-01 → 2026-01-01 term covers 365 days and includes 2025-12-31 but not 2026-01-01. |
| Term length | Six or twelve calendar months (`add_months`, clamped to month end: 2025-08-31 + 6 months = 2026-02-28). |
| Signs | Written premium is signed: increases positive, decreases and cancellations negative. Billing charges positive, credits negative. Receipts positive, payment reversals and refunds negative. Commission chargebacks negative. |
| Data as-of date | 2025-12-31 for the shipped configuration (`data_as_of_date` dbt var). Nothing processed after it is in the extract. |

## 2. Premium layers

Every trusted transaction that changes the premium for future coverage is a **premium layer**
that earns evenly per day from its own effective date to the term expiration:

| Transaction | Layer interval | Amount |
|---|---|---|
| New business | `[term effective, term expiration)` | term premium |
| Renewal | `[term effective, term expiration)` | renewal premium |
| Endorsement | `[endorsement effective, term expiration)` | premium change, either sign |
| Reversal | `[original effective, term expiration)` | negative of the reversed endorsement |

Cancellations and reinstatements are not layers. They remove or restore **portions of
existing layers** (section 4), which is what keeps every layer's schedule exact.

### Cumulative allocation

For a layer with premium `P` cents over `T` days starting at `s`, the premium allocated to
the days before date `d` is

```
cumulative(d) = round_half_away( P × clamp(d − s, 0, T) / T )
```

and the premium allocated to any interval `[a, b)` is `cumulative(b) − cumulative(a)`.

Because every monthly slice is a **difference of cumulative values**, the slices of a layer
telescope: they always sum to exactly `P`, with no rounding residue to push into a final
month. The same property makes daily, monthly or any other partition consistent with each
other.

### Monthly slicing without daily expansion

The schedule (`int_premium_recognition_schedule`) joins each allocation component to the
calendar months its interval overlaps (a month spine), then evaluates `cumulative()` at the
two ends of the overlap. A 12-month term produces 12 or 13 rows, not 365. The worked
examples below are the expected values in the dbt unit tests and the pytest suite.

## 3. Worked example: annual policy

$1,200.00 annual policy, effective 2025-01-01, expiring 2026-01-01 (365 days).

| Month | Covered days | cumulative at month end (cents) | Earned in month |
|---|---:|---:|---:|
| Jan 2025 | 31 | 10,192 | 101.92 |
| Feb 2025 | 28 | 19,397 | 92.05 |
| Mar 2025 | 31 | 29,589 | 101.92 |
| Apr 2025 | 30 | 39,452 | 98.63 |
| May 2025 | 31 | 49,644 | 101.92 |
| Jun 2025 | 30 | 59,507 | 98.63 |
| Jul 2025 | 31 | 69,699 | 101.92 |
| Aug 2025 | 31 | 79,890 | 101.91 |
| Sep 2025 | 30 | 89,753 | 98.63 |
| Oct 2025 | 31 | 99,945 | 101.92 |
| Nov 2025 | 30 | 109,808 | 98.63 |
| Dec 2025 | 31 | 120,000 | 101.92 |

At the July 1 cutoff, 181 of 365 days have elapsed:

```
earned   = round(120,000 × 181 / 365) = round(59,506.85) = 59,507 cents = $595.07
unearned = 120,000 − 59,507           = 60,493 cents             = $604.93
```

Earned is **not** $600.00 (6/12 of the premium): recognition follows days, not months.
August earns 101.91 rather than 101.92 because the cumulative value rounds down that month;
the telescoping guarantees the year still totals exactly $1,200.00.

Other cases covered by tests:

| Case | Inputs | Result |
|---|---|---|
| Leap year | $1,200, 2024-01-01 → 2025-01-01 (366 days) | Feb 2024 (29 days) earns $95.08 |
| Six-month, mid-month | $600, 2025-03-15 → 2025-09-15 (184 days) | Mar earns $55.43 (17 days), Sep $45.65 (14 days), total $600.00 |
| Mid-term endorsement | +$246.58 effective 2025-07-01 on the annual term | earns only Jul–Dec (184 days); Jan–Jun unchanged |
| Premium decrease | −$73.00 effective 2025-10-20 (73 days) | Nov earns −$30.00 (negative earned premium is legitimate) |
| Zero premium | $0 layer | allocates $0 every month |

## 4. Cancellation and reinstatement

### Pro-rata cancellation

A cancellation effective `c` stops coverage on `c`. For every layer that starts before `c`
it adds a **negative component** over `[c, layer end)` using that layer's own cumulative
allocation, so the cancellation offsets exactly what the layer would have earned after `c`.
The return premium the policy system must book is

```
return premium = −Σ over layers starting before c of ( P_layer − cumulative_layer(c) )
```

Example: the annual $1,200 policy cancelled effective 2025-04-16 (105 days elapsed).

```
cumulative(2025-04-16) = round(120,000 × 105 / 365) = 34,521 cents
return premium         = −(120,000 − 34,521)        = −85,479 cents = −$854.79
```

April nets to 9,863 − 4,931 = 4,932 cents (15 covered days); May onward nets to zero; total
earned is $345.21. A booked amount that differs from the recomputed figure by more than the
$0.01 tolerance raises DQ008 and the transaction is quarantined.

Cancellation return premium is **written premium**, not cash. Whether money is refunded
depends on what the customer paid (section 8).

### Reinstatement and the coverage gap

A reinstatement effective `r` adds a **positive component** over `[r, layer end)` for every
layer that started before the cancellation. The days `[c, r)` are covered by neither the
original layer (offset by the cancellation) nor the reinstatement, so **no premium is
earned during the gap**. The reinstatement premium is

```
reinstatement premium = Σ over layers starting before c of ( P_layer − cumulative_layer(r) )
```

For the annual policy reinstated 2025-05-01 after cancelling 2025-04-16:
`120,000 − round(120,000 × 120 / 365) = 120,000 − 39,452 = 80,548 cents = $805.48`.
A mismatch raises DQ024.

`int_policy_coverage_periods` and `dim_policy_term` expose the resulting coverage segments,
covered days and gap days.

### Reversals

A valid reversal references the transaction it offsets, has the same term and effective
date, and exactly the negative amount (DQ009 / DQ010 otherwise). It forms a layer over the
same interval with the opposite sign, so original + reversal allocate zero in every month.
A replacement endorsement that follows a reversal is an ordinary new layer.

## 5. Accounting periods

Each calendar month is an accounting period. Period *M* closes at the end of day
`period_close_day` (5) of month *M+1*; the close calendar is simulated.

```
first_open_period(processing_date) = month_start(processing_date − close_day days)
accounting_period = greatest( month_start(accounting_posting_date),
                              first_open_period(processed_date) )
```

| Posting date | Processed | Accounting period | Why |
|---|---|---|---|
| 2025-03-15 | 2025-03-20 | 2025-03 | normal |
| 2025-03-15 | 2025-04-05 | 2025-03 | processed on the close day; March still open |
| 2025-03-15 | 2025-04-06 | 2025-04 | March closed; first open period |
| 2025-01-10 | 2025-06-02 | 2025-05 | back-posted months later |
| 2025-07-01 | 2025-06-28 | 2025-07 | future-dated posting |

A transaction moved forward is **not** an error: it is flagged with DQ023 (LOW,
`LEGITIMATE_BUSINESS_EXCEPTION`), stays trusted, and its effect is recognized in the open
period. Closed periods are never restated.

## 6. Two reporting perspectives

Every premium mart is produced for both perspectives (`reporting_perspective`):

| | `ACCOUNTING_AS_OF` | `EFFECTIVE_DATE` |
|---|---|---|
| Written premium month | accounting period | effective month |
| A transaction becomes known in | its accounting period | its effective month |
| Earned premium for allocation month *a* recognized in | `greatest(known month, a)` | *a* |
| Closing unearned at month *m* | allocations known by *m* for months after *m* | same, with effective-month knowledge |
| Use | what the books showed at each close | restated "true" development by coverage month |

Example (unit test `ut_as_of_vs_effective_perspective_backdated_endorsement`): new business
written in January earns $1.00 per month; an endorsement effective in March but booked in
April earns $0.10 in March and $0.20 in April.

| Month | As-of earned | Effective-date earned |
|---|---:|---:|
| Jan | 1.00 | 1.00 |
| Feb | 1.00 | 1.00 |
| Mar | 1.00 | 1.10 |
| Apr | 0.30 (0.20 + 0.10 catch-up) | 0.20 |

Both perspectives agree on totals; they differ only in timing.

Closing unearned premium is computed **independently** from future allocations, not as
written − earned. The identity `written = earned + unearned` is then a real check (REC002)
rather than a definition, and the rollforward

```
opening UPR + net written − earned = closing UPR
```

is checked for every perspective, month, product and state (REC003, `mart_unearned_premium`).

## 7. Commission

```
expected commission = round_half_away( written premium × rate, 2 )
```

The rate is looked up in the `commission_rate_schedule` seed by product, business type
(term 1 = `NEW_BUSINESS`, otherwise `RENEWAL`) and the **term effective date**, with
`[effective_from, effective_to)` ranges. Endorsements and cancellations on a term use the
rate in force when the term began. A cancellation produces a negative expected commission
(chargeback). The synthetic schedule changes homeowners and auto renewal rates on
2025-01-01, so terms straddling that date exercise the history lookup. The rates are
modelling assumptions.

Recorded commissions are aggregated per policy transaction before comparison, so duplicate
commission rows cannot multiply the expected side.

## 8. Billing, cash and receivables

* **Billed premium** is the sum of trusted billing transactions: invoices, installment
  invoices, endorsement and cancellation adjustments, reinstatement invoices.
* **Cash** is recognized only for `SETTLED` payments with a valid status, on the posting
  (settlement) date. Pending and failed payments are not cash. Payment reversals (returned
  items) and refunds are negative cash.
* **Unallocated cash**: settled cash for an unknown billing account. It is counted in cash
  received but not applied to any receivable (DQ013).
* **Account balance** = billed − allocated net cash. Positive balances are receivables;
  negative balances are customer credit balances.
* **Aging** applies net cash to billings first-in first-out by due date. The oldest unpaid
  due date sets `days_past_due` and the bucket (`CURRENT`, `1-30`, `31-60`, `61-90`, `90+`).
  Write-offs and collections are not modelled, so balances on policies cancelled for
  nonpayment remain in the `90+` bucket.
* For a term whose billing is complete (expired by the as-of date, or cancelled without
  reinstatement), billed premium must equal written premium (REC004).

## 9. What is not modelled

Losses and loss adjustment expense, reinsurance, premium taxes and fees, installment fees,
write-offs and premium deficiency reserves are out of scope. "Net written premium" in this
project means net of cancellations and negative endorsements, **not** net of reinsurance.
`mart_policy_profitability_inputs` provides premium and commission inputs only; it is not a
profitability measure.
