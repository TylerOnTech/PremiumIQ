-- Grain: one row per policy term, with validation status and coverage segments.
with segments as (
    select
        policy_term_id,
        sum(covered_days) as covered_days,
        count(*) as coverage_segment_count,
        max(case when segment_end_reason = 'CANCELLATION' then segment_end end) as cancellation_date,
        max(case when segment_number = 2 then segment_start end) as reinstatement_date
    from {{ ref('int_policy_coverage_periods') }}
    group by policy_term_id
)

select
    terms.policy_term_id,
    terms.policy_id,
    terms.customer_id,
    terms.agency_id,
    terms.billing_account_id,
    terms.product_code,
    terms.state_code,
    terms.term_number,
    terms.business_type,
    terms.effective_date,
    terms.expiration_date,
    terms.term_days,
    terms.original_term_premium,
    terms.billing_plan,
    terms.term_status,
    terms.coverage_count,
    segments.covered_days,
    coalesce(segments.coverage_segment_count, 0) as coverage_segment_count,
    segments.cancellation_date,
    segments.reinstatement_date,
    {{ date_diff_days('segments.cancellation_date', 'segments.reinstatement_date') }} as coverage_gap_days,
    not(terms.is_unknown_policy or terms.is_invalid_effective_date or terms.is_invalid_term_period)
        as is_valid_term
from {{ ref('int_policy_terms_validated') }} as terms
left join segments
    on terms.policy_term_id = segments.policy_term_id
