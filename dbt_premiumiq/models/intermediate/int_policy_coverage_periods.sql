-- Grain: one row per continuous coverage segment of a valid policy term.
-- A term without cancellation has one segment [effective, expiration).
-- A cancelled term ends at the cancellation date; a reinstatement opens a second
-- segment [reinstatement date, expiration). The gap between segments is
-- uncovered and earns no premium. Intervals are start-inclusive, end-exclusive.

with terms as (
    select
        policy_term_id,
        policy_id,
        effective_date,
        expiration_date
    from {{ ref('int_policy_terms_validated') }}
    where not (is_unknown_policy or is_invalid_effective_date or is_invalid_term_period)
),

events as (
    select
        policy_term_id,
        min(case when transaction_type = 'CANCELLATION' then transaction_effective_date end) as cancellation_date,
        min(case when transaction_type = 'REINSTATEMENT' then transaction_effective_date end) as reinstatement_date
    from {{ ref('fct_policy_transactions') }}
    where is_trusted
        and transaction_type in ('CANCELLATION', 'REINSTATEMENT')
    group by policy_term_id
),

segments as (
    select
        terms.policy_term_id,
        terms.policy_id,
        1 as segment_number,
        terms.effective_date as segment_start,
        coalesce(events.cancellation_date, terms.expiration_date) as segment_end,
        case when events.cancellation_date is not null then 'CANCELLATION' else 'EXPIRATION' end
            as segment_end_reason
    from terms
    left join events
        on terms.policy_term_id = events.policy_term_id

    union all

    select
        terms.policy_term_id,
        terms.policy_id,
        2 as segment_number,
        events.reinstatement_date as segment_start,
        terms.expiration_date as segment_end,
        'EXPIRATION' as segment_end_reason
    from terms
    inner join events
        on terms.policy_term_id = events.policy_term_id
    where events.reinstatement_date is not null
        and events.cancellation_date is not null
)

select
    {{ surrogate_key(['policy_term_id', 'segment_number']) }} as coverage_segment_id,
    segments.*,
    {{ date_diff_days('segment_start', 'segment_end') }} as covered_days
from segments
