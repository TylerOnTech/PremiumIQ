-- Grain: one row per independent accounting control total.
-- Compares each control with the warehouse total for the same cell and explains
-- the variance with amounts the warehouse has already flagged:
--   WRITTEN_PREMIUM     explained = -(quarantined policy transaction amounts), using the
--                       commission system's basis for the transaction when available
--                       (the booked amount itself may be the corrupted value).
--   BILLED_PREMIUM      explained = -(quarantined billing amounts)
--   NET_CASH_RECEIPTS   explained = -(settled payments with an invalid status)
--   COMMISSION_EXPENSE  explained = sum of commission reconciliation variances
--   EARNED_PREMIUM and UNEARNED_PREMIUM_RESERVE: a quarantined transaction cannot be
--                       scheduled (its dates or amounts are the defect), so its
--                       earned/unearned effect cannot be quantified. A variance in a
--                       product x state cell that has quarantined premium in or
--                       before the period is ATTRIBUTED to the quarantine (the whole
--                       variance is treated as explained); otherwise it fails.
-- explanation_basis: QUANTIFIED (explained amount computed from flagged records) or
--         ATTRIBUTED_TO_QUARANTINE (not quantified; review before relying on it).
-- status: PASS (|variance| <= tolerance), EXPLAINED (|unexplained| <= tolerance),
--         FAIL (unexplained variance -> rule DQ020).

with controls as (
    select
        control_id,
        accounting_period,
        product_code,
        reporting_entity,
        control_category,
        control_amount,
        control_source,
        posting_status,
        source_system,
        source_record_id,
        batch_id
    from {{ ref('stg_accounting_control_totals') }}
    where delivery_sequence = 1
),

commission_basis as (
    select
        policy_transaction_id,
        sum(commission_basis_amount) as basis_amount
    from {{ ref('fct_commissions') }}
    group by policy_transaction_id
),

premium_totals as (
    select
        accounting_period,
        product_code,
        state_code,
        sum(trusted_written_premium_amount) as warehouse_amount,
        -sum(
            case
                when is_trusted then 0
                else coalesce(commission_basis.basis_amount, written_premium_amount, 0)
            end
        ) as explained_amount,
        sum(case when is_trusted then 0 else 1 end) as quarantined_records
    from {{ ref('fct_policy_transactions') }} as transactions
    left join commission_basis
        on transactions.transaction_id = commission_basis.policy_transaction_id
    group by accounting_period, product_code, state_code
),

quarantined_premium_cells as (
    select
        product_code,
        state_code,
        min(accounting_period) as first_quarantine_period
    from {{ ref('fct_policy_transactions') }}
    where not is_trusted
    group by product_code, state_code
),

earned_totals as (
    select
        monthly.reporting_month as accounting_period,
        terms.product_code,
        terms.state_code,
        {{ cents_to_amount('sum(monthly.earned_as_of_cents)') }} as earned_amount,
        {{ cents_to_amount('sum(monthly.unearned_as_of_cents)') }} as unearned_amount
    from {{ ref('int_policy_term_monthly_premium') }} as monthly
    inner join {{ ref('int_policy_terms_validated') }} as terms
        on monthly.policy_term_id = terms.policy_term_id
    group by monthly.reporting_month, terms.product_code, terms.state_code
),

billing_totals as (
    select
        billing_month as accounting_period,
        product_code,
        state_code,
        sum(case when is_trusted then billing_amount else 0 end) as warehouse_amount,
        -sum(case when is_trusted then 0 else coalesce(billing_amount, 0) end) as explained_amount
    from {{ ref('fct_billing_transactions') }}
    group by billing_month, product_code, state_code
),

cash_totals as (
    select
        posting_month as accounting_period,
        sum(recognized_cash_amount) as warehouse_amount,
        -sum(case when is_invalid_status and payment_status is not null then payment_amount else 0 end)
            as explained_amount
    from {{ ref('fct_payments') }}
    group by posting_month
),

commission_totals as (
    select
        posting_month as accounting_period,
        product_code,
        sum(commission_amount) as warehouse_amount
    from {{ ref('fct_commissions') }}
    group by posting_month, product_code
),

commission_explained as (
    select
        coalesce(commission_posting_month, expected_posting_month) as accounting_period,
        product_code,
        sum(commission_variance_amount) as explained_amount
    from {{ ref('int_commission_reconciliation') }}
    where reconciliation_status not in ('MATCHED', 'RELATED_TRANSACTION_QUARANTINED')
    group by coalesce(commission_posting_month, expected_posting_month), product_code
),

