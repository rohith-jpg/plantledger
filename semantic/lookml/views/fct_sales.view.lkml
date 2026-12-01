view: fct_sales {
  sql_table_name: marts.fct_sales ;;

  dimension: barcode { primary_key: yes  type: string  sql: ${TABLE}.barcode ;; }
  dimension: item { type: string  sql: ${TABLE}.item ;; }
  dimension: customer { type: string  sql: ${TABLE}.customer ;; }
  dimension: invoice_id { type: string  sql: ${TABLE}.invoice_id ;; }
  dimension: recon_status { type: string  sql: ${TABLE}.recon_status ;; }
  dimension: is_matched { type: yesno  sql: ${TABLE}.recon_status = 'Matched' ;; }
  dimension_group: ship {
    type: time
    timeframes: [date, week, month, quarter, year]
    datatype: date
    sql: ${TABLE}.ship_date ;;
  }
  dimension: unit_price { type: number  hidden: yes  sql: ${TABLE}.unit_price ;; }
  dimension: std_unit_cost { type: number  hidden: yes  sql: ${TABLE}.std_unit_cost ;; }

  measure: units_shipped {
    type: count
    filters: [ship_date: "-NULL"]
  }
  measure: revenue {
    type: sum
    sql: ${unit_price} ;;
    filters: [is_matched: "yes"]
    value_format_name: usd_0
  }
  measure: std_cogs {
    type: sum
    sql: ${std_unit_cost} ;;
    filters: [is_matched: "yes"]
    value_format_name: usd_0
    required_access_grants: [can_see_margin]
  }
  measure: gross_margin {
    type: number
    sql: ${revenue} - ${std_cogs} ;;
    value_format_name: usd_0
    required_access_grants: [can_see_margin]
  }
  measure: gross_margin_pct {
    type: number
    sql: 1.0 * ${gross_margin} / NULLIF(${revenue}, 0) ;;
    value_format_name: percent_1
    required_access_grants: [can_see_margin]
  }
  measure: avg_selling_price {
    type: number
    sql: 1.0 * ${revenue} / NULLIF(${units_shipped}, 0) ;;
    value_format_name: usd
  }
  measure: unreconciled_lites {
    type: count
    filters: [is_matched: "no"]
  }
}
