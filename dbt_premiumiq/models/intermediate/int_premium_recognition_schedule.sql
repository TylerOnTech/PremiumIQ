{{
    config(
        partition_by=bq_partition('allocation_month', 'month'),
        cluster_by=bq_cluster(['policy_term_id'])
    )
}}

-- Grain: one row per allocation component per calendar month it overlaps.
--
-- Monthly interval-overlap calculation (no daily expansion): for each month the
-- component's slice is [greatest(component_start, month_start),
-- least(component_end, next_month_start)) and its premium is
--   sign * (cumulative(layer, slice_end) - cumulative(layer, slice_start))
-- where cumulative() is the layer's daily pro-rata allocation in integer cents,
-- rounded half away from zero only once per boundary. Summing the slices of a
-- component telescopes to cumulative(end) - cumulative(start), so a completed
-- schedule reconciles to the premium to the cent.

with components as (
    select
        allocation_component_id,
        policy_term_id,
        source_transaction_id,
        source_transaction_type,
        layer_transaction_id,
        layer_amount_cents,
        layer_start,
        layer_total_days,
        allocation_sign,
        component_start,
        component_end,
        known_month_as_of,
        known_month_effective
    from {{ ref('int_premium_allocation_components') }}
    where component_end > component_start
),

months as (
    select
        month_start,
        {{ add_months('month_start', 1) }} as next_month_start
    from ({{ month_spine(var('spine_start'), var('spine_end')) }}) as spine
),

slices as (
    select
        components.*,
        months.month_start as allocation_month,
        greatest(components.component_start, months.month_start) as slice_start,
        least(components.component_end, months.next_month_start) as slice_end
    from components
    inner join months
        on components.component_end > months.month_start
            and components.component_start < months.next_month_start
)

select
    allocation_component_id,
    policy_term_id,
    source_transaction_id,
    source_transaction_type,
    layer_transaction_id,
    allocation_sign,
    known_month_as_of,
    known_month_effective,
    allocation_month,
    slice_start,
    slice_end,
    {{ date_diff_days('slice_start', 'slice_end') }} as covered_days,
    allocation_sign * (
        {{ layer_cumulative_cents('layer_amount_cents', 'layer_start', 'layer_total_days', 'slice_end') }}
        - {{ layer_cumulative_cents('layer_amount_cents', 'layer_start', 'layer_total_days', 'slice_start') }}
    ) as allocated_cents
from slices
