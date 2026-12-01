view: dim_item {
  sql_table_name: marts.dim_item ;;
  dimension: item { primary_key: yes  type: string  sql: ${TABLE}.item ;; }
  dimension: description { type: string  sql: ${TABLE}.description ;; }
  dimension: channel { type: string  sql: ${TABLE}.channel ;; }
  dimension: list_price { type: number  sql: ${TABLE}.list_price ;;  value_format_name: usd }
  dimension: std_unit_cost { type: number  sql: ${TABLE}.std_unit_cost ;;  value_format_name: usd  required_access_grants: [can_see_margin] }
}

view: dim_customer {
  sql_table_name: marts.dim_customer ;;
  dimension: customer { primary_key: yes  type: string  sql: ${TABLE}.customer ;; }
  dimension: channel { type: string  sql: ${TABLE}.channel ;; }
  dimension: payment_terms_days { type: number  sql: ${TABLE}.payment_terms_days ;; }
}

view: dim_machine {
  sql_table_name: marts.dim_machine ;;
  dimension: machine { primary_key: yes  type: string  sql: ${TABLE}.machine ;; }
  dimension: description { type: string  sql: ${TABLE}.description ;; }
  dimension: age_years { type: number  sql: ${TABLE}.age_years ;; }
}

view: dim_date {
  sql_table_name: marts.dim_date ;;
  dimension: date_key { primary_key: yes  type: number  sql: ${TABLE}.date_key ;; }
  dimension: date_day { type: date  sql: ${TABLE}.date_day ;; }
  dimension: month { type: string  sql: ${TABLE}.month ;; }
  dimension: quarter { type: number  sql: ${TABLE}.quarter ;; }
  dimension: is_sunday { type: yesno  sql: ${TABLE}.is_sunday ;; }
}
