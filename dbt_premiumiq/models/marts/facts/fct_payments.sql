{{
    config(
        partition_by=bq_partition('posting_month', 'month'),
        cluster_by=bq_cluster(['billing_account_id'])
    )
}}

-- Grain: one row per payment_id (first delivery). Duplicate deliveries are
-- excluded here and reported by rule DQ002.

select
    payment_id,
    billing_account_id,
    policy_id,
    policy_term_id,
    product_code,
    state_code,
    agency_id,
    payment_transaction_type,
    cash_category,
    payment_date,
    accounting_posting_date,
    posting_month,
    payment_amount,
    payment_method,
    payment_status,
    processor_reference,
    reversal_of_payment_id,
    reconciliation_status,
    recognized_cash_amount,
    allocated_cash_amount,
    unallocated_cash_amount,
    is_invalid_status,
    is_unmatched_account,
    is_reversal_without_original,
    source_system,
    source_record_id,
    batch_id
from {{ ref('int_payment_reconciliation') }}
where delivery_sequence = 1
