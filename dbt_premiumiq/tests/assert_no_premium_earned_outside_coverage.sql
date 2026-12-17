-- No net premium may be allocated to a month with no covered day: before the
-- term, after expiration, after a cancellation, or inside a reinstatement gap.
with schedule as (
    select
        policy_term_id,
        allocation_month,
        sum(allocated_cents) as allocated_cents
    from {{ ref('int_premium_recognition_schedule') }}
    group by policy_term_id, allocation_month
),

covered_months as (
    select distinct
        schedule.policy_term_id,
        schedule.allocation_month
    from schedule
    inner join {{ ref('int_policy_coverage_periods') }} as segments
        on schedule.policy_term_id = segments.policy_term_id
            and segments.segment_start < {{ add_months('schedule.allocation_month', 1) }}
            and schedule.allocation_month < segments.segment_end
)

select schedule.*
from schedule
left join covered_months
    on schedule.policy_term_id = covered_months.policy_term_id
        and schedule.allocation_month = covered_months.allocation_month
where covered_months.policy_term_id is null
    and schedule.allocated_cents <> 0
