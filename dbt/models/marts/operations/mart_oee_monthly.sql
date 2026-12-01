-- Monthly OEE by machine, built from summed minutes/counts, with MoM change and rank.
with m as (
    select month, machine,
           sum(planned_min) as planned_min, sum(run_min) as run_min, sum(ideal_output_min) as ideal_output_min,
           sum(good_count) as good_count, sum(total_count) as total_count, sum(scrap_count) as scrap_count
    from {{ ref('fct_production_shift') }}
    group by month, machine
)
select month, machine,
       {{ safe_divide('run_min', 'planned_min') }}      as availability,
       {{ safe_divide('ideal_output_min', 'run_min') }} as performance,
       {{ safe_divide('good_count', 'total_count') }}   as quality,
       {{ oee('run_min', 'planned_min', 'ideal_output_min', 'good_count', 'total_count') }} as oee,
       {{ oee('run_min', 'planned_min', 'ideal_output_min', 'good_count', 'total_count') }}
         - lag({{ oee('run_min', 'planned_min', 'ideal_output_min', 'good_count', 'total_count') }})
           over (partition by machine order by month) as oee_mom_change,
       good_count, scrap_count, total_count
from m
