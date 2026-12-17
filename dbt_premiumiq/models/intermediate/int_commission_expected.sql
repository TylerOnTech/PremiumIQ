-- Grain: one row per trusted policy transaction.
-- Expected commission = round(signed written premium * rate, 2), where the rate
-- is the schedule rate for the product and business type (new business vs
-- renewal term) in force on the TERM EFFECTIVE DATE. Rates are never taken from
-- the current schedule, so a rate change does not restate history.
-- Cancellations produce negative expected commissions (chargebacks).

with transactions as (
    select
        transaction_id,
        policy_term_id,
        policy_id,
        agency_id,
        product_code,
        state_code,
        term_number,
        term_effective_date,
        transaction_type,
        accounting_period,
        accounting_posting_date,
        processed_date,
        written_premium_amount
    from {{ ref('fct_policy_transactions') }}
    where is_trusted
),

rates as (
    select
        product_code,
        business_type,
        effective_from,
        effective_to,
        commission_rate
    from {{ ref('commission_rate_schedule') }}
)

select
    transactions.transaction_id,
    transactions.policy_term_id,
    transactions.policy_id,
    transactions.agency_id,
    transactions.product_code,
    transactions.state_code,
    transactions.transaction_type,
    transactions.accounting_period,
    -- The commission system books on the later of posting and processing date.
    {{ month_start('greatest(transactions.accounting_posting_date, transactions.processed_date)') }}
        as expected_posting_month,
    case when transactions.term_number = 1 then 'NEW_BUSINESS' else 'RENEWAL' end as business_type,
    transactions.term_effective_date as rate_lookup_date,
    transactions.written_premium_amount as expected_basis_amount,
    rates.commission_rate as expected_commission_rate,
    cast(round(transactions.written_premium_amount * rates.commission_rate, 2) as decimal(18, 2))
        as expected_commission_amount,
    case transactions.transaction_type
        when 'NEW_BUSINESS' then 'NEW_BUSINESS_COMMISSION'
        when 'RENEWAL' then 'RENEWAL_COMMISSION'
        when 'ENDORSEMENT' then 'ENDORSEMENT_ADJUSTMENT'
        when 'CANCELLATION' then 'CANCELLATION_CHARGEBACK'
        when 'REINSTATEMENT' then 'REINSTATEMENT_COMMISSION'
        when 'REVERSAL' then 'REVERSAL_ADJUSTMENT'
    end as expected_commission_type
from transactions
left join rates
    on transactions.product_code = rates.product_code
        and rates.business_type = case when transactions.term_number = 1 then 'NEW_BUSINESS' else 'RENEWAL' end
        and transactions.term_effective_date >= rates.effective_from
        and transactions.term_effective_date < rates.effective_to
