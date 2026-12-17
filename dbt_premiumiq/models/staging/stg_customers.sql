select
    customer_id,
    customer_created_date,
    trim(first_name) as first_name,
    trim(last_name) as last_name,
    birth_date,
    trim(postal_code) as postal_code,
    {{ clean_code('state') }} as state_code,
    {{ clean_code('customer_status') }} as customer_status,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (partition by customer_id order by ingested_at, source_record_id) as delivery_sequence
from {{ source('raw', 'raw_customers') }}
