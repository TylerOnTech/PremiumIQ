-- Grain: one row per accounting month (calendar month).
-- Month M closes at the end of day `period_close_day` of month M+1 (simulated).
with months as (
    {{ month_spine(var('spine_start'), var('spine_end')) }}
)

select
    month_start as accounting_period,
    {{ add_days(add_months('month_start', 1), -1) }} as period_end_date,
    {{ period_close_date('month_start') }} as close_date,
    {{ date_diff_days('month_start', add_months('month_start', 1)) }} as days_in_period,
    {{ add_months('month_start', 1) }} <= {{ add_days(as_of_date(), 1) }} as is_period_ended,
    {{ period_close_date('month_start') }} <= {{ as_of_date() }} as is_close_date_passed,
    month_start <= {{ month_start(as_of_date()) }} as is_reportable
from months
