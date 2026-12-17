-- Receivable = billed - net cash; receivable and credit balance partition it;
-- past due never exceeds the receivable.
select billing_account_id
from {{ ref('mart_premium_receivables') }}
where account_balance_amount <> total_billed_amount - net_cash_amount
    or outstanding_receivable_amount + credit_balance_amount <> account_balance_amount
    or past_due_amount > outstanding_receivable_amount
    or past_due_amount < 0
