-- Every policy term: cumulative written premium = cumulative earned premium +
-- closing unearned premium at the as-of month, under both perspectives. Earned
-- and unearned are each computed from the allocation schedule, so this checks
-- that cancellation/reinstatement premiums match the coverage they remove/restore.
with totals as (
    select
        policy_term_id,
        sum(written_as_of_cents) as written_as_of,
        sum(earned_as_of_cents) as earned_as_of,
        sum(case when reporting_month = {{ month_start(as_of_date()) }} then unearned_as_of_cents else 0 end)
            as unearned_as_of,
        sum(written_effective_cents) as written_effective,
        sum(earned_effective_cents) as earned_effective,
        sum(case when reporting_month = {{ month_start(as_of_date()) }} then unearned_effective_cents else 0 end)
            as unearned_effective
    from {{ ref('int_policy_term_monthly_premium') }}
    group by policy_term_id
)

select *
from totals
where written_as_of <> earned_as_of + unearned_as_of
    or written_effective <> earned_effective + unearned_effective
