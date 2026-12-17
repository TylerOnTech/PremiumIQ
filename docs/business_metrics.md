# Business metrics

Definitions used by the marts and the dashboard. All amounts are in dollars (two decimals);
the engine computes in integer cents. "Period" means accounting period unless stated.

| Metric | Definition | Model / column |
|---|---|---|
| Gross positive written premium | Σ positive trusted written premium | `mart_premium_monthly.gross_positive_written_premium` |
| Negative written adjustments | Σ negative trusted written premium (decreases, cancellations, reversals) | `negative_written_adjustments` |
| Net written premium | gross positive + negative adjustments. Not net of reinsurance. | `net_written_premium` |
| New business / renewal written | written premium of `NEW_BUSINESS` / `RENEWAL` | `new_business_written_premium`, `renewal_written_premium` |
| Endorsement adjustments | written premium of endorsements and their reversals | `endorsement_premium_adjustments` |
| Cancellation return premium | written premium of cancellations (≤ 0); not a cash refund | `cancellation_return_premium` |
| Earned premium | premium allocated to covered days, recognized per perspective | `earned_premium` |
| Unearned premium reserve (UPR) | premium allocated to future covered days, known by month end | `unearned_premium_reserve`, `closing_unearned_premium` |
| UPR rollforward variance | opening + written − earned − closing; expected 0 | `mart_unearned_premium.rollforward_variance` |
| Covered days / coverage gap days | days in coverage segments; days between cancellation and reinstatement | `dim_policy_term` |
| Billed premium | Σ trusted billing amounts | `mart_billing_reconciliation.billed_amount`, `mart_month_end_close.billed_premium` |
| Gross cash receipts | settled receipts | `fct_payments`, `cash_category = 'RECEIPT'` |
| Payment reversals | settled returned items (negative) | `cash_category = 'PAYMENT_REVERSAL'` |
| Refunds paid | settled refunds (negative) | `cash_category = 'REFUND'` |
| Net cash received | receipts + payment reversals + refunds | `net_cash_received` |
| Unallocated cash | settled cash for an unknown billing account | `unallocated_cash_amount` |
| Outstanding receivable | positive account balance (billed − allocated net cash) | `mart_premium_receivables.outstanding_receivable_amount` |
| Customer credit balance | negative account balance | `credit_balance_amount` |
| Past due | billings due on or before the as-of date not covered by cash (FIFO), capped at the receivable | `past_due_amount` |
| Days past due / aging bucket | days since the oldest unpaid due date; `CURRENT`, `1-30`, `31-60`, `61-90`, `90+` | `days_past_due`, `aging_bucket` |
| Expected commission | round(written premium × scheduled rate, 2) | `int_commission_expected.expected_commission_amount` |
| Commission chargeback | negative expected commission on a cancellation | `mart_commission_reconciliation.is_chargeback` |
| Commission payable | recorded commission not yet paid | `fct_commissions.commission_payable_amount` |
| Commission variance | recorded − expected per policy transaction | `commission_variance_amount` |
| Commission-to-earned ratio | expected commission ÷ earned premium to date, per term; null when earned is 0 | `mart_policy_profitability_inputs` |
| Check pass rate | passed ÷ executed checks in the cell | `mart_financial_quality_summary.pass_rate` |
| Financial impact | signed amount affected by an exception, when calculable | `mart_financial_quality_exceptions.financial_impact` |

## Grain reminders

* `mart_premium_monthly` and `mart_unearned_premium`: perspective × month × product × state.
  Sum across states and products freely; never sum across perspectives.
* UPR is a balance: take the closing value at a month, never sum it across months.
* `mart_premium_receivables` is a point-in-time view at the data as-of date.
* `mart_month_end_close` is all products and states, as-of perspective only.
