-- Grain: one row per policy term.
-- Premium and commission inputs for downstream profitability analysis. Losses,
-- loss adjustment expense, taxes, fees and reinsurance are NOT modeled, so this
-- is not an underwriting profitability measure.
-- commission_to_earned_ratio denominator: earned premium (as-of perspective)
-- through the data as-of date; null when earned premium is zero.

with premium as (
    select
        policy_term_id,
        sum(written_premium_as_of) as net_written_premium,
        sum(earned_premium_as_of) as earned_premium_to_date,
        sum(case when reporting_month = {{ month_start(as_of_date()) }} then unearned_premium_as_of else 0 end)
            as unearned_premium_reserve
    from {{ ref('fct_monthly_earned_premium') }}
    group by policy_term_id
),

commissions as (
    select
        policy_term_id,
        sum(expected_commission_amount) as expected_commission_amount,
        sum(recorded_commission_amount) as recorded_commission_amount
    from {{ ref('int_commission_reconciliation') }}
    group by policy_term_id
)

select
    terms.policy_term_id,
    terms.policy_id,
    terms.customer_id,
    terms.agency_id,
    terms.product_code,
    terms.state_code,
    terms.business_type,
    terms.billing_plan,
    terms.effective_date,
    terms.expiration_date,
    terms.term_status,
    terms.covered_days,
    coalesce(premium.net_written_premium, 0) as net_written_premium,
    coalesce(premium.earned_premium_to_date, 0) as earned_premium_to_date,
    coalesce(premium.unearned_premium_reserve, 0) as unearned_premium_reserve,
    coalesce(commissions.expected_commission_amount, 0) as expected_commission_amount,
    coalesce(commissions.recorded_commission_amount, 0) as recorded_commission_amount,
    case
        when coalesce(premium.earned_premium_to_date, 0) <> 0
            then cast(coalesce(commissions.expected_commission_amount, 0) as decimal(18, 6))
                / cast(premium.earned_premium_to_date as decimal(18, 6))
    end as commission_to_earned_ratio
from {{ ref('dim_policy_term') }} as terms
left join premium
    on terms.policy_term_id = premium.policy_term_id
left join commissions
    on terms.policy_term_id = commissions.policy_term_id
where terms.is_valid_term
