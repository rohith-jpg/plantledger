connection: "plantledger_warehouse"

include: "/views/*.view.lkml"

datagroup: nightly_etl {
  sql_trigger: SELECT MAX(_loaded_at) FROM raw._load_state ;;
  max_cache_age: "24 hours"
}
persist_with: nightly_etl

# Row-level security: each user has user attributes `allowed_channel` / `allowed_machine`
# (values come from marts.dim_user_access; plant managers get "%" = all).
access_grant: can_see_margin {
  user_attribute: role
  allowed_values: ["plant_manager"]
}

explore: sales {
  label: "Sales & Margin"
  view_name: fct_sales
  access_filter: {
    field: dim_customer.channel
    user_attribute: allowed_channel
  }
  join: dim_item {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_sales.item} = ${dim_item.item} ;;
  }
  join: dim_customer {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_sales.customer} = ${dim_customer.customer} ;;
  }
  join: dim_date {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_sales.ship_date} = ${dim_date.date_day} ;;
  }
}

explore: production {
  label: "Production & OEE"
  view_name: fct_production_shift
  access_filter: {
    field: fct_production_shift.machine
    user_attribute: allowed_machine
  }
  join: dim_machine {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_production_shift.machine} = ${dim_machine.machine} ;;
  }
  join: dim_date {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_production_shift.date_key} = ${dim_date.date_key} ;;
  }
}
