select
    commission_transaction_id,
    agency_id,
    policy_term_id,
    policy_transaction_id,
    cast(commission_rate as decimal(9, 4)) as commission_rate,
    cast(commission_basis_amount as decimal(18, 2)) as commission_basis_amount,
    cast(commission_amount as decimal(18, 2)) as commission_amount,
    {{ clean_code('commission_transaction_type') }} as commission_transaction_type,
    posting_date,
    {{ clean_code('payment_status') }} as commission_payment_status,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (
        partition by commission_transaction_id order by ingested_at, batch_id, source_record_id
    ) as delivery_sequence
from {{ source('raw', 'raw_commission_transactions') }}
