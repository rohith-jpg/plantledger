-- Item master with standard cost roll-up from the BOM (standard material + labor per unit).
with mat as (
    select b.item, sum(b.qty_per * m.std_cost) as std_material_cost
    from {{ ref('stg_erp__bom') }} b join {{ ref('stg_erp__materials') }} m using (material)
    group by b.item
)
select i.item, i.description, i.channel, i.list_price, i.std_labor_hr, i.std_furnace_min,
       mat.std_material_cost,
       i.std_labor_hr * {{ var('std_labor_rate', 25.50) }}                        as std_labor_cost,
       i.std_furnace_min / 60.0 * {{ var('overhead_per_furnace_hr', 310) }}       as std_overhead_cost,
       mat.std_material_cost + i.std_labor_hr * {{ var('std_labor_rate', 25.50) }}
         + i.std_furnace_min / 60.0 * {{ var('overhead_per_furnace_hr', 310) }}   as std_unit_cost
from {{ ref('stg_erp__items') }} i
join mat using (item)
