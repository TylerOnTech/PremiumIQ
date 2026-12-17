-- Grain: one row per accounting month through the data as-of month
-- (ACCOUNTING_AS_OF perspective, all products and states).
--
-- period_status (simulated; nothing here is audited or formally approved):
--   OPEN                    the month has not ended as of the data as-of date
--   EXCEPTIONS_OUTSTANDING  the month has ended and has unresolved CRITICAL
--                           exceptions or failed reconciliation checks
--   READY_FOR_REVIEW        ended, no blocking exceptions, close date not reached
--   CLOSED                  ended, no blocking exceptions, close date reached
-- A period is never READY_FOR_REVIEW or CLOSED while blocking exceptions remain.

with periods as (
    select
        accounting_period,
        period_end_date,
        close_date,
        is_period_ended,
        is_close_date_passed
    from {{ ref('dim_accounting_period') }}
    where is_reportable
        and accounting_period >= (select min(accounting_period) from {{ ref('fct_policy_transactions') }})
),

premium as (
    select
        reporting_month as accounting_period,
        sum(opening_unearned_premium) as opening_unearned_premium,
        sum(net_written_premium) as net_written_premium,
        sum(earned_premium) as earned_premium,
        sum(closing_unearned_premium) as closing_unearned_premium,
        sum(rollforward_variance) as unearned_rollforward_variance
    from {{ ref('mart_unearned_premium') }}
    where reporting_perspective = 'ACCOUNTING_AS_OF'
    group by reporting_month
),

quarantined as (
    select
        accounting_period,
        sum(coalesce(written_premium_amount, 0))
            as quarantined_written_premium,
        count(*) as quarantined_transactions
    from {{ ref('fct_policy_transactions') }}
    where not is_trusted
    group by accounting_period
),

billing as (
    select
        billing_month as accounting_period,
        sum(billing_amount) as billed_premium
    from {{ ref('fct_billing_transactions') }}
    where is_trusted
    group by billing_month
),

cash as (
    select
        posting_month as accounting_period,
        sum(recognized_cash_amount) as net_cash_received,
        sum(case when cash_category = 'RECEIPT' then recognized_cash_amount else 0 end) as gross_cash_receipts,
        sum(case when cash_category = 'REFUND' then recognized_cash_amount else 0 end) as refunds_paid,
        sum(unallocated_cash_amount) as unallocated_cash
    from {{ ref('fct_payments') }}
    group by posting_month
),

-- Account balances are carried forward from each activity month until the next.
account_balance_intervals as (
    select
        billing_account_id,
        activity_month,
        lead(activity_month) over (partition by billing_account_id order by activity_month) as next_activity_month,
        closing_balance_amount
    from {{ ref('int_billing_account_activity') }}
),

receivables as (
    select
        periods.accounting_period,
        sum(case when balances.closing_balance_amount > 0 then balances.closing_balance_amount else 0 end)
            as outstanding_receivables,
        sum(case when balances.closing_balance_amount < 0 then balances.closing_balance_amount else 0 end)
            as customer_credit_balances
    from periods
    inner join account_balance_intervals as balances
        on periods.accounting_period >= balances.activity_month
            and (balances.next_activity_month is null or periods.accounting_period < balances.next_activity_month)
    group by periods.accounting_period
),

commissions_expected as (
    select
        accounting_period,
        sum(expected_commission_amount) as expected_commissions
    from {{ ref('int_commission_expected') }}
    group by accounting_period
),

commissions_recorded as (
    select
        posting_month as accounting_period,
        sum(commission_amount) as recorded_commissions
    from {{ ref('fct_commissions') }}
    group by posting_month
),

checks as (
    select
        accounting_period,
        count(*) as reconciliation_checks,
        sum(case when check_status = 'FAIL' then 1 else 0 end) as failed_reconciliation_checks,
        sum(case when check_status = 'FAIL' then abs(unexplained_variance_amount) else 0 end)
            as unexplained_reconciliation_variance
    from {{ ref('int_reconciliation_checks') }}
    group by accounting_period
),

