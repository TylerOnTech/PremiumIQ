select
    coverage_id,
    policy_term_id,
    {{ clean_code('coverage_type') }} as coverage_type,
    cast(coverage_limit as decimal(18, 2)) as coverage_limit,
    cast(deductible as decimal(18, 2)) as deductible,
    cast(coverage_premium as decimal(18, 2)) as coverage_premium,
    effective_date,
    expiration_date,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (partition by coverage_id order by ingested_at, source_record_id) as delivery_sequence
from {{ source('raw', 'raw_policy_coverages') }}
