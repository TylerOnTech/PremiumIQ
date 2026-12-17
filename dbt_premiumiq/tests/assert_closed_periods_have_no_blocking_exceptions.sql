-- A period cannot be READY_FOR_REVIEW or CLOSED while critical exceptions or
-- failed reconciliation checks remain.
select
    accounting_period,
    period_status
from {{ ref('mart_month_end_close') }}
where period_status in ('READY_FOR_REVIEW', 'CLOSED')
    and (unresolved_critical_exceptions > 0 or failed_reconciliation_checks > 0)
