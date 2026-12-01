select cast(reading_date as date) as reading_date, machine, cast(shift as integer) as shift,
       cast(furnace_temp_c as {{ dbt.type_float() }}) as furnace_temp_c, cast(quench_pressure_bar as {{ dbt.type_float() }}) as quench_pressure_bar,
       recipe
from {{ source('raw', 'sensor_furnace') }}
