-- Grain: one row per insurance product.
select
    product_code,
    product_name,
    line_of_business,
    allowed_term_months
from {{ ref('insurance_products') }}
