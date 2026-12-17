-- Grain: one row per policy transaction referenced by either side
-- (trusted policy transactions with an expected commission, and every policy
-- transaction id that has a recorded commission).
-- Recorded commissions are pre-aggregated to the transaction before joining so a
-- transaction with several commission rows cannot multiply expected amounts.

with expected as (
    select
        transaction_id,
        policy_term_id,
        policy_id,
        agency_id,
        product_code,
        state_code,
        transaction_type,
        accounting_period,
        expected_posting_month,
        expected_basis_amount,
        expected_commission_rate,
        expected_commission_amount
    from {{ ref('int_commission_expected') }}
),

recorded as (
    select
        policy_transaction_id,
        min(commission_transaction_id) as commission_transaction_id,
        min(source_record_id) as commission_source_record_id,
        min(agency_id) as agency_id,
        min(policy_term_id) as policy_term_id,
        min(product_code) as product_code,
        min(posting_month) as posting_month,
        count(*) as recorded_record_count,
        min(commission_rate) as min_recorded_rate,
        max(commission_rate) as max_recorded_rate,
        sum(commission_basis_amount) as recorded_basis_amount,
        sum(commission_amount) as recorded_commission_amount,
        sum(case when commission_amount <> recalculated_commission_amount then 1 else 0 end)
            as internally_inconsistent_records,
        max(case when is_orphaned then 1 else 0 end) as is_orphaned,
        max(case when is_related_transaction_trusted then 1 else 0 end) as is_related_transaction_trusted
    from {{ ref('fct_commissions') }}
    group by policy_transaction_id
),

joined as (
    select
        coalesce(expected.transaction_id, recorded.policy_transaction_id) as policy_transaction_id,
        coalesce(expected.policy_term_id, recorded.policy_term_id) as policy_term_id,
        expected.policy_id,
        coalesce(expected.agency_id, recorded.agency_id) as agency_id,
        coalesce(expected.product_code, recorded.product_code) as product_code,
        expected.state_code,
        expected.transaction_type,
        coalesce(expected.accounting_period, recorded.posting_month) as accounting_period,
        recorded.posting_month as commission_posting_month,
        expected.expected_posting_month,
        recorded.commission_transaction_id,
        recorded.commission_source_record_id,
        coalesce(recorded.recorded_record_count, 0) as recorded_record_count,
        expected.expected_commission_rate,
        recorded.min_recorded_rate,
        recorded.max_recorded_rate,
        expected.expected_basis_amount,
        recorded.recorded_basis_amount,
        coalesce(expected.expected_commission_amount, 0) as expected_commission_amount,
        coalesce(recorded.recorded_commission_amount, 0) as recorded_commission_amount,
        coalesce(recorded.internally_inconsistent_records, 0) as internally_inconsistent_records,
        expected.transaction_id is not null as has_expected,
        recorded.policy_transaction_id is not null as has_recorded,
        coalesce(recorded.is_orphaned, 0) = 1 as is_orphaned,
        coalesce(recorded.is_related_transaction_trusted, 0) = 1 as is_related_transaction_trusted
    from expected
    full outer join recorded
        on expected.transaction_id = recorded.policy_transaction_id
)

select
    joined.*,
    recorded_commission_amount - expected_commission_amount as commission_variance_amount,
    case
        when has_recorded and is_orphaned then 'ORPHANED_COMMISSION'
        when has_recorded and not has_expected then 'RELATED_TRANSACTION_QUARANTINED'
        when has_expected and not has_recorded then 'MISSING_COMMISSION'
        when min_recorded_rate <> expected_commission_rate or max_recorded_rate <> expected_commission_rate
            then 'RATE_MISMATCH'
        when internally_inconsistent_records > 0 then 'AMOUNT_MISMATCH'
        when recorded_basis_amount <> expected_basis_amount then 'BASIS_MISMATCH'
        when abs(recorded_commission_amount - expected_commission_amount) > {{ var('reconciliation_tolerance') }}
            then 'AMOUNT_MISMATCH'
        else 'MATCHED'
    end as reconciliation_status,
    (transaction_type = 'CANCELLATION') as is_chargeback
from joined
