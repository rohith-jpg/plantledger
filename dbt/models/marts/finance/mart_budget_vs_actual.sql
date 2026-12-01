-- Monthly budget vs actual by P&L account, with variance and variance %.
with actual as (
    select month, 'Units' as account, count(*) * 1.0 as amount from {{ ref('fct_sales') }} where ship_date is not null group by month
    union all
    select month, 'Revenue', sum(unit_price) from {{ ref('fct_sales') }} where recon_status = 'Matched' group by month
    union all
    select month, 'Material', sum(spend) from {{ ref('fct_purchases') }} group by month
    union all
    select month, 'Labor', sum(labor_cost) from {{ ref('fct_production_shift') }} group by month
    union all
    select month, 'Overhead', sum(run_min) / 60.0 * {{ var('overhead_per_furnace_hr', 310) }}
    from {{ ref('fct_production_shift') }} group by month
)
select b.month, b.account, b.amount as budget, a.amount as actual,
       a.amount - b.amount as variance,
       {{ safe_divide('a.amount - b.amount', 'b.amount') }} as variance_pct,
       case when b.account in ('Units', 'Revenue') then a.amount >= b.amount
            else a.amount <= b.amount end as favorable
from {{ ref('stg_erp__budget') }} b
left join actual a on a.month = b.month and a.account = b.account
