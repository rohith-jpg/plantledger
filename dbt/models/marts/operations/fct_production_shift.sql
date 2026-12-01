{{ config(post_hook=["{{ grant_bi_reader() }}", "{{ apply_rls('machine', 'allowed_machine') }}"]) }}
select {% if target.type == 'postgres' %}cast(to_char(prod_date, 'YYYYMMDD') as integer){% else %}cast(strftime(prod_date, '%Y%m%d') as integer){% endif %} as date_key,
       prod_date, {% if target.type == 'postgres' %}to_char(prod_date, 'YYYY-MM'){% else %}strftime(prod_date, '%Y-%m'){% endif %} as month,
       machine, shift, recipe, crew_spc_trained,
       planned_min, downtime_min, run_min, ideal_output_min, total_count, good_count, scrap_count,
       furnace_temp_c, quench_pressure_bar, labor_hours, labor_rate, overtime_hours, labor_cost,
       {{ safe_divide('run_min', 'planned_min') }}            as availability,
       {{ safe_divide('ideal_output_min', 'run_min') }}       as performance,
       {{ safe_divide('good_count', 'total_count') }}         as quality,
       {{ oee('run_min', 'planned_min', 'ideal_output_min', 'good_count', 'total_count') }} as oee,
       {{ safe_divide('scrap_count', 'total_count') }}        as scrap_rate
from {{ ref('int_production_shift') }}
