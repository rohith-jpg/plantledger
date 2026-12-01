view: fct_production_shift {
  sql_table_name: marts.fct_production_shift ;;

  dimension: pk { primary_key: yes  hidden: yes  sql: ${TABLE}.prod_date || '-' || ${TABLE}.machine || '-' || ${TABLE}.shift ;; }
  dimension: date_key { type: number  hidden: yes  sql: ${TABLE}.date_key ;; }
  dimension_group: prod {
    type: time
    timeframes: [date, week, month, quarter]
    datatype: date
    sql: ${TABLE}.prod_date ;;
  }
  dimension: machine { type: string  sql: ${TABLE}.machine ;; }
  dimension: shift { type: number  sql: ${TABLE}.shift ;; }
  dimension: recipe { type: string  sql: ${TABLE}.recipe ;; }
  dimension: crew_spc_trained { type: yesno  sql: ${TABLE}.crew_spc_trained ;; }

  measure: planned_min { type: sum  sql: ${TABLE}.planned_min ;; }
  measure: run_min { type: sum  sql: ${TABLE}.run_min ;; }
  measure: ideal_output_min { type: sum  hidden: yes  sql: ${TABLE}.ideal_output_min ;; }
  measure: good_count { type: sum  sql: ${TABLE}.good_count ;; }
  measure: total_count { type: sum  sql: ${TABLE}.total_count ;; }
  measure: scrap_count { type: sum  sql: ${TABLE}.scrap_count ;; }

  # OEE from totals, never an average of shift ratios
  measure: availability { type: number  sql: 1.0 * ${run_min} / NULLIF(${planned_min}, 0) ;;  value_format_name: percent_1 }
  measure: performance { type: number  sql: 1.0 * ${ideal_output_min} / NULLIF(${run_min}, 0) ;;  value_format_name: percent_1 }
  measure: quality { type: number  sql: 1.0 * ${good_count} / NULLIF(${total_count}, 0) ;;  value_format_name: percent_1 }
  measure: oee { type: number  sql: ${availability} * ${performance} * ${quality} ;;  value_format_name: percent_1 }
  measure: scrap_rate { type: number  sql: 1.0 * ${scrap_count} / NULLIF(${total_count}, 0) ;;  value_format_name: percent_2 }
}
