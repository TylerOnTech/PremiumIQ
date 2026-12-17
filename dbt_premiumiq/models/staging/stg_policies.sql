select
    policy_id,
    customer_id,
    agency_id,
    billing_account_id,
    {{ clean_code('product_code') }} as product_code,
    {{ clean_code('state') }} as state_code,
    original_issue_date,
    {{ clean_code('policy_status') }} as policy_status,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (partition by policy_id order by ingested_at, source_record_id) as delivery_sequence
from {{ source('raw', 'raw_policies') }}
