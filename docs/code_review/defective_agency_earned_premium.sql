-- Simulated pull request under review: "Add earned premium to the agency commission report".
-- This file is intentionally defective and is NOT part of the dbt project. It is executed
-- only by tests/test_code_review_regression.py, which demonstrates each defect.
--
-- Inputs (fixture tables): policy_transactions, commissions, months(month_start date)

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
order by report_month
