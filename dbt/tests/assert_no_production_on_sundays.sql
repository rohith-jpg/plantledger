select f.* from {{ ref('fct_production_shift') }} f
join {{ ref('dim_date') }} d on d.date_key = f.date_key
where d.is_sunday
