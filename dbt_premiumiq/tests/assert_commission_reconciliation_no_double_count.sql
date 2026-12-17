-- Expected commissions in the reconciliation equal the expected commission
-- model (no fan-out from joining recorded commissions).
with expected as (
    select sum(expected_commission_amount) as amount from {{ ref('int_commission_expected') }}
),

reconciled as (
    select sum(expected_commission_amount) as amount from {{ ref('int_commission_reconciliation') }}
)

select *
from expected
cross join reconciled
where expected.amount <> reconciled.amount
