select item, material, cast(qty_per as {{ dbt.type_float() }}) as qty_per
from {{ source('raw', 'erp_bom') }}
