-- Grain: one row per calendar day within the configured spine.
with days as (
    {{ day_spine(var('spine_start'), var('spine_end')) }}
)

select
    date_day,
    {{ month_start('date_day') }} as month_start,
    extract(year from date_day) as calendar_year,
    extract(month from date_day) as calendar_month,
    extract(day from date_day) as day_of_month,
    {{ date_diff_days(month_start('date_day'), add_months(month_start('date_day'), 1)) }} as days_in_month,
    (
        mod(extract(year from date_day), 4) = 0
        and (mod(extract(year from date_day), 100) <> 0 or mod(extract(year from date_day), 400) = 0)
    ) as is_leap_year
from days
