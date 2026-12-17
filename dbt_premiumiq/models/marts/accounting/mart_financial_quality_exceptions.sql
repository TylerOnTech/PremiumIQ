-- Grain: one row per exception: every record-level rule violation plus every
-- reconciliation check that did not PASS (failed checks, and control variances
-- explained only by quarantined records, reported under REC006).
-- Commission check failures are already reported as record-level violations
-- (DQ014-DQ018, DQ027) and are not repeated.

with violations as (
    select
        violation_id as exception_source_id,
        rule_id,
        source_table,
        source_record_id,
        business_key,
        policy_id,
        policy_term_id,
        billing_account_id,
        agency_id,
        accounting_period,
        observed_value,
        expected_condition,
        expected_amount,
        actual_amount,
        financial_impact,
        batch_id,
        cast(null as {{ dbt.type_string() }}) as check_status
    from {{ ref('int_financial_data_quality_violations') }}
),

failed_checks as (
    select
        check_id as exception_source_id,
        case when check_family = 'CONTROL' and check_status = 'EXPLAINED' then 'REC006' else rule_id end as rule_id,
        case when check_family = 'CONTROL' then 'raw_accounting_control_totals' else 'warehouse' end as source_table,
        source_record_id,
        business_key,
        cast(null as {{ dbt.type_string() }}) as policy_id,
        policy_term_id,
        billing_account_id,
        cast(null as {{ dbt.type_string() }}) as agency_id,
        accounting_period,
        reconciliation_type || ': actual ' || cast(actual_amount as {{ dbt.type_string() }})
        || ' vs expected ' || cast(expected_amount as {{ dbt.type_string() }}) as observed_value,
        check_description as expected_condition,
        expected_amount,
        actual_amount,
        unexplained_variance_amount as financial_impact,
        cast(null as {{ dbt.type_string() }}) as batch_id,
        check_status
    from {{ ref('int_reconciliation_checks') }}
    where check_status <> 'PASS'
        and check_family <> 'COMMISSION'
),

unioned as (
    select * from violations
    union all
    select * from failed_checks
)

select
    {{ surrogate_key(['unioned.exception_source_id', 'unioned.rule_id']) }} as exception_id,
    unioned.rule_id,
    rules.rule_name,
    rules.rule_category,
    rules.severity,
    rules.exception_class,
    rules.blocks_trusted_reporting,
    rules.source_system,
    unioned.source_table,
    unioned.source_record_id,
    unioned.business_key,
    unioned.policy_id,
    unioned.policy_term_id,
    unioned.billing_account_id,
    unioned.agency_id,
    unioned.accounting_period,
    rules.rule_name || ' (' || coalesce(unioned.business_key, 'n/a') || ')' as exception_description,
    unioned.observed_value,
    unioned.expected_condition,
    unioned.expected_amount,
    unioned.actual_amount,
    unioned.actual_amount - unioned.expected_amount as signed_variance,
    abs(unioned.actual_amount - unioned.expected_amount) as absolute_variance,
    cast({{ var('reconciliation_tolerance') }} as decimal(18, 2)) as tolerance,
    unioned.financial_impact,
    rules.recommended_action,
    unioned.check_status,
    'UNRESOLVED' as resolution_status,
    cast('{{ run_started_at.strftime("%Y-%m-%d %H:%M:%S") }}' as {{ dbt.type_timestamp() }}) as detected_at,
    unioned.batch_id
from unioned
left join {{ ref('dq_rule_catalog') }} as rules
    on unioned.rule_id = rules.rule_id
