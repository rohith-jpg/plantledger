{# Safe ratio: returns null instead of failing on divide-by-zero. #}
{% macro safe_divide(num, den) -%}
    ({{ num }}) * 1.0 / nullif(({{ den }}), 0)
{%- endmacro %}

{# OEE components from totals so monthly OEE is not an average of shift ratios. #}
{% macro oee(run_min, planned_min, ideal_output_min, good, total) -%}
    {{ safe_divide(run_min, planned_min) }} * {{ safe_divide(ideal_output_min, run_min) }} * {{ safe_divide(good, total) }}
{%- endmacro %}
