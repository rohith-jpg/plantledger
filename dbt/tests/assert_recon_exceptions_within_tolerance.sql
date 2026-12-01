-- Fail the build if more than 0.1% of barcodes are unreconciled (a real billing problem).
select count(*) as exceptions
from {{ ref('fct_sales') }}
having sum(case when recon_status <> 'Matched' then 1 else 0 end) * 1.0 / count(*) > 0.001
