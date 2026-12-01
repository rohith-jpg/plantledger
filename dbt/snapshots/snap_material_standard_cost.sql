{% snapshot snap_material_standard_cost %}
{{ config(target_schema='snapshots', unique_key='material', strategy='check',
          check_cols=['std_cost', 'lead_time_days', 'order_cost']) }}
-- SCD Type 2 history of material standards: when finance re-sets a standard cost, the old one is kept.
select material, unit, std_cost, lead_time_days, order_cost, holding_rate
from {{ ref('stg_erp__materials') }}
{% endsnapshot %}
