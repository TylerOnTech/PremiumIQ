-- Grain: one row per billing account, as of the data as-of date.
-- balance = trusted billed - allocated net cash (receipts - payment reversals - refunds).
--   outstanding_receivable = balance when positive; credit_balance = balance when negative.
-- Past-due aging uses a documented FIFO convention: net cash is applied to the
-- account's net billings in due-date order, so the oldest due date whose
-- cumulative net billings exceed net cash is the oldest unpaid due date. Only
-- amounts due on or before the as-of date can be past due. Unallocated cash
-- (unknown billing account) is reported separately, never applied here.

with billing as (
    select
        billing_account_id,
        due_date,
        billing_amount
    from {{ ref('fct_billing_transactions') }}
    where is_trusted
),

account_totals as (
    select
        billing_account_id,
        sum(billed_amount) as total_billed_amount,
        sum(charges_amount) as total_charges_amount,
        sum(credits_amount) as total_credits_amount,
        sum(receipts_amount) as total_receipts_amount,
        sum(payment_reversals_amount) as total_payment_reversals_amount,
        sum(refunds_amount) as total_refunds_amount,
        sum(net_cash_amount) as net_cash_amount
    from {{ ref('int_billing_account_activity') }}
    group by billing_account_id
),

due_by_date as (
    select
        billing_account_id,
        due_date,
        sum(billing_amount) as net_billed_amount
    from billing
    group by billing_account_id, due_date
),

cumulative_due as (
    select
        due_by_date.*,
        sum(net_billed_amount) over (
            partition by billing_account_id order by due_date rows between unbounded preceding and current row
        ) as cumulative_net_billed_amount
    from due_by_date
),

oldest_unpaid as (
    select
        cumulative_due.billing_account_id,
        min(cumulative_due.due_date) as oldest_unpaid_due_date
    from cumulative_due
    inner join account_totals
        on cumulative_due.billing_account_id = account_totals.billing_account_id
    where cumulative_due.cumulative_net_billed_amount > account_totals.net_cash_amount
    group by cumulative_due.billing_account_id
),

due_to_date as (
    select
        billing_account_id,
        sum(billing_amount) as billed_due_to_date_amount
    from billing
    where due_date <= {{ as_of_date() }}
    group by billing_account_id
),

accounts as (
    select
        policies.billing_account_id,
        policies.policy_id,
        policies.customer_id,
        policies.agency_id,
        policies.product_code,
        policies.state_code,
        policies.policy_status
    from {{ ref('dim_policy') }} as policies
    where policies.billing_account_id is not null
),

combined as (
    select
        accounts.*,
        coalesce(account_totals.total_billed_amount, 0) as total_billed_amount,
        coalesce(account_totals.total_charges_amount, 0) as total_charges_amount,
        coalesce(account_totals.total_credits_amount, 0) as total_credits_amount,
        coalesce(account_totals.total_receipts_amount, 0) as total_receipts_amount,
        coalesce(account_totals.total_payment_reversals_amount, 0) as total_payment_reversals_amount,
        coalesce(account_totals.total_refunds_amount, 0) as total_refunds_amount,
        coalesce(account_totals.net_cash_amount, 0) as net_cash_amount,
        coalesce(due_to_date.billed_due_to_date_amount, 0) as billed_due_to_date_amount,
        oldest_unpaid.oldest_unpaid_due_date
    from accounts
    left join account_totals
        on accounts.billing_account_id = account_totals.billing_account_id
    left join due_to_date
        on accounts.billing_account_id = due_to_date.billing_account_id
    left join oldest_unpaid
        on accounts.billing_account_id = oldest_unpaid.billing_account_id
),

measured as (
    select
        combined.*,
        total_billed_amount - net_cash_amount as account_balance_amount,
        case when total_billed_amount - net_cash_amount > 0 then total_billed_amount - net_cash_amount else 0 end
            as outstanding_receivable_amount,
        case when total_billed_amount - net_cash_amount < 0 then total_billed_amount - net_cash_amount else 0 end
            as credit_balance_amount,
        case
            when billed_due_to_date_amount - net_cash_amount <= 0 then 0
            when billed_due_to_date_amount - net_cash_amount > total_billed_amount - net_cash_amount
                then greatest(total_billed_amount - net_cash_amount, 0)
            else billed_due_to_date_amount - net_cash_amount
        end as past_due_amount
    from combined
)

select
    measured.*,
    case
        when past_due_amount > 0 and oldest_unpaid_due_date <= {{ as_of_date() }}
            then {{ date_diff_days('oldest_unpaid_due_date', as_of_date()) }}
    end as days_past_due,
    case
        when past_due_amount <= 0 then 'CURRENT'
        when {{ date_diff_days('oldest_unpaid_due_date', as_of_date()) }} <= 30 then '1-30'
        when {{ date_diff_days('oldest_unpaid_due_date', as_of_date()) }} <= 60 then '31-60'
        when {{ date_diff_days('oldest_unpaid_due_date', as_of_date()) }} <= 90 then '61-90'
        else '90+'
    end as aging_bucket,
    case
        when account_balance_amount > 0 then 'RECEIVABLE'
        when account_balance_amount < 0 then 'CREDIT_BALANCE'
        else 'SETTLED'
    end as balance_status
from measured
