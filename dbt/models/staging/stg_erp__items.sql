select item, description, market as channel, cast(price as {{ dbt.type_float() }}) as list_price,
       cast(std_labor_hr as {{ dbt.type_float() }}) as std_labor_hr, cast(furnace_min as {{ dbt.type_float() }}) as std_furnace_min
from {{ source('raw', 'erp_items') }}
