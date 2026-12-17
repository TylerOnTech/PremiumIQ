-- Grain: one row per customer. Attributes are synthetic (Faker).
select
    customers.customer_id,
    customers.first_name,
    customers.last_name,
    customers.birth_date,
    customers.postal_code,
    customers.state_code,
    customers.customer_created_date,
    customers.customer_status,
    coalesce(policy_counts.policy_count, 0) as policy_count,
    coalesce(policy_counts.product_count, 0) > 1 as is_bundled
from {{ ref('stg_customers') }} as customers
left join (
    select
        customer_id,
        count(*) as policy_count,
        count(distinct product_code) as product_count
    from {{ ref('stg_policies') }}
    where delivery_sequence = 1
    group by customer_id
) as policy_counts
    on customers.customer_id = policy_counts.customer_id
where customers.delivery_sequence = 1
