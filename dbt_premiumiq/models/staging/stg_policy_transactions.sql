select
    transaction_id,
    policy_id,
    policy_term_id,
    {{ clean_code('transaction_type') }} as transaction_type,
    transaction_effective_date,
    processed_at,
    cast(processed_at as date) as processed_date,
    accounting_posting_date,
    cast(written_premium_amount as decimal(18, 2)) as written_premium_amount,
    {{ clean_code('transaction_status') }} as transaction_status,
    previous_transaction_id,
    reversal_of_transaction_id,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    -- 1 = first delivery of the transaction; later deliveries are duplicates.
    row_number() over (
        partition by transaction_id order by ingested_at, batch_id, source_record_id
    ) as delivery_sequence
from {{ source('raw', 'raw_policy_transactions') }}
