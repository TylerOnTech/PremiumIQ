-- Every first-delivered source transaction reaches fct_policy_transactions
-- (trusted or quarantined); nothing is silently dropped or duplicated.
with source_totals as (
    select
        count(*) as records,
        sum(written_premium_amount) as amount
    from {{ ref('stg_policy_transactions') }}
    where delivery_sequence = 1
),

fact_totals as (
    select
        count(*) as records,
        sum(written_premium_amount) as amount
    from {{ ref('fct_policy_transactions') }}
)

select *
from source_totals
cross join fact_totals
where source_totals.records <> fact_totals.records
    or source_totals.amount <> fact_totals.amount
