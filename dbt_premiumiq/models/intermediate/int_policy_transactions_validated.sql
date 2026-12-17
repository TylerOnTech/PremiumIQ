-- Grain: one row per delivered policy transaction row (duplicates included).
-- Applies record-level validation rules and assigns the accounting period.
-- Nothing is dropped: failing rows carry a quarantine_reason. Cancellation and
-- reinstatement premium checks need the validated layers and are applied in
-- int_coverage_event_checks; fct_policy_transactions combines both.

with transactions as (
    select
        transaction_id,
        policy_id,
        policy_term_id,
        transaction_type,
        transaction_effective_date,
        processed_at,
        processed_date,
        accounting_posting_date,
        written_premium_amount,
        transaction_status,
        previous_transaction_id,
        reversal_of_transaction_id,
        source_system,
        source_record_id,
        batch_id,
        ingested_at,
        delivery_sequence
    from {{ ref('stg_policy_transactions') }}
),

terms as (
    select
        policy_term_id,
        policy_id,
        term_number,
        effective_date,
        expiration_date,
        product_code,
        state_code,
        agency_id,
        customer_id,
        billing_account_id,
        is_unknown_policy,
        is_invalid_effective_date,
        is_invalid_term_period
    from {{ ref('int_policy_terms_validated') }}
),

policies as (
    select
        policy_id,
        product_code,
        state_code
    from {{ ref('stg_policies') }}
    where delivery_sequence = 1
),

reversals as (
    select
        reversal_transaction_id,
        is_missing_reference,
        is_unknown_original,
        is_amount_mismatch,
        is_attribute_mismatch,
        is_multiple_reversal
    from {{ ref('int_policy_transaction_reversals') }}
),

checked as (
    select
        transactions.*,
        terms.term_number,
        terms.effective_date as term_effective_date,
        terms.expiration_date as term_expiration_date,
        coalesce(terms.product_code, policies.product_code) as product_code,
        coalesce(terms.state_code, policies.state_code) as state_code,
        terms.agency_id,
        terms.customer_id,
        terms.billing_account_id,
        {{ month_start('transactions.accounting_posting_date') }} as posting_month,
        {{ accounting_period('transactions.accounting_posting_date', 'transactions.processed_date') }}
            as accounting_period,
        {{ month_start('transactions.transaction_effective_date') }} as effective_month,

        transactions.delivery_sequence > 1 as is_duplicate_delivery,
        terms.policy_term_id is null as is_unknown_term,
        (
            transactions.policy_id is null
            or policies.policy_id is null
            or (terms.policy_id is not null and terms.policy_id <> transactions.policy_id)
        ) as is_policy_reference_invalid,
        coalesce(
            terms.is_unknown_policy or terms.is_invalid_effective_date or terms.is_invalid_term_period,
            false
        ) as is_parent_term_invalid,
        (
            transactions.written_premium_amount is null
            or abs(transactions.written_premium_amount) > {{ var('max_plausible_premium') }}
        ) as is_invalid_amount,
        coalesce(
            transactions.transaction_type not in (
                'NEW_BUSINESS', 'RENEWAL', 'ENDORSEMENT', 'CANCELLATION', 'REINSTATEMENT', 'REVERSAL'
            )
            or (
                transactions.transaction_type in ('NEW_BUSINESS', 'RENEWAL', 'REINSTATEMENT')
                and transactions.written_premium_amount < 0
            )
            or (transactions.transaction_type = 'CANCELLATION' and transactions.written_premium_amount > 0)
            or (transactions.transaction_type = 'NEW_BUSINESS' and terms.term_number <> 1)
            or (transactions.transaction_type = 'RENEWAL' and terms.term_number = 1)
            or transactions.transaction_status <> 'POSTED',
            false
        ) as is_invalid_classification,
        -- Base transactions start the term; other transactions fall inside [effective, expiration).
        coalesce(
            (
                transactions.transaction_type in ('NEW_BUSINESS', 'RENEWAL')
                and transactions.transaction_effective_date <> terms.effective_date
            )
            or (
                transactions.transaction_type in ('ENDORSEMENT', 'CANCELLATION', 'REINSTATEMENT', 'REVERSAL')
                and (
                    transactions.transaction_effective_date < terms.effective_date
                    or transactions.transaction_effective_date >= terms.expiration_date
                )
            )
            or transactions.transaction_effective_date is null,
            false
        ) as is_outside_term,
        coalesce(reversals.is_missing_reference or reversals.is_unknown_original, false)
            as is_reversal_reference_invalid,
        coalesce(
            reversals.is_amount_mismatch or reversals.is_attribute_mismatch or reversals.is_multiple_reversal,
            false
        ) as is_reversal_amount_invalid
    from transactions
    left join terms
        on transactions.policy_term_id = terms.policy_term_id
    left join policies
        on transactions.policy_id = policies.policy_id
    left join reversals
        on transactions.transaction_id = reversals.reversal_transaction_id
            and transactions.delivery_sequence = 1
),

classified as (
    select
        checked.*,
        case
            when is_duplicate_delivery then 'DUPLICATE_DELIVERY'
            when is_unknown_term then 'UNKNOWN_POLICY_TERM'
            when is_policy_reference_invalid then 'INVALID_POLICY_REFERENCE'
            when is_parent_term_invalid then 'PARENT_TERM_INVALID'
            when is_invalid_amount then 'INVALID_AMOUNT'
            when is_invalid_classification then 'INVALID_CLASSIFICATION'
            when is_outside_term then 'EFFECTIVE_DATE_OUTSIDE_TERM'
            when is_reversal_reference_invalid then 'REVERSAL_REFERENCE_INVALID'
            when is_reversal_amount_invalid then 'REVERSAL_AMOUNT_INVALID'
        end as record_quarantine_reason
    from checked
),

-- A reversal can only be recognized if the transaction it offsets is recognized.
reversal_cascade as (
    select
        classified.transaction_id,
        originals.record_quarantine_reason is not null as is_original_quarantined
    from classified
    inner join classified as originals
        on classified.reversal_of_transaction_id = originals.transaction_id
            and originals.delivery_sequence = 1
    where classified.transaction_type = 'REVERSAL'
        and classified.delivery_sequence = 1
)

select
    classified.*,
    coalesce(
        classified.record_quarantine_reason,
        case when reversal_cascade.is_original_quarantined then 'REVERSED_TRANSACTION_QUARANTINED' end
    ) as quarantine_reason,
    classified.accounting_period > classified.posting_month as is_posted_to_closed_period
from classified
left join reversal_cascade
    on classified.transaction_id = reversal_cascade.transaction_id
        and classified.delivery_sequence = 1
