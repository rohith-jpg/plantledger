select material, unit, cast(std_cost as {{ dbt.type_float() }}) as std_cost, cast(lead_time_days as integer) as lead_time_days,
       cast(order_cost as {{ dbt.type_float() }}) as order_cost, cast(holding_rate as {{ dbt.type_float() }}) as holding_rate
from {{ source('raw', 'erp_materials') }}
