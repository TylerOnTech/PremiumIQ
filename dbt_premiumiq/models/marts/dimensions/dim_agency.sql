-- Grain: one row per agency.
select
    agency_id,
    agency_name,
    state_code,
    appointment_date,
    agency_status
from {{ ref('stg_agencies') }}
where delivery_sequence = 1
