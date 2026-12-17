-- Grain: one row per reporting perspective x reporting month x product x state.
-- Unearned premium reserve rollforward:
--   opening UPR + net written premium - earned premium = closing UPR
-- opening_unearned_premium is the prior month's independently computed closing
-- balance; rollforward_variance should be zero. A non-zero value is surfaced by
-- rule REC003, never forced to balance.

with monthly as (
    select
        reporting_perspective,
        reporting_month,
        product_code,
        state_code,
        net_written_premium,
        new_business_written_premium,
        renewal_written_premium,
        endorsement_premium_adjustments,
        cancellation_return_premium,
        reinstatement_written_premium,
        earned_premium,
        unearned_premium_reserve
    from {{ ref('mart_premium_monthly') }}
),

cells as (
    select distinct
        reporting_perspective,
        product_code,
        state_code
    from monthly
),

months as (
    select month_start as reporting_month
    from ({{ month_spine(var('spine_start'), var('spine_end')) }}) as spine
    where month_start <= {{ month_start(as_of_date()) }}
),

-- Dense grid so a month with no activity still carries its balances forward.
grid as (
    select
        cells.reporting_perspective,
        cells.product_code,
        cells.state_code,
        months.reporting_month
    from cells
    cross join months
),

dense as (
    select
        grid.reporting_perspective,
        grid.reporting_month,
        grid.product_code,
        grid.state_code,
        coalesce(monthly.net_written_premium, 0) as net_written_premium,
        coalesce(monthly.new_business_written_premium, 0) as new_business_written_premium,
        coalesce(monthly.renewal_written_premium, 0) as renewal_written_premium,
        coalesce(monthly.endorsement_premium_adjustments, 0) as endorsement_premium_adjustments,
        coalesce(monthly.cancellation_return_premium, 0) as cancellation_return_premium,
        coalesce(monthly.reinstatement_written_premium, 0) as reinstatement_written_premium,
        coalesce(monthly.earned_premium, 0) as earned_premium,
        coalesce(monthly.unearned_premium_reserve, 0) as closing_unearned_premium
    from grid
    left join monthly
        on grid.reporting_perspective = monthly.reporting_perspective
            and grid.reporting_month = monthly.reporting_month
            and grid.product_code = monthly.product_code
            and grid.state_code = monthly.state_code
),

rolled as (
    select
        dense.*,
        coalesce(
            lag(closing_unearned_premium) over (
                partition by reporting_perspective, product_code, state_code order by reporting_month
            ),
            0
        ) as opening_unearned_premium
    from dense
)

select
    {{ surrogate_key(['reporting_perspective', 'reporting_month', 'product_code', 'state_code']) }}
        as unearned_premium_id,
    reporting_perspective,
    reporting_month,
    product_code,
    state_code,
    opening_unearned_premium,
    net_written_premium,
    new_business_written_premium,
    renewal_written_premium,
    endorsement_premium_adjustments,
    cancellation_return_premium,
    reinstatement_written_premium,
    earned_premium,
    closing_unearned_premium,
    opening_unearned_premium + net_written_premium - earned_premium - closing_unearned_premium
        as rollforward_variance
from rolled
where opening_unearned_premium <> 0
    or net_written_premium <> 0
    or earned_premium <> 0
    or closing_unearned_premium <> 0
