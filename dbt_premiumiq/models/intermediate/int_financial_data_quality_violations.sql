-- Grain: one row per (rule_id, source record) violation.
-- Record-level data quality and financial integrity rules. Rule metadata
-- (name, category, severity, whether it blocks trusted reporting, recommended
-- action) lives in the dq_rule_catalog seed. Each rule reads the warehouse
-- models only; the synthetic defect manifest is never an input.

{% set str = dbt.type_string() %}

with transactions as (
    select * from {{ ref('int_policy_transactions_validated') }}
),

terms as (
    select * from {{ ref('int_policy_terms_validated') }}
),

reversals as (
    select * from {{ ref('int_policy_transaction_reversals') }}
),

event_checks as (
    select * from {{ ref('int_coverage_event_checks') }}
),

first_transactions as (
    select * from transactions
    where delivery_sequence = 1
),

violations as (

    -- DQ001 duplicate policy transaction deliveries (every delivery after the first)
    select
        'DQ001' as rule_id,
        'raw_policy_transactions' as source_table,
        source_record_id,
        transaction_id as business_key,
        policy_id,
        policy_term_id,
        cast(null as {{ str }}) as billing_account_id,
        agency_id,
        accounting_period,
        'transaction_id ' || transaction_id || ' delivered ' || cast(delivery_sequence as {{ str }}) || ' times'
            as observed_value,
        'transaction_id unique across deliveries' as expected_condition,
        cast(null as decimal(18, 2)) as expected_amount,
        written_premium_amount as actual_amount,
        written_premium_amount as financial_impact,
        batch_id
    from transactions
    where delivery_sequence > 1

    union all
    -- DQ003 missing or mismatched policy reference
    select
        'DQ003',
        'raw_policy_transactions',
        source_record_id,
        transaction_id,
        policy_id,
        policy_term_id,
        null,
        agency_id,
        accounting_period,
        'policy_id = ' || coalesce(policy_id, 'NULL'),
        'policy_id present, known and equal to the term''s policy',
        null,
        written_premium_amount,
        written_premium_amount,
        batch_id
    from first_transactions
    where quarantine_reason = 'INVALID_POLICY_REFERENCE'

    union all
    -- DQ004 unknown policy term
    select
        'DQ004',
        'raw_policy_transactions',
        source_record_id,
        transaction_id,
        policy_id,
        policy_term_id,
        null,
        agency_id,
        accounting_period,
        'policy_term_id = ' || coalesce(policy_term_id, 'NULL'),
        'policy_term_id exists in raw_policy_terms',
        null,
        written_premium_amount,
        written_premium_amount,
        batch_id
    from first_transactions
    where quarantine_reason = 'UNKNOWN_POLICY_TERM'

    union all
    -- DQ005 invalid term effective date
    select
        'DQ005',
        'raw_policy_terms',
        source_record_id,
        policy_term_id,
        policy_id,
        policy_term_id,
        billing_account_id,
        agency_id,
        {{ month_start('effective_date') }},
        'effective_date = ' || coalesce(cast(effective_date as {{ str }}), 'NULL'),
        'effective_date >= policy issue date and contiguous with the prior term',
        null,
        original_term_premium,
        original_term_premium,
        batch_id
    from terms
    where is_invalid_effective_date and not is_invalid_term_period

    union all
    -- DQ006 expiration on or before effective date
    select
        'DQ006',
        'raw_policy_terms',
        source_record_id,
        policy_term_id,
        policy_id,
        policy_term_id,
        billing_account_id,
        agency_id,
        {{ month_start('effective_date') }},
        'effective ' || coalesce(cast(effective_date as {{ str }}), 'NULL')
        || ', expiration ' || coalesce(cast(expiration_date as {{ str }}), 'NULL'),
        'expiration_date > effective_date',
        null,
        original_term_premium,
        original_term_premium,
        batch_id
    from terms
    where is_invalid_term_period

    union all
    -- DQ007 transaction effective date outside the policy term
    select
        'DQ007',
        'raw_policy_transactions',
        source_record_id,
        transaction_id,
        policy_id,
        policy_term_id,
        null,
        agency_id,
        accounting_period,
        transaction_type || ' effective ' || cast(transaction_effective_date as {{ str }})
        || ', term [' || cast(term_effective_date as {{ str }}) || ', '
        || cast(term_expiration_date as {{ str }}) || ')',
        'effective date within [term effective, term expiration)',
        null,
        written_premium_amount,
        written_premium_amount,
        batch_id
    from first_transactions
    where quarantine_reason = 'EFFECTIVE_DATE_OUTSIDE_TERM'

    union all
    -- DQ008 cancellation return premium inconsistent with pro-rata calculation
    -- DQ024 reinstatement premium inconsistent with cancellation
    select
        case when event_checks.transaction_type = 'CANCELLATION' then 'DQ008' else 'DQ024' end,
        'raw_policy_transactions',
        first_transactions.source_record_id,
        first_transactions.transaction_id,
        first_transactions.policy_id,
        first_transactions.policy_term_id,
        null,
        first_transactions.agency_id,
        first_transactions.accounting_period,
        'booked ' || cast(event_checks.booked_amount as {{ str }}) || ' effective '
        || cast(event_checks.event_date as {{ str }}),
        'booked premium equals pro-rata premium for the effective date',
        event_checks.expected_amount,
        event_checks.booked_amount,
        event_checks.variance_amount,
        first_transactions.batch_id
    from event_checks
    inner join first_transactions
        on event_checks.transaction_id = first_transactions.transaction_id
    where event_checks.is_premium_mismatch
        or event_checks.is_reinstatement_without_cancellation
        or event_checks.is_multiple_cancellation

    union all
    -- DQ009 reversal without a valid reference
    select
        'DQ009',
        'raw_policy_transactions',
        source_record_id,
        transaction_id,
        policy_id,
        policy_term_id,
        null,
        agency_id,
        accounting_period,
        'reversal_of_transaction_id = ' || coalesce(reversal_of_transaction_id, 'NULL'),
        'reversal references an existing transaction',
        null,
        written_premium_amount,
        written_premium_amount,
        batch_id
    from first_transactions
    where quarantine_reason = 'REVERSAL_REFERENCE_INVALID'

    union all
    -- DQ010 reversal amount does not offset the original
    select
        'DQ010',
        'raw_policy_transactions',
        first_transactions.source_record_id,
        first_transactions.transaction_id,
        first_transactions.policy_id,
        first_transactions.policy_term_id,
        null,
        first_transactions.agency_id,
        first_transactions.accounting_period,
        'reversal ' || coalesce(cast(reversals.reversal_amount as {{ str }}), 'NULL') || ' vs original '
        || coalesce(cast(reversals.original_amount as {{ str }}), 'NULL'),
        'reversal amount = -original amount, same term and effective date, reversed once',
        -reversals.original_amount,
        reversals.reversal_amount,
        reversals.reversal_amount + reversals.original_amount,
        first_transactions.batch_id
    from first_transactions
    inner join reversals
        on first_transactions.transaction_id = reversals.reversal_transaction_id
    where first_transactions.quarantine_reason = 'REVERSAL_AMOUNT_INVALID'

    union all
    -- DQ021 invalid written premium amount
    select
        'DQ021',
        'raw_policy_transactions',
        source_record_id,
        transaction_id,
        policy_id,
        policy_term_id,
        null,
        agency_id,
        accounting_period,
        'written_premium_amount = ' || coalesce(cast(written_premium_amount as {{ str }}), 'NULL'),
        'amount present and |amount| <= {{ var("max_plausible_premium") }}',
        null,
        written_premium_amount,
        null,
        batch_id
    from first_transactions
    where quarantine_reason = 'INVALID_AMOUNT'

    union all
    -- DQ022 classification inconsistent with sign or term
    select
        'DQ022',
        'raw_policy_transactions',
        source_record_id,
        transaction_id,
        policy_id,
        policy_term_id,
        null,
        agency_id,
        accounting_period,
        coalesce(transaction_type, 'NULL') || ' on term ' || coalesce(cast(term_number as {{ str }}), '?')
        || ' amount ' || cast(written_premium_amount as {{ str }}),
        'type valid; NEW_BUSINESS only on term 1; RENEWAL only on later terms; sign matches type',
        null,
        written_premium_amount,
        written_premium_amount,
        batch_id
    from first_transactions
    where quarantine_reason = 'INVALID_CLASSIFICATION'

    union all
    -- DQ023 posted to a closed period (legitimate; recognized in the first open period)
    select
        'DQ023',
        'raw_policy_transactions',
        source_record_id,
        transaction_id,
        policy_id,
        policy_term_id,
        null,
        agency_id,
        accounting_period,
        'posting date ' || cast(accounting_posting_date as {{ str }}) || ' processed '
        || cast(processed_date as {{ str }}),
        'posting period open when processed',
        null,
        written_premium_amount,
        null,
        batch_id
    from first_transactions
    where is_posted_to_closed_period

    union all
    -- DQ026 coverage premiums do not sum to the term premium
    select
        'DQ026',
        'raw_policy_terms',
        source_record_id,
        policy_term_id,
        policy_id,
        policy_term_id,
        billing_account_id,
        agency_id,
        {{ month_start('effective_date') }},
        'coverage total ' || coalesce(cast(total_coverage_premium as {{ str }}), 'NULL'),
        'sum(coverage_premium) = original_term_premium',
        original_term_premium,
        total_coverage_premium,
        total_coverage_premium - original_term_premium,
        batch_id
    from terms
    where is_coverage_premium_mismatch

    union all
    -- DQ011 duplicate billing deliveries
    select
        'DQ011',
        'raw_billing_transactions',
        source_record_id,
        billing_transaction_id,
        null,
        policy_term_id,
        billing_account_id,
        null,
        {{ month_start('billing_date') }},
        'billing_transaction_id delivered ' || cast(delivery_sequence as {{ str }}) || ' times',
        'billing_transaction_id unique across deliveries',
        null,
        billing_amount,
        billing_amount,
        batch_id
    from {{ ref('stg_billing_transactions') }}
    where delivery_sequence > 1

    union all
    -- DQ012 billing transaction missing or unknown billing account
    select
        'DQ012',
        'raw_billing_transactions',
        source_record_id,
        billing_transaction_id,
        policy_id,
        policy_term_id,
        billing_account_id,
        agency_id,
        billing_month,
        'billing_account_id = ' || coalesce(billing_account_id, 'NULL'),
        'billing account exists and matches the policy term',
        null,
        billing_amount,
        billing_amount,
        batch_id
    from {{ ref('fct_billing_transactions') }}
    where quarantine_reason in ('UNKNOWN_BILLING_ACCOUNT', 'ACCOUNT_TERM_MISMATCH')

    union all
    -- DQ002 duplicate payment deliveries
    select
        'DQ002',
        'raw_payments',
        source_record_id,
        payment_id,
        null,
        policy_term_id,
        billing_account_id,
        null,
        posting_month,
        'payment_id delivered ' || cast(delivery_sequence as {{ str }}) || ' times',
        'payment_id unique across deliveries',
        null,
        payment_amount,
        payment_amount,
        batch_id
    from {{ ref('int_payment_reconciliation') }}
    where is_duplicate_delivery

    union all
    -- DQ013 settled payment for an unknown billing account (held as unallocated cash)
    select
        'DQ013',
        'raw_payments',
        source_record_id,
        payment_id,
        null,
        policy_term_id,
        billing_account_id,
        null,
        posting_month,
        'billing_account_id = ' || coalesce(billing_account_id, 'NULL'),
        'payment applies to a known billing account',
        null,
        payment_amount,
        payment_amount,
        batch_id
    from {{ ref('int_payment_reconciliation') }}
    where reconciliation_status = 'UNMATCHED_ACCOUNT'

    union all
    -- DQ019 invalid payment status or type
    select
        'DQ019',
        'raw_payments',
        source_record_id,
        payment_id,
        policy_id,
        policy_term_id,
        billing_account_id,
        agency_id,
        posting_month,
        'status ' || coalesce(payment_status, 'NULL') || ', type ' || coalesce(payment_transaction_type, 'NULL'),
        'status in (SETTLED, PENDING, FAILED); type in (PAYMENT, REVERSAL, REFUND)',
        null,
        payment_amount,
        payment_amount,
        batch_id
    from {{ ref('int_payment_reconciliation') }}
    where reconciliation_status = 'INVALID_STATUS'

    union all
    -- DQ025 payment reversal without a known original payment
    select
        'DQ025',
        'raw_payments',
        source_record_id,
        payment_id,
        policy_id,
        policy_term_id,
        billing_account_id,
        agency_id,
        posting_month,
        'reversal_of_payment_id = ' || coalesce(reversal_of_payment_id, 'NULL'),
        'payment reversal references an existing payment',
        null,
        payment_amount,
        payment_amount,
        batch_id
    from {{ ref('int_payment_reconciliation') }}
    where is_reversal_without_original and delivery_sequence = 1

    union all
    -- DQ017 duplicate commission deliveries
    select
        'DQ017',
        'raw_commission_transactions',
        source_record_id,
        commission_transaction_id,
        null,
        policy_term_id,
        null,
        agency_id,
        {{ month_start('posting_date') }},
        'commission_transaction_id delivered ' || cast(delivery_sequence as {{ str }}) || ' times',
        'commission_transaction_id unique across deliveries',
        null,
        commission_amount,
        commission_amount,
        batch_id
    from {{ ref('stg_commission_transactions') }}
    where delivery_sequence > 1

    union all
    -- DQ014 / DQ015 / DQ016 / DQ018 / DQ027 commission reconciliation exceptions
    select
        case reconciliation.reconciliation_status
            when 'RATE_MISMATCH' then 'DQ014'
            when 'AMOUNT_MISMATCH' then 'DQ015'
            when 'MISSING_COMMISSION' then 'DQ016'
            when 'ORPHANED_COMMISSION' then 'DQ018'
            when 'BASIS_MISMATCH' then 'DQ027'
        end,
        case when reconciliation.reconciliation_status = 'MISSING_COMMISSION'
                then 'raw_policy_transactions'
            else 'raw_commission_transactions'
        end,
        coalesce(reconciliation.commission_source_record_id, first_transactions.source_record_id),
        coalesce(reconciliation.commission_transaction_id, reconciliation.policy_transaction_id),
        reconciliation.policy_id,
        reconciliation.policy_term_id,
        null,
        reconciliation.agency_id,
        reconciliation.accounting_period,
        'recorded ' || cast(reconciliation.recorded_commission_amount as {{ str }})
        || ' at rate ' || coalesce(cast(reconciliation.min_recorded_rate as {{ str }}), 'n/a'),
        'recorded commission = round(written premium x scheduled rate, 2); rate '
        || coalesce(cast(reconciliation.expected_commission_rate as {{ str }}), 'n/a'),
        reconciliation.expected_commission_amount,
        reconciliation.recorded_commission_amount,
        reconciliation.commission_variance_amount,
        first_transactions.batch_id
    from {{ ref('int_commission_reconciliation') }} as reconciliation
    left join first_transactions
        on reconciliation.policy_transaction_id = first_transactions.transaction_id
    where reconciliation.reconciliation_status in (
            'RATE_MISMATCH', 'AMOUNT_MISMATCH', 'MISSING_COMMISSION', 'ORPHANED_COMMISSION', 'BASIS_MISMATCH'
        )
)

select
    {{ surrogate_key(['rule_id', 'source_table', 'source_record_id']) }} as violation_id,
    violations.*
from violations
