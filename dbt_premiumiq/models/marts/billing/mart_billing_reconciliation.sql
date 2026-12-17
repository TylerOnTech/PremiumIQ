-- Grain: one row per policy term.
-- Compares trusted net written premium with trusted billed premium for the term
-- and reports term-level cash. Billing is only expected to equal written premium
-- once billing is complete: the term expired on or before the as-of date or was
-- cancelled without reinstatement. Terms with quarantined activity are reported
-- as NOT_EVALUATED (their exceptions are reported by the record-level rules).

with written as (
    select
        policy_term_id,
        sum(trusted_written_premium_amount) as net_written_premium,
        sum(case when is_trusted then 0 else 1 end) as quarantined_transactions
    from {{ ref('fct_policy_transactions') }}
    group by policy_term_id
),

billed as (
    -- Billing that relates to a policy transaction which is quarantined (or no
    -- longer on this term) cannot be reconciled until that transaction is fixed.
    select
        billing.policy_term_id,
        sum(case when billing.is_trusted then billing.billing_amount else 0 end) as billed_amount,
        sum(
            case
                when not billing.is_trusted then 1
                when related.transaction_id is null then 1
                when not related.is_trusted or related.policy_term_id <> billing.policy_term_id then 1
                else 0
            end
        ) as quarantined_billing_records
    from {{ ref('fct_billing_transactions') }} as billing
    left join {{ ref('fct_policy_transactions') }} as related
        on billing.related_policy_transaction_id = related.transaction_id
    group by billing.policy_term_id
),

cash as (
    select
        policy_term_id,
        sum(case when cash_category = 'RECEIPT' then allocated_cash_amount else 0 end) as receipts_amount,
        sum(case when cash_category = 'PAYMENT_REVERSAL' then allocated_cash_amount else 0 end)
            as payment_reversals_amount,
        sum(case when cash_category = 'REFUND' then allocated_cash_amount else 0 end) as refunds_amount,
        sum(allocated_cash_amount) as net_cash_amount
    from {{ ref('fct_payments') }}
    where reconciliation_status = 'MATCHED'
    group by policy_term_id
),

terms as (
    select
        policy_term_id,
        policy_id,
        billing_account_id,
        agency_id,
        product_code,
        state_code,
        effective_date,
        expiration_date,
        billing_plan,
        term_status,
        cancellation_date,
        reinstatement_date,
        is_valid_term
    from {{ ref('dim_policy_term') }}
),

joined as (
    select
        terms.*,
        coalesce(written.net_written_premium, 0) as net_written_premium,
        coalesce(billed.billed_amount, 0) as billed_amount,
        coalesce(cash.receipts_amount, 0) as receipts_amount,
        coalesce(cash.payment_reversals_amount, 0) as payment_reversals_amount,
        coalesce(cash.refunds_amount, 0) as refunds_amount,
        coalesce(cash.net_cash_amount, 0) as net_cash_amount,
        coalesce(written.quarantined_transactions, 0) + coalesce(billed.quarantined_billing_records, 0)
            as quarantined_records,
        (
            terms.expiration_date <= {{ as_of_date() }}
            or (terms.cancellation_date is not null and terms.reinstatement_date is null)
        ) as is_billing_complete
    from terms
    left join written
        on terms.policy_term_id = written.policy_term_id
    left join billed
        on terms.policy_term_id = billed.policy_term_id
    left join cash
        on terms.policy_term_id = cash.policy_term_id
)

select
    joined.*,
    billed_amount - net_written_premium as billing_variance_amount,
    billed_amount - net_cash_amount as term_balance_amount,
    {{ var('reconciliation_tolerance') }} as tolerance_amount,
    case
        when not is_valid_term or quarantined_records > 0 then 'NOT_EVALUATED'
        when is_billing_complete
            and abs(billed_amount - net_written_premium) <= {{ var('reconciliation_tolerance') }} then 'RECONCILED'
        when is_billing_complete then 'VARIANCE'
        when billed_amount - net_written_premium > {{ var('reconciliation_tolerance') }} then 'OVER_BILLED'
        else 'BILLING_IN_PROGRESS'
    end as reconciliation_status
from joined
