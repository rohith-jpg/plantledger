select cast(prod_date as date) as prod_date, machine, cast(shift as integer) as shift,
       cast(planned_min as {{ dbt.type_float() }}) as planned_min, cast(downtime_min as {{ dbt.type_float() }}) as downtime_min,
       cast(run_min as {{ dbt.type_float() }}) as run_min, cast(ideal_cycle_s as {{ dbt.type_float() }}) as ideal_cycle_s,
       cast(total_count as integer) as total_count, cast(good_count as integer) as good_count,
       cast(scrap_count as integer) as scrap_count
from {{ source('raw', 'mes_production') }}
