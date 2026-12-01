-- Incremental loads can append the same PO twice if a batch is replayed: keep the latest load.
with ranked as (
    select *, row_number() over (partition by po_id order by _loaded_at desc) as rn
    from {{ source('raw', 'erp_purchase_orders') }}
)
select po_id, material, cast(receipt_date as date) as receipt_date, cast(qty as {{ dbt.type_float() }}) as qty,
       cast(unit_price as {{ dbt.type_float() }}) as unit_price, contract_type
from ranked where rn = 1
