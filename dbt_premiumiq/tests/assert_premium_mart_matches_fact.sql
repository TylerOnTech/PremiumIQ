-- Guards against row multiplication: the reporting mart's written premium must
-- equal the trusted fact total for each perspective (through the as-of month).
with fact as (
    select sum(trusted_written_premium_amount) as amount
    from {{ ref('fct_policy_transactions') }}
    where accounting_period <= {{ month_start(as_of_date()) }}
),

mart as (
    select sum(net_written_premium) as amount
    from {{ ref('mart_premium_monthly') }}
    where reporting_perspective = 'ACCOUNTING_AS_OF'
)

select
    fact.amount as fact_amount,
    mart.amount as mart_amount
from fact
cross join mart
where fact.amount <> mart.amount
