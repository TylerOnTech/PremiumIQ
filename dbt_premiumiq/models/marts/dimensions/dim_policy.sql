-- Grain: one row per policy.
with terms as (
    select
        policy_id,
        count(*) as term_count,
        min(effective_date) as first_term_effective_date,
        max(expiration_date) as last_term_expiration_date
    from {{ ref('int_policy_terms_validated') }}
    group by policy_id
)

select
    policies.policy_id,
    policies.customer_id,
    policies.agency_id,
    policies.billing_account_id,
    policies.product_code,
    policies.state_code,
    policies.original_issue_date,
    policies.policy_status,
    coalesce(terms.term_count, 0) as term_count,
    terms.first_term_effective_date,
    terms.last_term_expiration_date
from {{ ref('stg_policies') }} as policies
left join terms
    on policies.policy_id = terms.policy_id
where policies.delivery_sequence = 1
