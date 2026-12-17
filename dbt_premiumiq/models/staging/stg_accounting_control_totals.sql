select
    control_id,
    accounting_period,
    {{ clean_code('product_code') }} as product_code,
    {{ clean_code('reporting_entity') }} as reporting_entity,
    {{ clean_code('control_category') }} as control_category,
    cast(control_amount as decimal(18, 2)) as control_amount,
    {{ clean_code('control_source') }} as control_source,
    {{ clean_code('posting_status') }} as posting_status,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (partition by control_id order by ingested_at, source_record_id) as delivery_sequence
from {{ source('raw', 'raw_accounting_control_totals') }}
