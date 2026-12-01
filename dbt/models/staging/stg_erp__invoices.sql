with ranked as (
    select *, row_number() over (partition by barcode, invoice_id order by _loaded_at desc) as rn
    from {{ source('raw', 'erp_invoices') }}
)
select barcode, invoice_id, item, customer, cast(ship_date as date) as invoice_date,
       cast(unit_price as {{ dbt.type_float() }}) as unit_price
from ranked where rn = 1
