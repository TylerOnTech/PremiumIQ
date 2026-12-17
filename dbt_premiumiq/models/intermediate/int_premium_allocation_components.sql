-- Grain: one row per (booking transaction, premium layer) allocation component.
--
-- * Every trusted NEW_BUSINESS, RENEWAL, ENDORSEMENT and REVERSAL transaction is a
--   premium layer earned pro-rata over [its effective date, term expiration).
--   It contributes one component: itself, sign +1, over the full layer interval.
-- * A trusted CANCELLATION effective c contributes, for each layer that started
--   before c, a component with sign -1 over [c, layer end). This removes exactly
--   the allocation the layer would have earned after c, so no premium is earned
--   after coverage ends.
-- * A trusted REINSTATEMENT effective r contributes, for the same layers, a
--   component with sign +1 over [r, layer end). Days in [c, r) stay unearned.
--
-- known_month_as_of: accounting period in which the booking transaction is known
-- known_month_effective: month of the booking transaction's effective date

with trusted as (
    select
        transaction_id,
        policy_term_id,
        transaction_type,
        transaction_effective_date,
        written_premium_amount,
        term_expiration_date,
        accounting_period,
        effective_month
    from {{ ref('fct_policy_transactions') }}
    where is_trusted
),

layers as (
    select
        policy_term_id,
        transaction_id as layer_transaction_id,
        transaction_type as layer_transaction_type,
        {{ to_cents('written_premium_amount') }} as layer_amount_cents,
        transaction_effective_date as layer_start,
        term_expiration_date as layer_end,
        {{ date_diff_days('transaction_effective_date', 'term_expiration_date') }} as layer_total_days,
        accounting_period,
        effective_month
    from trusted
    where transaction_type in ('NEW_BUSINESS', 'RENEWAL', 'ENDORSEMENT', 'REVERSAL')
),

cancellations as (
    select
        policy_term_id,
        transaction_id,
        transaction_effective_date,
        accounting_period,
        effective_month
    from trusted
    where transaction_type = 'CANCELLATION'
),

reinstatements as (
    select
        reinstatements.policy_term_id,
        reinstatements.transaction_id,
        reinstatements.transaction_effective_date,
        reinstatements.accounting_period,
        reinstatements.effective_month,
        cancellations.transaction_effective_date as cancellation_date
    from trusted as reinstatements
    inner join cancellations
        on reinstatements.policy_term_id = cancellations.policy_term_id
    where reinstatements.transaction_type = 'REINSTATEMENT'
),

layer_components as (
    select
        layer_transaction_id as source_transaction_id,
        layer_transaction_type as source_transaction_type,
        layers.*,
        1 as allocation_sign,
        layer_start as component_start,
        layer_end as component_end,
        accounting_period as known_month_as_of,
        effective_month as known_month_effective
    from layers
),

cancellation_components as (
    select
        cancellations.transaction_id as source_transaction_id,
        'CANCELLATION' as source_transaction_type,
        layers.*,
        -1 as allocation_sign,
        cancellations.transaction_effective_date as component_start,
        layers.layer_end as component_end,
        cancellations.accounting_period as known_month_as_of,
        cancellations.effective_month as known_month_effective
    from cancellations
    inner join layers
        on cancellations.policy_term_id = layers.policy_term_id
            and cancellations.transaction_effective_date > layers.layer_start
),

reinstatement_components as (
    select
        reinstatements.transaction_id as source_transaction_id,
        'REINSTATEMENT' as source_transaction_type,
        layers.*,
        1 as allocation_sign,
        reinstatements.transaction_effective_date as component_start,
        layers.layer_end as component_end,
        reinstatements.accounting_period as known_month_as_of,
        reinstatements.effective_month as known_month_effective
    from reinstatements
    inner join layers
        on reinstatements.policy_term_id = layers.policy_term_id
            and reinstatements.cancellation_date > layers.layer_start
),

unioned as (
    select * from layer_components
    union all
    select * from cancellation_components
    union all
    select * from reinstatement_components
)

select
    {{ surrogate_key(['source_transaction_id', 'layer_transaction_id']) }} as allocation_component_id,
    policy_term_id,
    source_transaction_id,
    source_transaction_type,
    layer_transaction_id,
    layer_transaction_type,
    layer_amount_cents,
    layer_start,
    layer_end,
    layer_total_days,
    allocation_sign,
    component_start,
    component_end,
    known_month_as_of,
    known_month_effective
from unioned
