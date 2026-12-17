select
    payment_id,
    billing_account_id,
    policy_term_id,
    {{ clean_code('payment_transaction_type') }} as payment_transaction_type,
    payment_date,
    accounting_posting_date,
    cast(payment_amount as decimal(18, 2)) as payment_amount,
    {{ clean_code('payment_method') }} as payment_method,
    {{ clean_code('payment_status') }} as payment_status,
    processor_reference,
    reversal_of_payment_id,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (
        partition by payment_id order by ingested_at, batch_id, source_record_id
    ) as delivery_sequence
from {{ source('raw', 'raw_payments') }}
