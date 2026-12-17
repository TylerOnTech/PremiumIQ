-- A term whose coverage ended before the as-of month has no unearned premium
-- left, and earned premium never exceeds written premium for it.
with term_totals as (
    select
        policy_term_id,
        sum(written_premium_as_of) as written,
        sum(earned_premium_as_of) as earned,
        sum(case when reporting_month = {{ month_start(as_of_date()) }} then unearned_premium_as_of else 0 end)
            as unearned
    from {{ ref('fct_monthly_earned_premium') }}
    group by policy_term_id
)

select term_totals.*
from term_totals
inner join {{ ref('dim_policy_term') }} as terms
    on term_totals.policy_term_id = terms.policy_term_id
where terms.expiration_date < {{ month_start(as_of_date()) }}
    and (term_totals.unearned <> 0 or term_totals.earned <> term_totals.written)
