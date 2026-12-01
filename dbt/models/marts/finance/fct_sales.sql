{{ config(materialized='incremental', unique_key='barcode', on_schema_change='append_new_columns',
          post_hook=["{{ grant_bi_reader() }}", "{{ apply_rls('channel', 'allowed_channel') }}"]) }}
-- Barcode-grain sales fact. Incremental: only re-processes lites shipped/invoiced after the last load.
select r.barcode, r.item, r.customer, c.channel, r.pack_date, r.ship_date, r.invoice_id, r.invoice_date,
       coalesce(r.ship_date, r.invoice_date)                                as activity_date,
       {% if target.type == 'postgres' %}to_char(coalesce(r.ship_date, r.invoice_date), 'YYYY-MM'){% else %}strftime(coalesce(r.ship_date, r.invoice_date), '%Y-%m'){% endif %} as month,
       r.unit_price, i.list_price, i.std_unit_cost, i.std_material_cost,
       r.unit_price - i.std_unit_cost                                       as std_margin,
       r.recon_status
from {{ ref('int_sales_reconciled') }} r
join {{ ref('dim_item') }} i on i.item = r.item
join {{ ref('dim_customer') }} c on c.customer = r.customer
{% if is_incremental() %}
where coalesce(r.ship_date, r.invoice_date) > (select max(activity_date) from {{ this }})
{% endif %}
