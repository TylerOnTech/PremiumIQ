{{
    config(
        materialized='incremental',
        unique_key='transaction_id',
        incremental_strategy=incremental_strategy(),
        on_schema_change='append_new_columns',
        partition_by=bq_partition('accounting_period', 'month'),
        cluster_by=bq_cluster(['policy_term_id', 'transaction_type'])
    )
}}

-- Grain: one row per policy transaction_id (first delivery). Duplicate deliveries
-- are excluded here and reported by rule DQ001.
--
-- is_trusted = passed every blocking rule; only trusted rows feed premium
-- recognition. Quarantined rows stay in this table with quarantine_reason so
-- their amounts remain visible in reconciliations.
--
-- Incremental strategy: a late transaction can change the validity of other
-- transactions on the same term (reversal pairing, cancellation premium check),
-- so each run rebuilds every transaction on any policy term that received a row
-- ingested within `incremental_lookback_days` of the latest load already in this
-- table. Use --full-refresh after historical backfills or rule changes.

with validated as (
    select *
    from {{ ref('int_policy_transactions_validated') }}
    where delivery_sequence = 1
        {% if is_incremental() %}
            and policy_term_id in (
                select policy_term_id
                from {{ ref('int_policy_transactions_validated') }}
                where ingested_at >= (
                        select {{ dbt.dateadd('day', -(var('incremental_lookback_days') | int), 'max(ingested_at)') }}
                        from {{ this }}
                    )
            )
        {% endif %}
),

event_checks as (
    select
        transaction_id,
        expected_amount,
        is_premium_mismatch,
        is_reinstatement_without_cancellation,
        is_multiple_cancellation
    from {{ ref('int_coverage_event_checks') }}
),

term_event_failures as (
    -- A reinstatement cannot be recognized if the cancellation it restores was rejected.
    select
        validated.policy_term_id,
        max(
            case when validated.transaction_type = 'CANCELLATION' and event_checks.is_premium_mismatch then 1 else 0 end
        )
            as has_rejected_cancellation
    from validated
    inner join event_checks
        on validated.transaction_id = event_checks.transaction_id
    group by validated.policy_term_id
),

final as (
    select
        validated.transaction_id,
        validated.policy_id,
        validated.policy_term_id,
        validated.customer_id,
        validated.agency_id,
        validated.billing_account_id,
        validated.product_code,
        validated.state_code,
        validated.term_number,
        validated.term_effective_date,
        validated.term_expiration_date,
        validated.transaction_type,
        validated.transaction_status,
        validated.transaction_effective_date,
        validated.effective_month,
        validated.processed_at,
        validated.processed_date,
        validated.accounting_posting_date,
        validated.posting_month,
        validated.accounting_period,
        validated.is_posted_to_closed_period,
        validated.written_premium_amount,
        validated.previous_transaction_id,
        validated.reversal_of_transaction_id,
        event_checks.expected_amount as expected_event_premium_amount,
        coalesce(
            validated.quarantine_reason,
            case
                when event_checks.is_premium_mismatch and validated.transaction_type = 'CANCELLATION'
                    then 'CANCELLATION_PREMIUM_MISMATCH'
                when event_checks.is_premium_mismatch or event_checks.is_reinstatement_without_cancellation
                    then 'REINSTATEMENT_PREMIUM_MISMATCH'
                when event_checks.is_multiple_cancellation then 'MULTIPLE_CANCELLATIONS'
                when validated.transaction_type = 'REINSTATEMENT' and term_event_failures.has_rejected_cancellation = 1
                    then 'REINSTATEMENT_PREMIUM_MISMATCH'
            end
        ) as quarantine_reason,
        validated.source_system,
        validated.source_record_id,
        validated.batch_id,
        validated.ingested_at
    from validated
    left join event_checks
        on validated.transaction_id = event_checks.transaction_id
    left join term_event_failures
        on validated.policy_term_id = term_event_failures.policy_term_id
)

select
    final.*,
    final.quarantine_reason is null as is_trusted,
    case when final.quarantine_reason is null then final.written_premium_amount else 0 end
        as trusted_written_premium_amount
from final
