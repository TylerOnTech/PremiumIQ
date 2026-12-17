-- Grain: one row per policy term per reporting month (through the data as-of
-- month) in which the term has written premium, earned premium or a non-zero
-- unearned balance under either reporting perspective. Amounts in integer cents.
--
-- Two perspectives (see docs/financial_methodology.md):
--   ACCOUNTING AS-OF: a transaction is known from its accounting period. Earned
--     premium for allocation month a booked in period k is recognized in
--     greatest(k, a), so backdated transactions produce a catch-up in the period
--     they are booked and closed periods never change.
--   EFFECTIVE DATE: a transaction is known from its effective month; earned
--     premium is recognized in the month coverage is provided.
-- Unearned premium at the end of month m = allocations known by m whose
-- allocation month is after m. Earned and unearned are each computed from the
-- allocation schedule, not as a residual of written premium.

with schedule as (
    select
        policy_term_id,
        known_month_as_of,
        known_month_effective,
        allocation_month,
        sum(allocated_cents) as allocated_cents
    from {{ ref('int_premium_recognition_schedule') }}
    group by policy_term_id, known_month_as_of, known_month_effective, allocation_month
),

months as (
    select month_start
    from ({{ month_spine(var('spine_start'), var('spine_end')) }}) as spine
    where month_start <= {{ month_start(as_of_date()) }}
),

written as (
    select
        policy_term_id,
        accounting_period,
        effective_month,
        {{ to_cents('written_premium_amount') }} as written_cents
    from {{ ref('fct_policy_transactions') }}
    where is_trusted
),

measures as (
    select
        policy_term_id,
        accounting_period as reporting_month,
        written_cents as written_as_of_cents,
        0 as written_effective_cents,
        0 as earned_as_of_cents,
        0 as earned_effective_cents,
        0 as unearned_as_of_cents,
        0 as unearned_effective_cents
    from written

    union all

    select
        policy_term_id,
        effective_month,
        0,
        written_cents,
        0,
        0,
        0,
        0
    from written

    union all

    select
        policy_term_id,
        greatest(known_month_as_of, allocation_month),
        0,
        0,
        allocated_cents,
        0,
        0,
        0
    from schedule

    union all

    select
        policy_term_id,
        greatest(known_month_effective, allocation_month),
        0,
        0,
        0,
        allocated_cents,
        0,
        0
    from schedule

    union all

    select
        schedule.policy_term_id,
        months.month_start,
        0,
        0,
        0,
        0,
        schedule.allocated_cents,
        0
    from schedule
    inner join months
        on schedule.known_month_as_of <= months.month_start
            and schedule.allocation_month > months.month_start

    union all

    select
        schedule.policy_term_id,
        months.month_start,
        0,
        0,
        0,
        0,
        0,
        schedule.allocated_cents
    from schedule
    inner join months
        on schedule.known_month_effective <= months.month_start
            and schedule.allocation_month > months.month_start
)

select
    policy_term_id,
    reporting_month,
    sum(written_as_of_cents) as written_as_of_cents,
    sum(earned_as_of_cents) as earned_as_of_cents,
    sum(unearned_as_of_cents) as unearned_as_of_cents,
    sum(written_effective_cents) as written_effective_cents,
    sum(earned_effective_cents) as earned_effective_cents,
    sum(unearned_effective_cents) as unearned_effective_cents
from measures
where reporting_month <= {{ month_start(as_of_date()) }}
group by policy_term_id, reporting_month
