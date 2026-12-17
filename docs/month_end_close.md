# Month-end close (simulated)

`mart_month_end_close` gives one row per accounting month with the figures a close review
would sign off and a close status. The close calendar, review and sign-off are
**simulated**: nothing here is audited or approved, and no data belongs to a real company.

## Calendar

| Item | Rule (shipped configuration) |
|---|---|
| Period | calendar month |
| Close date | day `period_close_day` (5) of the following month |
| Reporting cutoff | start of the day after the close date (`reporting_cutoff_timestamp`) |
| Late transactions | processed after the close date are recognized in the first open period (DQ023) |
| Restatement | closed periods are never restated; corrections flow through the open period |

## Close status

```mermaid
flowchart TD
    A{Month ended by<br/>data as-of date?} -- no --> OPEN
    A -- yes --> B{Critical exceptions, failed<br/>checks or missing controls?}
    B -- yes --> EXC[EXCEPTIONS_OUTSTANDING]
    B -- no --> C{Close date passed?}
    C -- no --> RFR[READY_FOR_REVIEW]
    C -- yes --> CLOSED
```

A singular test (`assert_closed_periods_have_no_blocking_exceptions`) fails the build if a
period is `READY_FOR_REVIEW` or `CLOSED` while critical exceptions or failed checks remain.

| Status | Meaning |
|---|---|
| `OPEN` | the month has not ended at the data as-of date |
| `EXCEPTIONS_OUTSTANDING` | critical exceptions are assigned to the period, a reconciliation check failed, or not all six control categories were received |
| `READY_FOR_REVIEW` | everything reconciles, but the close date is after the as-of date |
| `CLOSED` | everything reconciles and the close date has passed |

With the shipped data (as-of 2025-12-31), the clean baseline closes 36 periods
(2022-12 to 2025-11) and leaves December 2025 `READY_FOR_REVIEW`, because its close date is
2026-01-05. The defects dataset leaves all 37 periods `EXCEPTIONS_OUTSTANDING`.
The 2022-12 period exists because new business processed in December 2022 for January 2023
coverage is booked in December.

## Close figures

| Figure | Source |
|---|---|
| Opening / closing unearned premium, net written, earned, rollforward variance | `mart_unearned_premium`, as-of perspective |
| Quarantined written premium and count | `fct_policy_transactions` where not trusted (excluded from the figures above) |
| Billed premium | trusted `fct_billing_transactions` by billing month |
| Gross receipts, refunds, net cash, unallocated cash | `fct_payments` by posting month |
| Outstanding receivables, customer credit balances | `int_billing_account_activity`, balances at month end |
| Expected / recorded commission | `int_commission_expected` by transaction period; `fct_commissions` by posting month |
| Checks, failed checks, unexplained variance | `int_reconciliation_checks` |
| Critical / all unresolved exceptions | `mart_financial_quality_exceptions` |
| Data completeness | six control categories received for the period |

## Review checklist

The dashboard's *Month-end close* page lays out the same checklist per period:

1. Data completeness is `COMPLETE`.
2. Unearned premium rollforward variance is 0.00.
3. Source → fact → mart written premium checks (REC005, REC001) pass.
4. Control totals pass or are explained, with the explanation basis recorded.
5. Commission reconciliation has no failures, or each is assigned for correction.
6. Quarantined premium is understood and its correction is scheduled.
7. Late postings (DQ023) are reviewed for reasonableness; they need no correction.

## Close history

`snap_month_end_close` (dbt snapshot, check strategy) records the close figures and status
each time `make snapshot` runs. If a captured period's figures later change, the previous
version is end-dated and a new one inserted, so any restatement is visible. Running the
snapshot twice on unchanged data was verified to create no new versions.
