{{
    config(
        partition_by=bq_partition('billing_month', 'month'),
        cluster_by=bq_cluster(['billing_account_id'])
    )
}}

-- Grain: one row per billing_transaction_id (first delivery). Duplicate deliveries
-- are excluded and reported by rule DQ011. Charges are positive, credits negative.

with billing as (
    select
        billing_transaction_id,
        policy_term_id,
        billing_account_id,
        billing_transaction_type,
        billing_date,
        due_date,
        billing_amount,
        billing_status,
        related_policy_transaction_id,
        source_system,
        source_record_id,
        batch_id
    from {{ ref('stg_billing_transactions') }}
    where delivery_sequence = 1
),

terms as (
    select
        policy_term_id,
        policy_id,
        billing_account_id,
        product_code,
        state_code,
        agency_id
    from {{ ref('int_policy_terms_validated') }}
),

accounts as (
    select distinct billing_account_id
    from {{ ref('stg_policies') }}
    where delivery_sequence = 1 and billing_account_id is not null
),

checked as (
    select
        billing.*,
        terms.policy_id,
        terms.product_code,
        terms.state_code,
        terms.agency_id,
        {{ month_start('billing.billing_date') }} as billing_month,
        (billing.billing_account_id is null or accounts.billing_account_id is null) as is_unknown_account,
        terms.policy_term_id is null as is_unknown_term,
        (terms.billing_account_id is not null and terms.billing_account_id <> billing.billing_account_id)
            as is_account_term_mismatch,
        billing.billing_amount is null as is_invalid_amount
    from billing
    left join accounts
        on billing.billing_account_id = accounts.billing_account_id
    left join terms
        on billing.policy_term_id = terms.policy_term_id
)

select
    checked.*,
    case
        when is_unknown_account then 'UNKNOWN_BILLING_ACCOUNT'
        when is_unknown_term then 'UNKNOWN_POLICY_TERM'
        when is_account_term_mismatch then 'ACCOUNT_TERM_MISMATCH'
        when is_invalid_amount then 'INVALID_AMOUNT'
    end as quarantine_reason,
    not(is_unknown_account or is_unknown_term or is_account_term_mismatch or is_invalid_amount) as is_trusted
from checked
