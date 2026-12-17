-- Grain: one row per REVERSAL policy transaction (first delivery).
-- Pairs each reversal with the transaction it offsets and checks the pairing.

with transactions as (
    select
        transaction_id,
        policy_term_id,
        transaction_type,
        transaction_effective_date,
        written_premium_amount,
        reversal_of_transaction_id
    from {{ ref('stg_policy_transactions') }}
    where delivery_sequence = 1
),

reversals as (
    select * from transactions
    where transaction_type = 'REVERSAL'
)

select
    reversals.transaction_id as reversal_transaction_id,
    reversals.reversal_of_transaction_id as original_transaction_id,
    reversals.policy_term_id,
    reversals.written_premium_amount as reversal_amount,
    originals.written_premium_amount as original_amount,
    originals.transaction_type as original_transaction_type,
    reversals.reversal_of_transaction_id is null as is_missing_reference,
    (
        reversals.reversal_of_transaction_id is not null
        and originals.transaction_id is null
    ) as is_unknown_original,
    (
        originals.transaction_id is not null
        and (
            reversals.written_premium_amount is null
            or originals.written_premium_amount is null
            or reversals.written_premium_amount <> -originals.written_premium_amount
        )
    ) as is_amount_mismatch,
    (
        originals.transaction_id is not null
        and (
            originals.policy_term_id <> reversals.policy_term_id
            or originals.transaction_effective_date <> reversals.transaction_effective_date
        )
    ) as is_attribute_mismatch,
    (
        reversals.reversal_of_transaction_id is not null
        and count(*) over (partition by reversals.reversal_of_transaction_id) > 1
    ) as is_multiple_reversal
from reversals
left join transactions as originals
    on reversals.reversal_of_transaction_id = originals.transaction_id
