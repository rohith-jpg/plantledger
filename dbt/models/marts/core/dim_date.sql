with bounds as (
    select min(d) as lo, max(d) as hi from (
        select prod_date as d from {{ ref('stg_mes__production') }}
        union all select ship_date from {{ ref('stg_barcode__shipments') }}
        union all select invoice_date from {{ ref('stg_erp__invoices') }}
        union all select receipt_date from {{ ref('stg_erp__purchase_orders') }}) x
),
spine as (
    {% if target.type == 'postgres' %}
    select cast(generate_series(lo, hi, interval '1 day') as date) as date_day from bounds
    {% else %}
    select cast(unnest(generate_series(lo, hi, interval 1 day)) as date) as date_day from bounds
    {% endif %}
)
select cast(to_char_date as integer) as date_key, date_day,
       extract(year from date_day)    as year,
       extract(quarter from date_day) as quarter,
       extract(month from date_day)   as month_num,
       month,
       extract(isodow from date_day)  as iso_dow,
       extract(isodow from date_day) = 7 as is_sunday
from (
    select date_day,
           {% if target.type == 'postgres' %}to_char(date_day, 'YYYYMMDD'){% else %}strftime(date_day, '%Y%m%d'){% endif %} as to_char_date,
           {% if target.type == 'postgres' %}to_char(date_day, 'YYYY-MM'){% else %}strftime(date_day, '%Y-%m'){% endif %} as month
    from spine) s
