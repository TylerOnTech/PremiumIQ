-- Grain: one row per CANCELLATION or REINSTATEMENT transaction (first delivery)
-- that passed record-level validation.
--
-- Recomputes the pro-rata return premium (cancellation) or restored premium
-- (reinstatement) from the validated premium layers of the term and compares it
-- to the amount booked by the policy administration system:
--   cancellation at c:   expected = -sum(layer_amount - cumulative(layer, c))
--   reinstatement at r:  expected = +sum(layer_amount - cumulative(layer, r))
-- over layers that started before the cancellation date.

with valid_transactions as (
    select
        transaction_id,
        policy_term_id,
        transaction_type,
        transaction_effective_date,
        written_premium_amount,
        term_expiration_date
    from {{ ref('int_policy_transactions_validated') }}
    where delivery_sequence = 1
        and quarantine_reason is null
),

layers as (
    select
        policy_term_id,
        transaction_id as layer_transaction_id,
        {{ to_cents('written_premium_amount') }} as layer_amount_cents,
        transaction_effective_date as layer_start,
        {{ date_diff_days('transaction_effective_date', 'term_expiration_date') }} as layer_total_days
    from valid_transactions
    where transaction_type in ('NEW_BUSINESS', 'RENEWAL', 'ENDORSEMENT', 'REVERSAL')
),

events as (
    select
        transaction_id,
        policy_term_id,
        transaction_type,
        transaction_effective_date as event_date,
        written_premium_amount as booked_amount
    from valid_transactions
    where transaction_type in ('CANCELLATION', 'REINSTATEMENT')
),

term_cancellations as (
    select
        policy_term_id,
        min(event_date) as cancellation_date,
        count(*) as cancellation_count
    from events
    where transaction_type = 'CANCELLATION'
    group by policy_term_id
),

event_layers as (
    select
        events.transaction_id,
        sum(
            layers.layer_amount_cents
            - {{ layer_cumulative_cents(
                'layers.layer_amount_cents', 'layers.layer_start', 'layers.layer_total_days', 'events.event_date'
            ) }}
        ) as remaining_cents,
        count(*) as layer_count
    from events
    left join term_cancellations
        on events.policy_term_id = term_cancellations.policy_term_id
    inner join layers
        on events.policy_term_id = layers.policy_term_id
            and layers.layer_start < coalesce(term_cancellations.cancellation_date, events.event_date)
    group by events.transaction_id
),

compared as (
    select
        events.transaction_id,
        events.policy_term_id,
        events.transaction_type,
        events.event_date,
        term_cancellations.cancellation_date,
        coalesce(term_cancellations.cancellation_count, 0) as term_cancellation_count,
        coalesce(event_layers.layer_count, 0) as layer_count,
        events.booked_amount,
        {{ cents_to_amount(
            "case when events.transaction_type = 'CANCELLATION' then -1 else 1 end"
            ~ " * coalesce(event_layers.remaining_cents, 0)"
        ) }} as expected_amount
    from events
    left join term_cancellations
        on events.policy_term_id = term_cancellations.policy_term_id
    left join event_layers
        on events.transaction_id = event_layers.transaction_id
)

select
    transaction_id,
    policy_term_id,
    transaction_type,
    event_date,
    cancellation_date,
    term_cancellation_count,
    layer_count,
    booked_amount,
    expected_amount,
    booked_amount - expected_amount as variance_amount,
    abs(booked_amount - expected_amount) > {{ var('reconciliation_tolerance') }} as is_premium_mismatch,
    (
        transaction_type = 'REINSTATEMENT'
        and (cancellation_date is null or event_date < cancellation_date)
    ) as is_reinstatement_without_cancellation,
    term_cancellation_count > 1 as is_multiple_cancellation
from compared
