-- One row per machine-shift: MES counts + furnace historian + crew labor, joined on the shift grain.
select p.prod_date, p.machine, p.shift,
       p.planned_min, p.downtime_min, p.run_min, p.ideal_cycle_s,
       p.total_count, p.good_count, p.scrap_count,
       p.total_count * p.ideal_cycle_s / 60.0              as ideal_output_min,
       s.furnace_temp_c, s.quench_pressure_bar, s.recipe,
       l.labor_hours, l.labor_rate, l.overtime_hours, l.crew_spc_trained,
       l.labor_hours * l.labor_rate                         as labor_cost
from {{ ref('stg_mes__production') }} p
left join {{ ref('stg_sensor__furnace') }} s
       on s.reading_date = p.prod_date and s.machine = p.machine and s.shift = p.shift
left join {{ ref('stg_erp__labor') }} l
       on l.work_date = p.prod_date and l.machine = p.machine and l.shift = p.shift
