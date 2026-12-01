with ranked as (
    select *, row_number() over (partition by work_date, machine, shift order by _loaded_at desc) as rn
    from {{ source('raw', 'erp_labor') }}
)
select cast(work_date as date) as work_date, machine, cast(shift as integer) as shift,
       cast(hours as {{ dbt.type_float() }}) as labor_hours, cast(rate as {{ dbt.type_float() }}) as labor_rate,
       cast(overtime_hours as {{ dbt.type_float() }}) as overtime_hours, cast(crew_spc_trained as integer) = 1 as crew_spc_trained
from ranked where rn = 1
