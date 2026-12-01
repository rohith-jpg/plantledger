select barcode, item, customer, cast(pack_date as date) as pack_date, cast(ship_date as date) as ship_date
from {{ source('raw', 'inv_shipments') }}
