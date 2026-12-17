{{
    config(
        partition_by=bq_partition('reporting_month', 'month'),
        cluster_by=bq_cluster(['product_code', 'state_code', 'agency_id'])
    )
}}

-- Grain: one row per policy term per reporting month (sparse; see
-- int_policy_term_monthly_premium). Both reporting perspectives are carried as
-- separate columns; amounts are NUMERIC(18,2) converted from integer cents.

select
    {{ surrogate_key(['monthly.policy_term_id', 'monthly.reporting_month']) }} as monthly_earned_premium_id,
    monthly.policy_term_id,
    terms.policy_id,
    terms.customer_id,
    terms.agency_id,
    terms.product_code,
    terms.state_code,
    terms.business_type,
    monthly.reporting_month,
    {{ cents_to_amount('monthly.written_as_of_cents') }} as written_premium_as_of,
    {{ cents_to_amount('monthly.earned_as_of_cents') }} as earned_premium_as_of,
    {{ cents_to_amount('monthly.unearned_as_of_cents') }} as unearned_premium_as_of,
    {{ cents_to_amount('monthly.written_effective_cents') }} as written_premium_effective,
    {{ cents_to_amount('monthly.earned_effective_cents') }} as earned_premium_effective,
    {{ cents_to_amount('monthly.unearned_effective_cents') }} as unearned_premium_effective
from {{ ref('int_policy_term_monthly_premium') }} as monthly
inner join {{ ref('int_policy_terms_validated') }} as terms
    on monthly.policy_term_id = terms.policy_term_id
