-- Every exception must map to a rule in dq_rule_catalog with a severity.
select
    exception_id,
    rule_id
from {{ ref('mart_financial_quality_exceptions') }}
where rule_name is null or severity is null
