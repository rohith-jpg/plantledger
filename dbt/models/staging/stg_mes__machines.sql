select machine, description, cast(age_years as integer) as age_years, cast(ideal_cycle_s as {{ dbt.type_float() }}) as ideal_cycle_s
from {{ source('raw', 'mes_machines') }}
