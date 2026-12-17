-- Transactions on terms with invalid coverage intervals must be quarantined.
select transactions.transaction_id
from {{ ref('fct_policy_transactions') }} as transactions
inner join {{ ref('dim_policy_term') }} as terms
    on transactions.policy_term_id = terms.policy_term_id
where not terms.is_valid_term
    and transactions.is_trusted
