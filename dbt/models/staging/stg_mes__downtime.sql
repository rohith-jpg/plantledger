select cast(event_date as date) as event_date, machine, cast(shift as integer) as shift, reason,
       cast(minutes as {{ dbt.type_float() }}) as downtime_min
from {{ source('raw', 'mes_downtime') }}
