select {% if target.type == 'postgres' %}to_char(event_date, 'YYYY-MM'){% else %}strftime(event_date, '%Y-%m'){% endif %} as month,
       event_date, machine, shift, reason, downtime_min
from {{ ref('stg_mes__downtime') }}
