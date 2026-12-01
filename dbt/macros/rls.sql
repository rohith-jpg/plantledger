{#
  Row-level security (PostgreSQL). BI tools connect as role `bi_reader` and set the viewer's identity:
      set app.user_email = 'arg.sales@plantledger.example';
  Policies look the user up in marts.dim_user_access, so entitlements are data (a seed), not code.
  On DuckDB (no RLS support) these macros are no-ops; the Streamlit app applies the same entitlement
  table through app/security.py.
#}
{% macro create_bi_role() %}
  {% if target.type == 'postgres' %}
    do $$ begin
      if not exists (select from pg_roles where rolname = 'bi_reader') then create role bi_reader nologin; end if;
    end $$;
  {% endif %}
{% endmacro %}

{% macro grant_bi_reader() %}
  {% if target.type == 'postgres' %}
    grant usage on schema {{ this.schema }} to bi_reader;
    grant select on {{ this }} to bi_reader;
  {% endif %}
{% endmacro %}

{% macro apply_rls(column, entitlement_column) %}
  {% if target.type == 'postgres' %}
    alter table {{ this }} enable row level security;
    drop policy if exists rls_{{ this.name }} on {{ this }};
    create policy rls_{{ this.name }} on {{ this }} for select to bi_reader using (
      exists (select 1 from {{ ref('dim_user_access') }} u
              where u.user_email = current_setting('app.user_email', true)
                and (u.{{ entitlement_column }} = 'ALL' or u.{{ entitlement_column }} = {{ column }})));
  {% endif %}
{% endmacro %}