exceptions as (
    select
        accounting_period,
        sum(case when severity = 'CRITICAL' then 1 else 0 end) as unresolved_critical_exceptions,
        count(*) as unresolved_exceptions
    from {{ ref('mart_financial_quality_exceptions') }}
    where resolution_status = 'UNRESOLVED'
    group by accounting_period
),

controls as (
    select
        accounting_period,
        count(distinct control_category) as control_categories_received
    from {{ ref('stg_accounting_control_totals') }}
    where delivery_sequence = 1
    group by accounting_period
),

assembled as (
    select
        periods.accounting_period,
        periods.period_end_date,
        periods.close_date,
        periods.is_period_ended,
        periods.is_close_date_passed,
        coalesce(premium.opening_unearned_premium, 0) as opening_unearned_premium,
        coalesce(premium.net_written_premium, 0) as net_written_premium,
        coalesce(premium.earned_premium, 0) as earned_premium,
        coalesce(premium.closing_unearned_premium, 0) as closing_unearned_premium,
        coalesce(premium.unearned_rollforward_variance, 0) as unearned_rollforward_variance,
        coalesce(quarantined.quarantined_written_premium, 0) as quarantined_written_premium,
        coalesce(quarantined.quarantined_transactions, 0) as quarantined_transactions,
        coalesce(billing.billed_premium, 0) as billed_premium,
        coalesce(cash.gross_cash_receipts, 0) as gross_cash_receipts,
        coalesce(cash.refunds_paid, 0) as refunds_paid,
        coalesce(cash.net_cash_received, 0) as net_cash_received,
        coalesce(cash.unallocated_cash, 0) as unallocated_cash,
        coalesce(receivables.outstanding_receivables, 0) as outstanding_receivables,
        coalesce(receivables.customer_credit_balances, 0) as customer_credit_balances,
        coalesce(commissions_expected.expected_commissions, 0) as expected_commissions,
        coalesce(commissions_recorded.recorded_commissions, 0) as recorded_commissions,
        coalesce(checks.reconciliation_checks, 0) as reconciliation_checks,
        coalesce(checks.failed_reconciliation_checks, 0) as failed_reconciliation_checks,
        coalesce(checks.unexplained_reconciliation_variance, 0) as unexplained_reconciliation_variance,
        coalesce(exceptions.unresolved_critical_exceptions, 0) as unresolved_critical_exceptions,
        coalesce(exceptions.unresolved_exceptions, 0) as unresolved_exceptions,
        case
            when coalesce(controls.control_categories_received, 0) >= 6 then 'COMPLETE'
            when coalesce(controls.control_categories_received, 0) = 0 then 'NO_CONTROLS_RECEIVED'
            else 'PARTIAL_CONTROLS'
        end as data_completeness_status,
        cast({{ add_days('periods.close_date', 1) }} as {{ dbt.type_timestamp() }}) as reporting_cutoff_timestamp
    from periods
    left join premium on periods.accounting_period = premium.accounting_period
    left join quarantined on periods.accounting_period = quarantined.accounting_period
    left join billing on periods.accounting_period = billing.accounting_period
    left join cash on periods.accounting_period = cash.accounting_period
    left join receivables on periods.accounting_period = receivables.accounting_period
    left join commissions_expected on periods.accounting_period = commissions_expected.accounting_period
    left join commissions_recorded on periods.accounting_period = commissions_recorded.accounting_period
    left join checks on periods.accounting_period = checks.accounting_period
    left join exceptions on periods.accounting_period = exceptions.accounting_period
    left join controls on periods.accounting_period = controls.accounting_period
)

select
    assembled.*,
    case
        when not is_period_ended then 'OPEN'
        when unresolved_critical_exceptions > 0 or failed_reconciliation_checks > 0
            or data_completeness_status <> 'COMPLETE' then 'EXCEPTIONS_OUTSTANDING'
        when not is_close_date_passed then 'READY_FOR_REVIEW'
        else 'CLOSED'
    end as period_status
from assembled
