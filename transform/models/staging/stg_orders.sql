select
    id as order_id,
    customer,
    amount,
    ordered_at,
    cast(ordered_at as date) as order_date
from {{ source('raw', 'orders') }}
