-- MES data integrity: good + scrap can never exceed total produced.
select * from {{ ref('fct_production_shift') }} where good_count + scrap_count > total_count
