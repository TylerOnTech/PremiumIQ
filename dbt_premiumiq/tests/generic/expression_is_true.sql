{% test expression_is_true(model, expression) %}
-- Fails for every row where the expression is not true.
select *
from {{ model }}
where not ({{ expression }})
{% endtest %}
