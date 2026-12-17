-- Grain: one row per reporting perspective x reporting month x product x state.
--
-- Written premium components (signed; no reinsurance is modeled, so "net" means
-- net of negative adjustments, not net of reinsurance):
--   gross_positive_written_premium  = sum of positive trusted transactions
--   negative_written_adjustments    = sum of negative trusted transactions
--   net_written_premium             = gross positive + negative adjustments
-- ACCOUNTING_AS_OF uses each transaction's accounting period; EFFECTIVE_DATE uses
-- its effective month. Earned and unearned come from fct_monthly_earned_premium.

with transactions as (
    select
        'ACCOUNTING_AS_OF' as reporting_perspective,
        accounting_period as reporting_month,
        product_code,
        state_code,
        transaction_type,
        written_premium_amount
    from {{ ref('fct_policy_transactions') }}
    where is_trusted

    union all

    select
        'EFFECTIVE_DATE',
        effective_month,
        product_code,
        state_code,
        transaction_type,
        written_premium_amount
    from {{ ref('fct_policy_transactions') }}
    where is_trusted
),

written as (
    select
        reporting_perspective,
        reporting_month,
        product_code,
        state_code,
        sum(case when written_premium_amount > 0 then written_premium_amount else 0 end)
            as gross_positive_written_premium,
        sum(case when written_premium_amount < 0 then written_premium_amount else 0 end)
            as negative_written_adjustments,
        sum(written_premium_amount) as net_written_premium,
        sum(case when transaction_type = 'NEW_BUSINESS' then written_premium_amount else 0 end)
            as new_business_written_premium,
        sum(case when transaction_type = 'RENEWAL' then written_premium_amount else 0 end)
            as renewal_written_premium,
        sum(case when transaction_type in ('ENDORSEMENT', 'REVERSAL') then written_premium_amount else 0 end)
            as endorsement_premium_adjustments,
        sum(case when transaction_type = 'CANCELLATION' then written_premium_amount else 0 end)
            as cancellation_return_premium,
        sum(case when transaction_type = 'REINSTATEMENT' then written_premium_amount else 0 end)
            as reinstatement_written_premium,
        count(*) as transaction_count
    from transactions
    where reporting_month <= {{ month_start(as_of_date()) }}
    group by reporting_perspective, reporting_month, product_code, state_code
),

recognition as (
    select
        'ACCOUNTING_AS_OF' as reporting_perspective,
        reporting_month,
        product_code,
        state_code,
        sum(earned_premium_as_of) as earned_premium,
        sum(unearned_premium_as_of) as unearned_premium_reserve
    from {{ ref('fct_monthly_earned_premium') }}
    group by reporting_month, product_code, state_code

    union all

    select
        'EFFECTIVE_DATE',
        reporting_month,
        product_code,
        state_code,
        sum(earned_premium_effective),
        sum(unearned_premium_effective)
    from {{ ref('fct_monthly_earned_premium') }}
    group by reporting_month, product_code, state_code
)

select
    {{ surrogate_key([
        'coalesce(written.reporting_perspective, recognition.reporting_perspective)',
        'coalesce(written.reporting_month, recognition.reporting_month)',
        'coalesce(written.product_code, recognition.product_code)',
        'coalesce(written.state_code, recognition.state_code)'
    ]) }} as premium_monthly_id,
    coalesce(written.reporting_perspective, recognition.reporting_perspective) as reporting_perspective,
    coalesce(written.reporting_month, recognition.reporting_month) as reporting_month,
    coalesce(written.product_code, recognition.product_code) as product_code,
    coalesce(written.state_code, recognition.state_code) as state_code,
    coalesce(written.gross_positive_written_premium, 0) as gross_positive_written_premium,
    coalesce(written.negative_written_adjustments, 0) as negative_written_adjustments,
    coalesce(written.net_written_premium, 0) as net_written_premium,
    coalesce(written.new_business_written_premium, 0) as new_business_written_premium,
    coalesce(written.renewal_written_premium, 0) as renewal_written_premium,
    coalesce(written.endorsement_premium_adjustments, 0) as endorsement_premium_adjustments,
    coalesce(written.cancellation_return_premium, 0) as cancellation_return_premium,
    coalesce(written.reinstatement_written_premium, 0) as reinstatement_written_premium,
    coalesce(written.transaction_count, 0) as transaction_count,
    coalesce(recognition.earned_premium, 0) as earned_premium,
    coalesce(recognition.unearned_premium_reserve, 0) as unearned_premium_reserve
from written
full outer join recognition
    on written.reporting_perspective = recognition.reporting_perspective
        and written.reporting_month = recognition.reporting_month
        and written.product_code = recognition.product_code
        and written.state_code = recognition.state_code
