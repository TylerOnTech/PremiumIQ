-- Grain: one row per policy term (first delivery).
-- Validates term dates and resolves product, state and agency from the policy.

with terms as (
    select
        policy_term_id,
        policy_id,
        term_number,
        effective_date,
        expiration_date,
        original_term_premium,
        billing_plan,
        is_renewal,
        term_status,
        source_system,
        source_record_id,
        batch_id
    from {{ ref('stg_policy_terms') }}
    where delivery_sequence = 1
),

policies as (
    select
        policy_id,
        customer_id,
        agency_id,
        billing_account_id,
        product_code,
        state_code,
        original_issue_date
    from {{ ref('stg_policies') }}
    where delivery_sequence = 1
),

prior_terms as (
    -- Renewal terms must start when the prior term expires (renewal continuity).
    select
        policy_term_id,
        lag(expiration_date) over (partition by policy_id order by term_number) as prior_expiration,
        lag(effective_date) over (partition by policy_id order by term_number) as prior_effective
    from terms
),

coverage_totals as (
    select
        policy_term_id,
        count(*) as coverage_count,
        sum(coverage_premium) as total_coverage_premium
    from {{ ref('stg_policy_coverages') }}
    where delivery_sequence = 1
    group by policy_term_id
)

select
    terms.policy_term_id,
    terms.policy_id,
    policies.customer_id,
    policies.agency_id,
    policies.billing_account_id,
    policies.product_code,
    policies.state_code,
    policies.original_issue_date,
    terms.term_number,
    case when terms.term_number = 1 then 'NEW_BUSINESS' else 'RENEWAL' end as business_type,
    terms.effective_date,
    terms.expiration_date,
    {{ date_diff_days('terms.effective_date', 'terms.expiration_date') }} as term_days,
    terms.original_term_premium,
    terms.billing_plan,
    terms.is_renewal,
    terms.term_status,
    coalesce(coverage_totals.coverage_count, 0) as coverage_count,
    coverage_totals.total_coverage_premium,
    terms.source_system,
    terms.source_record_id,
    terms.batch_id,

    policies.policy_id is null as is_unknown_policy,
    coalesce(
        terms.effective_date is null
        or terms.effective_date < date '{{ var("min_valid_date") }}'
        or terms.effective_date < policies.original_issue_date
        or (terms.term_number = 1 and terms.effective_date <> policies.original_issue_date)
        or (
            terms.term_number > 1
            and prior_terms.prior_expiration > prior_terms.prior_effective
            and terms.effective_date <> prior_terms.prior_expiration
        ),
        false
    ) as is_invalid_effective_date,
    coalesce(
        terms.expiration_date is null
        or terms.effective_date is null
        or terms.expiration_date <= terms.effective_date,
        true
    ) as is_invalid_term_period,
    coalesce(
        coverage_totals.total_coverage_premium <> terms.original_term_premium, false
    ) as is_coverage_premium_mismatch
from terms
left join policies
    on terms.policy_id = policies.policy_id
left join prior_terms
    on terms.policy_term_id = prior_terms.policy_term_id
left join coverage_totals
    on terms.policy_term_id = coverage_totals.policy_term_id
