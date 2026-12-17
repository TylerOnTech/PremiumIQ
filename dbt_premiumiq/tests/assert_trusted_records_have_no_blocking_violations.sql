-- Trusted policy transactions must not carry any blocking rule violation.
select
    exceptions.rule_id,
    exceptions.business_key
from {{ ref('mart_financial_quality_exceptions') }} as exceptions
inner join {{ ref('fct_policy_transactions') }} as transactions
    on exceptions.source_record_id = transactions.source_record_id
where exceptions.blocks_trusted_reporting
    and transactions.is_trusted
