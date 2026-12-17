# Code review demonstration

A **simulated** review of a pull request that adds earned premium to an agency commission
report. The submitted SQL is kept outside the dbt project in
[`code_review/defective_agency_earned_premium.sql`](code_review/defective_agency_earned_premium.sql);
the proposed fix is
[`code_review/corrected_agency_earned_premium.sql`](code_review/corrected_agency_earned_premium.sql).
`tests/test_code_review_regression.py` runs both against the same fixture: one $1,200
annual policy effective 2025-01-01 with two commission rows (a $150.00 commission and a
−$6.00 adjustment).

## Submitted query

```sql
select
    t.agency_id,
    m.month_start as report_month,
    sum(t.written_premium_amount / 12) as earned_premium,
    sum(c.commission_amount) as commission
from policy_transactions as t
inner join commissions as c
    on t.transaction_id = c.policy_transaction_id
inner join months as m
    on m.month_start between t.effective_date and t.expiration_date
group by t.agency_id, m.month_start
```

The query runs and returns plausible-looking numbers. The review found five problems.

## Findings

### 1. Coverage end is inclusive (blocking)

`between t.effective_date and t.expiration_date` includes the expiration date, so a term
expiring 2026-01-01 contributes to January 2026. Coverage is `[effective, expiration)`.
**Effect in the fixture:** 13 months of premium instead of 12.

### 2. Join fan-out multiplies premium (blocking)

Joining `commissions` at the transaction grain repeats each transaction once per commission
row. Any transaction with an adjustment, a chargeback or a duplicate delivery inflates
earned premium. **Effect in the fixture:** two commission rows double the premium. Together
with finding 1, the report shows $2,600.00 earned on a $1,200.00 policy.
**Fix:** aggregate commissions to one row per transaction before joining (the pattern used
by `int_commission_reconciliation`).

### 3. Commission repeated in every month (blocking)

Commission is a one-time amount per transaction, but the month join repeats it in every
covered month. **Effect in the fixture:** $144.00 of net commission reported as $1,872.00.

### 4. Earned premium by month count, not days (blocking)

`/ 12` gives a 31-day January the same premium as a 28-day February, and ignores mid-month
effective dates, endorsements and cancellations entirely. The methodology recognizes
premium daily: January 2025 earns $101.92, and the first half-year earns $595.07, not
$600.00. **Fix:** use the recognition schedule (`fct_monthly_earned_premium`) instead of
recomputing earned premium in a report.

### 5. Decimal arithmetic

`written_premium_amount / 12` returns `DOUBLE` on DuckDB and a non-terminating decimal on
BigQuery; summing it accumulates binary rounding error. Amounts should be computed in
integer cents with explicit rounding (`macros/financial_math.sql`).

## Outcome

The corrected query uses a half-open interval, integer-cent cumulative allocation,
commission aggregated before the join and booked once. On the fixture it returns 12
months totalling exactly $1,200.00, $101.92 for January, $595.07 for January–June, and
$144.00 of commission. The regression test asserts every defect above on the submitted
query and every corrected value on the fix, so a reintroduction fails CI.

In the dbt project the report would not need its own logic. It would join
`fct_monthly_earned_premium` and `mart_commission_reconciliation` on `agency_id` at the
month grain, each already aggregated.

## Review checklist used

* Grain stated and preserved through every join (no fan-out).
* Interval boundaries match the documented convention.
* Money in integer cents or `NUMERIC`, explicit rounding rule, no `FLOAT`/`DOUBLE`.
* Reuses certified models instead of recomputing financial logic.
* Tests: a unit test with hand-computed expected values for any new financial logic.
