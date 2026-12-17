-- Grain: one row per billing account per month with billing or cash activity.
-- Sparse: months without activity have no row. Running balances are cumulative
-- through the row's month (balance = billed - allocated net cash; positive is
-- owed by the customer, negative is a credit balance).

with billed as (
    select
        billing_account_id,
        billing_month as activity_month,
        sum(billing_amount) as billed_amount,
        sum(case when billing_amount > 0 then billing_amount else 0 end) as charges_amount,
        sum(case when billing_amount < 0 then billing_amount else 0 end) as credits_amount
    from {{ ref('fct_billing_transactions') }}
    where is_trusted
    group by billing_account_id, billing_month
),

cash as (
    select
        billing_account_id,
        posting_month as activity_month,
        sum(case when cash_category = 'RECEIPT' then allocated_cash_amount else 0 end) as receipts_amount,
        sum(case when cash_category = 'PAYMENT_REVERSAL' then allocated_cash_amount else 0 end)
            as payment_reversals_amount,
        sum(case when cash_category = 'REFUND' then allocated_cash_amount else 0 end) as refunds_amount,
        sum(allocated_cash_amount) as net_cash_amount
    from {{ ref('fct_payments') }}
    where reconciliation_status = 'MATCHED'
    group by billing_account_id, posting_month
),

activity as (
    select
        coalesce(billed.billing_account_id, cash.billing_account_id) as billing_account_id,
        coalesce(billed.activity_month, cash.activity_month) as activity_month,
        coalesce(billed.billed_amount, 0) as billed_amount,
        coalesce(billed.charges_amount, 0) as charges_amount,
        coalesce(billed.credits_amount, 0) as credits_amount,
        coalesce(cash.receipts_amount, 0) as receipts_amount,
        coalesce(cash.payment_reversals_amount, 0) as payment_reversals_amount,
        coalesce(cash.refunds_amount, 0) as refunds_amount,
        coalesce(cash.net_cash_amount, 0) as net_cash_amount
    from billed
    full outer join cash
        on billed.billing_account_id = cash.billing_account_id
            and billed.activity_month = cash.activity_month
)

select
    activity.*,
    billed_amount - net_cash_amount as balance_change_amount,
    sum(billed_amount) over (
        partition by billing_account_id order by activity_month rows between unbounded preceding and current row
    ) as cumulative_billed_amount,
    sum(net_cash_amount) over (
        partition by billing_account_id order by activity_month rows between unbounded preceding and current row
    ) as cumulative_net_cash_amount,
    sum(billed_amount - net_cash_amount) over (
        partition by billing_account_id order by activity_month rows between unbounded preceding and current row
    ) as closing_balance_amount
from activity
