{{
    config(
        partition_by=bq_partition('posting_month', 'month'),
        cluster_by=bq_cluster(['agency_id'])
    )
}}

-- Grain: one row per commission_transaction_id (first delivery). Duplicate
-- deliveries are excluded and reported by rule DQ017. Recorded values come from
-- the commission system; expected values from int_commission_expected.

with commissions as (
    select
        commission_transaction_id,
        agency_id,
        policy_term_id,
        policy_transaction_id,
        commission_rate,
        commission_basis_amount,
        commission_amount,
        commission_transaction_type,
        posting_date,
        commission_payment_status,
        source_system,
        source_record_id,
        batch_id
    from {{ ref('stg_commission_transactions') }}
    where delivery_sequence = 1
),

source_transactions as (
    select
        transaction_id,
        is_trusted
    from {{ ref('fct_policy_transactions') }}
),

terms as (
    select
        policy_term_id,
        policy_id,
        product_code,
        state_code
    from {{ ref('int_policy_terms_validated') }}
)

select
    commissions.commission_transaction_id,
    commissions.agency_id,
    commissions.policy_term_id,
    terms.policy_id,
    terms.product_code,
    terms.state_code,
    commissions.policy_transaction_id,
    commissions.commission_transaction_type,
    commissions.posting_date,
    {{ month_start('commissions.posting_date') }} as posting_month,
    commissions.commission_rate,
    commissions.commission_basis_amount,
    commissions.commission_amount,
    cast(round(commissions.commission_basis_amount * commissions.commission_rate, 2) as decimal(18, 2))
        as recalculated_commission_amount,
    commissions.commission_payment_status,
    commissions.commission_payment_status = 'UNPAID' as is_payable,
    case when commissions.commission_payment_status = 'UNPAID' then commissions.commission_amount else 0 end
        as commission_payable_amount,
    source_transactions.transaction_id is null as is_orphaned,
    coalesce(source_transactions.is_trusted, false) as is_related_transaction_trusted,
    commissions.source_system,
    commissions.source_record_id,
    commissions.batch_id
from commissions
left join source_transactions
    on commissions.policy_transaction_id = source_transactions.transaction_id
left join terms
    on commissions.policy_term_id = terms.policy_term_id
