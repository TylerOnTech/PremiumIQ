-- Grain: one row per delivered payment row (duplicates included).
-- Classifies every payment record for cash recognition and account matching.
--   recognized_cash_amount: signed cash for first-delivery SETTLED rows with a
--     valid status (receipts +, payment reversals -, refunds -). Unmatched cash
--     is still cash: it is recognized and held as unallocated.
--   allocated_cash_amount: recognized cash applied to a known billing account.

with payments as (
    select
        payment_id,
        billing_account_id,
        policy_term_id,
        payment_transaction_type,
        payment_date,
        accounting_posting_date,
        payment_amount,
        payment_method,
        payment_status,
        processor_reference,
        reversal_of_payment_id,
        source_system,
        source_record_id,
        batch_id,
        delivery_sequence
    from {{ ref('stg_payments') }}
),

accounts as (
    select
        billing_account_id,
        policy_id,
        product_code,
        state_code,
        agency_id
    from {{ ref('stg_policies') }}
    where delivery_sequence = 1 and billing_account_id is not null
),

originals as (
    select payment_id
    from payments
    where delivery_sequence = 1
),

processor_refs as (
    select
        processor_reference,
        count(distinct payment_id) as payment_ids
    from payments
    group by processor_reference
),

checked as (
    select
        payments.*,
        accounts.policy_id,
        accounts.product_code,
        accounts.state_code,
        accounts.agency_id,
        {{ month_start('payments.accounting_posting_date') }} as posting_month,
        payments.delivery_sequence > 1 as is_duplicate_delivery,
        coalesce(payments.payment_status not in ('SETTLED', 'PENDING', 'FAILED'), true) as is_invalid_status,
        coalesce(payments.payment_transaction_type not in ('PAYMENT', 'REVERSAL', 'REFUND'), true)
            as is_invalid_type,
        accounts.billing_account_id is null as is_unmatched_account,
        (
            payments.payment_transaction_type = 'REVERSAL'
            and (payments.reversal_of_payment_id is null or originals.payment_id is null)
        ) as is_reversal_without_original,
        coalesce(processor_refs.payment_ids > 1, false) as is_shared_processor_reference
    from payments
    left join accounts
        on payments.billing_account_id = accounts.billing_account_id
    left join originals
        on payments.reversal_of_payment_id = originals.payment_id
    left join processor_refs
        on payments.processor_reference = processor_refs.processor_reference
),

classified as (
    select
        checked.*,
        case
            when is_duplicate_delivery then 'DUPLICATE'
            when is_invalid_status or is_invalid_type then 'INVALID_STATUS'
            when payment_status <> 'SETTLED' then 'NOT_SETTLED'
            when is_unmatched_account then 'UNMATCHED_ACCOUNT'
            else 'MATCHED'
        end as reconciliation_status,
        case payment_transaction_type
            when 'PAYMENT' then 'RECEIPT'
            when 'REVERSAL' then 'PAYMENT_REVERSAL'
            when 'REFUND' then 'REFUND'
        end as cash_category
    from checked
)

select
    classified.*,
    case when reconciliation_status in ('MATCHED', 'UNMATCHED_ACCOUNT') then payment_amount else 0 end
        as recognized_cash_amount,
    case when reconciliation_status = 'MATCHED' then payment_amount else 0 end as allocated_cash_amount,
    case when reconciliation_status = 'UNMATCHED_ACCOUNT' then payment_amount else 0 end as unallocated_cash_amount
from classified
