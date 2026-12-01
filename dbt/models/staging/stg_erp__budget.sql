select month, account, cast(amount as {{ dbt.type_float() }}) as amount
from {{ source('raw', 'erp_budget') }}
