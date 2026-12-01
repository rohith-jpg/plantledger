select month, material, cast(qty_standard as {{ dbt.type_float() }}) as qty_standard, cast(qty_issued as {{ dbt.type_float() }}) as qty_issued
from {{ source('raw', 'erp_material_issues') }}
