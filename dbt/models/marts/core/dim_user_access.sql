-- RLS entitlements, exposed to the BI layer (Power BI roles / LookML access_filter / Postgres policies).
select * from {{ ref('user_access') }}
