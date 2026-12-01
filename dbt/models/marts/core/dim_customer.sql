select distinct customer,
       case when customer like 'ARG%' then 'ARG' else 'OEM' end  as channel,
       case when customer like 'ARG%' then 45 else 60 end        as payment_terms_days
from {{ ref('stg_barcode__shipments') }}
