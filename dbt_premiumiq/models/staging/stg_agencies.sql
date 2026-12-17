select
    agency_id,
    trim(agency_name) as agency_name,
    {{ clean_code('state') }} as state_code,
    appointment_date,
    {{ clean_code('agency_status') }} as agency_status,
    source_system,
    source_record_id,
    batch_id,
    ingested_at,
    row_number() over (partition by agency_id order by ingested_at, source_record_id) as delivery_sequence
from {{ source('raw', 'raw_agencies') }}