compared as (
    select
        controls.*,
        case controls.control_category
            when 'WRITTEN_PREMIUM' then coalesce(premium_totals.warehouse_amount, 0)
            when 'EARNED_PREMIUM' then coalesce(earned_totals.earned_amount, 0)
            when 'UNEARNED_PREMIUM_RESERVE' then coalesce(earned_totals.unearned_amount, 0)
            when 'BILLED_PREMIUM' then coalesce(billing_totals.warehouse_amount, 0)
            when 'NET_CASH_RECEIPTS' then coalesce(cash_totals.warehouse_amount, 0)
            when 'COMMISSION_EXPENSE' then coalesce(commission_totals.warehouse_amount, 0)
        end as warehouse_amount,
        case controls.control_category
            when 'WRITTEN_PREMIUM' then coalesce(premium_totals.explained_amount, 0)
            when 'BILLED_PREMIUM' then coalesce(billing_totals.explained_amount, 0)
            when 'NET_CASH_RECEIPTS' then coalesce(cash_totals.explained_amount, 0)
            when 'COMMISSION_EXPENSE' then coalesce(commission_explained.explained_amount, 0)
            else 0
        end as explained_variance_amount,
        (
            controls.control_category in ('EARNED_PREMIUM', 'UNEARNED_PREMIUM_RESERVE')
            and quarantined_premium_cells.first_quarantine_period <= controls.accounting_period
        ) as has_unquantified_explanation
    from controls
    left join premium_totals
        on controls.control_category = 'WRITTEN_PREMIUM'
            and controls.accounting_period = premium_totals.accounting_period
            and controls.product_code = premium_totals.product_code
            and controls.reporting_entity = premium_totals.state_code
    left join earned_totals
        on controls.control_category in ('EARNED_PREMIUM', 'UNEARNED_PREMIUM_RESERVE')
            and controls.accounting_period = earned_totals.accounting_period
            and controls.product_code = earned_totals.product_code
            and controls.reporting_entity = earned_totals.state_code
    left join quarantined_premium_cells
        on controls.product_code = quarantined_premium_cells.product_code
            and controls.reporting_entity = quarantined_premium_cells.state_code
    left join billing_totals
        on controls.control_category = 'BILLED_PREMIUM'
            and controls.accounting_period = billing_totals.accounting_period
            and controls.product_code = billing_totals.product_code
            and controls.reporting_entity = billing_totals.state_code
    left join cash_totals
        on controls.control_category = 'NET_CASH_RECEIPTS'
            and controls.accounting_period = cash_totals.accounting_period
    left join commission_totals
        on controls.control_category = 'COMMISSION_EXPENSE'
            and controls.accounting_period = commission_totals.accounting_period
            and controls.product_code = commission_totals.product_code
    left join commission_explained
        on controls.control_category = 'COMMISSION_EXPENSE'
            and controls.accounting_period = commission_explained.accounting_period
            and controls.product_code = commission_explained.product_code
),

resolved as (
    select
        compared.*,
        warehouse_amount - control_amount as variance_amount,
        case
            when abs(warehouse_amount - control_amount) <= {{ var('reconciliation_tolerance') }} then null
            when abs(warehouse_amount - control_amount - explained_variance_amount)
                <= {{ var('reconciliation_tolerance') }} then 'QUANTIFIED'
            when has_unquantified_explanation then 'ATTRIBUTED_TO_QUARANTINE'
        end as explanation_basis
    from compared
)

select
    control_id,
    accounting_period,
    product_code,
    reporting_entity,
    control_category,
    control_amount,
    control_source,
    posting_status,
    source_system,
    source_record_id,
    batch_id,
    warehouse_amount,
    case
        when explanation_basis = 'ATTRIBUTED_TO_QUARANTINE' then variance_amount
        else explained_variance_amount
    end as explained_variance_amount,
    has_unquantified_explanation,
    variance_amount,
    case
        when explanation_basis = 'ATTRIBUTED_TO_QUARANTINE' then cast(0 as decimal(18, 2))
        else variance_amount - explained_variance_amount
    end as unexplained_variance_amount,
    explanation_basis,
    {{ var('reconciliation_tolerance') }} as tolerance_amount,
    case
        when abs(variance_amount) <= {{ var('reconciliation_tolerance') }} then 'PASS'
        when explanation_basis is not null then 'EXPLAINED'
        else 'FAIL'
    end as control_status
from resolved
