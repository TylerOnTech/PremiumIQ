select
    policy_term_id,
    policy_id,
    cast(term_number as {{ dbt.type_int() }}) as term_number,
    effective_date,
    expiration_date,
    cast(original_term_premium as decimal(18, 2)) as original_term_premium,
    {{ clean_code('billing_plan') }} as billing_plan,
    {{ clean_code('is_renewal') }} = 'Y' as is_renewal,
    {{ clean_code('term_status') }} as term_status,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (partition by policy_term_id order by ingested_at, source_record_id) as delivery_sequence
from {{ source('raw', 'raw_policy_terms') }}
