-- Corrected version proposed in the review (see docs/code_review.md). In the dbt project
-- the same logic lives in int_premium_recognition_schedule and int_commission_reconciliation.

with commission_by_transaction as (
    -- aggregate to the transaction grain before joining: no fan-out
    select policy_transaction_id, sum(commission_amount) as commission
    from commissions
    group by policy_transaction_id
),

layer as (
    select
        t.transaction_id,
        t.agency_id,
        t.effective_date,
        t.expiration_date,
        cast(round(t.written_premium_amount * 100) as bigint) as premium_cents,
        t.expiration_date - t.effective_date as total_days
    from policy_transactions as t
),

slices as (
    -- months overlapping the half-open interval [effective, expiration)
    select
        layer.*,
        m.month_start,
        greatest(m.month_start, layer.effective_date) as slice_start,
        least(m.month_start + interval 1 month, layer.expiration_date) as slice_end
    from layer
    inner join months as m
        on m.month_start < layer.expiration_date
        and m.month_start + interval 1 month > layer.effective_date
),

allocated as (
    -- difference of cumulative allocations, rounded half away from zero, in cents
    select
        agency_id,
        month_start,
        transaction_id,
        sign(premium_cents) * floor((2 * abs(premium_cents) * (cast(slice_end as date) - effective_date) + total_days) / (2 * total_days))
        - sign(premium_cents) * floor((2 * abs(premium_cents) * (slice_start - effective_date) + total_days) / (2 * total_days))
            as earned_cents
    from slices
)

select
    allocated.agency_id,
    allocated.month_start as report_month,
    cast(sum(allocated.earned_cents) as decimal(18, 0)) * 0.01 as earned_premium,
    -- commission is booked once per transaction, in its first month
    sum(case when allocated.month_start = date_trunc('month', l.effective_date)
             then coalesce(cbt.commission, 0) else 0 end) as commission
from allocated
inner join layer as l on allocated.transaction_id = l.transaction_id
left join commission_by_transaction as cbt on allocated.transaction_id = cbt.policy_transaction_id
group by allocated.agency_id, allocated.month_start
order by report_month
