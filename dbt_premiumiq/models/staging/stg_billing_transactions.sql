select
    billing_transaction_id,
    policy_term_id,
    billing_account_id,
    {{ clean_code('billing_transaction_type') }} as billing_transaction_type,
    billing_date,
    due_date,
    cast(billing_amount as decimal(18, 2)) as billing_amount,
    {{ clean_code('billing_status') }} as billing_status,
    related_policy_transaction_id,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (
        partition by billing_transaction_id order by ingested_at, batch_id, source_record_id
    ) as delivery_sequence
from {{ source('raw', 'raw_billing_transactions') }}
