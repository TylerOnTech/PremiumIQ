-- Opening UPR + net written - earned must equal closing UPR in every cell.
select *
from {{ ref('mart_unearned_premium') }}
where abs(rollforward_variance) > {{ var('reconciliation_tolerance') }}
