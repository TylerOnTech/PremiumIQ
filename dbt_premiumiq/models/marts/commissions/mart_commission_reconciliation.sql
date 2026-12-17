-- Grain: one row per policy transaction referenced by expected or recorded
-- commissions (see int_commission_reconciliation), enriched for reporting.
-- commission_expense_ratio denominator: |expected basis| (signed written premium
-- of the transaction); null when the basis is zero.

select
    reconciliation.policy_transaction_id,
    reconciliation.commission_transaction_id,
    reconciliation.policy_term_id,
    reconciliation.policy_id,
    reconciliation.agency_id,
    agencies.agency_name,
    reconciliation.product_code,
    reconciliation.state_code,
    reconciliation.transaction_type,
    reconciliation.accounting_period,
    reconciliation.commission_posting_month,
    reconciliation.expected_basis_amount,
    reconciliation.recorded_basis_amount,
    reconciliation.expected_commission_rate,
    reconciliation.min_recorded_rate as recorded_commission_rate,
    reconciliation.expected_commission_amount,
    reconciliation.recorded_commission_amount,
    reconciliation.commission_variance_amount,
    abs(reconciliation.commission_variance_amount) as absolute_commission_variance_amount,
    reconciliation.recorded_record_count,
    reconciliation.is_chargeback,
    reconciliation.reconciliation_status,
    reconciliation.reconciliation_status in ('MATCHED', 'RELATED_TRANSACTION_QUARANTINED') as is_reconciled
from {{ ref('int_commission_reconciliation') }} as reconciliation
left join {{ ref('dim_agency') }} as agencies
    on reconciliation.agency_id = agencies.agency_id
