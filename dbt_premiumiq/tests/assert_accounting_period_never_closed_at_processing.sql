-- A transaction is never assigned to a period that was already closed when it
-- was processed, and never to a period before its posting month.
select
    transaction_id,
    accounting_period,
    posting_month,
    processed_date
from {{ ref('fct_policy_transactions') }}
where accounting_period < posting_month
    or accounting_period < {{ first_open_period('processed_date') }}
