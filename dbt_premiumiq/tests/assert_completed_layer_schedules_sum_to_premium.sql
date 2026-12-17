-- A premium layer's own schedule must sum exactly to its premium (no rounding drift).
select
    components.allocation_component_id,
    components.layer_amount_cents,
    sum(schedule.allocated_cents) as scheduled_cents
from {{ ref('int_premium_allocation_components') }} as components
inner join {{ ref('int_premium_recognition_schedule') }} as schedule
    on components.allocation_component_id = schedule.allocation_component_id
where components.source_transaction_id = components.layer_transaction_id
group by components.allocation_component_id, components.layer_amount_cents
having sum(schedule.allocated_cents) <> components.layer_amount_cents
