-- Failed, pending or invalid-status payments must not be recognized as cash.
select
    payment_id,
    payment_status,
    recognized_cash_amount
from {{ ref('fct_payments') }}
where recognized_cash_amount <> 0
    and (payment_status <> 'SETTLED' or is_invalid_status)
