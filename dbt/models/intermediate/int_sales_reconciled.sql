-- Barcode-level 3-way match: packing scan (shipped) vs ERP invoice line.
select coalesce(sh.barcode, inv.barcode)                    as barcode,
       coalesce(sh.item, inv.item)                          as item,
       coalesce(sh.customer, inv.customer)                  as customer,
       sh.pack_date, sh.ship_date, inv.invoice_id, inv.invoice_date, inv.unit_price,
       case when sh.barcode is not null and inv.barcode is not null then 'Matched'
            when inv.barcode is null then 'Shipped, not invoiced'
            else 'Invoiced, no packing scan' end            as recon_status
from {{ ref('stg_barcode__shipments') }} sh
full outer join {{ ref('stg_erp__invoices') }} inv on inv.barcode = sh.barcode
