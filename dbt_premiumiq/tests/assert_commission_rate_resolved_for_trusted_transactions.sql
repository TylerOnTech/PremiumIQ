-- Every trusted transaction resolves exactly one historical commission rate.
select transaction_id
from {{ ref('int_commission_expected') }}
where expected_commission_rate is null
    or expected_commission_amount is null
