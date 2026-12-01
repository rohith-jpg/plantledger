select p.po_id, p.material, p.receipt_date,
       {% if target.type == 'postgres' %}to_char(p.receipt_date, 'YYYY-MM'){% else %}strftime(p.receipt_date, '%Y-%m'){% endif %} as month,
       p.qty, p.unit_price, m.std_cost, p.contract_type,
       p.qty * p.unit_price                         as spend,
       (p.unit_price - m.std_cost) * p.qty          as price_variance
from {{ ref('stg_erp__purchase_orders') }} p
join {{ ref('stg_erp__materials') }} m using (material)
