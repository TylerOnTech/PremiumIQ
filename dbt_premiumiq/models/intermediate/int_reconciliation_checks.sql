-- Grain: one row per executed reconciliation check.
-- Every check records expected and actual amounts, the variance, any variance
-- explained by already-flagged records, and a PASS / EXPLAINED / FAIL status.
-- Check families:
--   REC005 source -> fact written premium completeness, per accounting period
--   REC001 fact -> reporting mart written premium, per accounting period
--   REC002 written = earned + unearned, per policy term (as-of perspective)
--   REC003 unearned premium rollforward, per perspective/month/product/state
--   REC004 billed = written premium for terms whose billing is complete
--   CONTROL independent control totals (fail -> DQ020, explained -> REC006)
--   COMMISSION expected vs recorded commission per policy transaction

{% set tol = var('reconciliation_tolerance') %}
{% set str = dbt.type_string() %}

with source_written as (
    select
        {{ accounting_period('accounting_posting_date', 'processed_date') }} as accounting_period,
        sum(written_premium_amount) as amount
    from {{ ref('stg_policy_transactions') }}
    where delivery_sequence = 1
    group by accounting_period
),

fact_written as (
    select
        accounting_period,
        sum(written_premium_amount) as all_amount,
        sum(trusted_written_premium_amount) as trusted_amount
    from {{ ref('fct_policy_transactions') }}
    group by accounting_period
),

mart_written as (
    select
        reporting_month as accounting_period,
        sum(net_written_premium) as amount
    from {{ ref('mart_premium_monthly') }}
    where reporting_perspective = 'ACCOUNTING_AS_OF'
    group by reporting_month
),

term_identity as (
    select
        policy_term_id,
        sum(written_as_of_cents) as written_cents,
        sum(earned_as_of_cents) as earned_cents,
        sum(case when reporting_month = {{ month_start(as_of_date()) }} then unearned_as_of_cents else 0 end)
            as unearned_cents
    from {{ ref('int_policy_term_monthly_premium') }}
    group by policy_term_id
),

checks as (
    select
        'REC005' as check_family,
        'REC005' as rule_id,
        'SOURCE_TO_FACT_WRITTEN_PREMIUM' as reconciliation_type,
        source_written.accounting_period,
        'PAS' as source_system,
        cast(null as {{ str }}) as policy_term_id,
        cast(null as {{ str }}) as billing_account_id,
        cast(source_written.accounting_period as {{ str }}) as business_key,
        cast(null as {{ str }}) as source_record_id,
        source_written.amount as expected_amount,
        coalesce(fact_written.all_amount, 0) as actual_amount,
        cast(0 as decimal(18, 2)) as explained_variance_amount,
        'Source written premium (first deliveries) vs fct_policy_transactions trusted + quarantined'
            as check_description,
        cast(null as {{ str }}) as precomputed_status
    from source_written
    left join fact_written
        on source_written.accounting_period = fact_written.accounting_period

    union all

    select
        'REC001',
        'REC001',
        'FACT_TO_MART_WRITTEN_PREMIUM',
        fact_written.accounting_period,
        'WAREHOUSE',
        null,
        null,
        cast(fact_written.accounting_period as {{ str }}),
        null,
        fact_written.trusted_amount,
        coalesce(mart_written.amount, 0),
        0,
        'Trusted written premium in fct_policy_transactions vs mart_premium_monthly (as-of)',
        null
    from fact_written
    left join mart_written
        on fact_written.accounting_period = mart_written.accounting_period
    where fact_written.accounting_period <= {{ month_start(as_of_date()) }}

    union all

    select
        'REC002',
        'REC002',
        'WRITTEN_EQUALS_EARNED_PLUS_UNEARNED',
        {{ month_start(as_of_date()) }},
        'WAREHOUSE',
        policy_term_id,
        null,
        policy_term_id,
        null,
        {{ cents_to_amount('written_cents') }},
        {{ cents_to_amount('earned_cents + unearned_cents') }},
        0,
        'Cumulative written premium vs cumulative earned + closing unearned premium for the term',
        null
    from term_identity

    union all

    select
        'REC003',
        'REC003',
        'UNEARNED_PREMIUM_ROLLFORWARD_' || reporting_perspective,
        reporting_month,
        'WAREHOUSE',
        null,
        null,
        reporting_perspective || '|' || product_code || '|' || state_code || '|' || cast(reporting_month as {{ str }}),
        null,
        opening_unearned_premium + net_written_premium - earned_premium,
        closing_unearned_premium,
        0,
        'Opening UPR + net written - earned vs independently computed closing UPR',
        null
    from {{ ref('mart_unearned_premium') }}

    union all

    select
        'REC004',
        'REC004',
        'BILLED_EQUALS_WRITTEN_FOR_COMPLETED_TERM',
        {{ month_start('expiration_date') }},
        'BIL',
        policy_term_id,
        billing_account_id,
        policy_term_id,
        null,
        net_written_premium,
        billed_amount,
        0,
        'Net written premium vs billed premium for a term whose billing is complete',
        null
    from {{ ref('mart_billing_reconciliation') }}
    where reconciliation_status in ('RECONCILED', 'VARIANCE', 'OVER_BILLED')

    union all

    select
        'CONTROL',
        'DQ020',
        'CONTROL_TOTAL_' || control_category,
        accounting_period,
        control_source,
        null,
        null,
        product_code || '|' || reporting_entity || '|' || control_category,
        source_record_id,
        control_amount,
        warehouse_amount,
        explained_variance_amount,
        'Independent ' || control_category || ' control vs warehouse total',
        control_status
    from {{ ref('int_accounting_period_controls') }}

    union all

    select
        'COMMISSION',
        case reconciliation_status
            when 'RATE_MISMATCH' then 'DQ014'
            when 'AMOUNT_MISMATCH' then 'DQ015'
            when 'MISSING_COMMISSION' then 'DQ016'
            when 'ORPHANED_COMMISSION' then 'DQ018'
            when 'BASIS_MISMATCH' then 'DQ027'
            else 'DQ015'
        end,
        'COMMISSION_EXPECTED_VS_RECORDED',
        accounting_period,
        'CMS',
        policy_term_id,
        null,
        policy_transaction_id,
        commission_source_record_id,
        expected_commission_amount,
        recorded_commission_amount,
        0,
        'Expected commission from scheduled rate vs recorded commission',
        null
    from {{ ref('int_commission_reconciliation') }}
    where reconciliation_status <> 'RELATED_TRANSACTION_QUARANTINED'
)

select
    {{ surrogate_key(['check_family', 'reconciliation_type', 'accounting_period', 'business_key']) }} as check_id,
    checks.*,
    actual_amount - expected_amount as variance_amount,
    actual_amount - expected_amount - explained_variance_amount as unexplained_variance_amount,
    cast({{ tol }} as decimal(18, 2)) as tolerance_amount,
    case
        when precomputed_status is not null then precomputed_status
        when abs(actual_amount - expected_amount) <= {{ tol }} then 'PASS'
        when abs(actual_amount - expected_amount - explained_variance_amount) <= {{ tol }} then 'EXPLAINED'
        else 'FAIL'
    end as check_status
from checks
