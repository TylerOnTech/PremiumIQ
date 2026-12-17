-- Grain: one row per accounting period per check family.
-- pass_rate denominator: all executed checks in the cell (PASS + EXPLAINED + FAIL);
-- EXPLAINED checks count as not passed.

with checks as (
    select
        accounting_period,
        check_family,
        check_status,
        abs(variance_amount) as absolute_variance,
        abs(unexplained_variance_amount) as absolute_unexplained_variance
    from {{ ref('int_reconciliation_checks') }}
),

exceptions as (
    select
        accounting_period,
        sum(case when severity = 'CRITICAL' then 1 else 0 end) as critical_exceptions,
        sum(case when severity = 'HIGH' then 1 else 0 end) as high_exceptions,
        count(*) as total_exceptions
    from {{ ref('mart_financial_quality_exceptions') }}
    group by accounting_period
)

select
    {{ surrogate_key(['checks.accounting_period', 'checks.check_family']) }} as quality_summary_id,
    checks.accounting_period,
    checks.check_family,
    count(*) as total_checks,
    sum(case when check_status = 'PASS' then 1 else 0 end) as passed_checks,
    sum(case when check_status = 'EXPLAINED' then 1 else 0 end) as explained_checks,
    sum(case when check_status = 'FAIL' then 1 else 0 end) as failed_checks,
    cast(sum(case when check_status = 'PASS' then 1 else 0 end) as decimal(18, 6))
    / cast(count(*) as decimal(18, 6)) as pass_rate,
    sum(absolute_variance) as total_absolute_variance,
    sum(absolute_unexplained_variance) as total_absolute_unexplained_variance,
    max(coalesce(exceptions.critical_exceptions, 0)) as period_critical_exceptions,
    max(coalesce(exceptions.high_exceptions, 0)) as period_high_exceptions,
    max(coalesce(exceptions.total_exceptions, 0)) as period_total_exceptions
from checks
left join exceptions
    on checks.accounting_period = exceptions.accounting_period
group by checks.accounting_period, checks.check_family
