-- Run against the Postgres warehouse after `dbt build --target postgres`.
set role bi_reader;
set app.user_email = 'plant.manager@plantledger.example';
select 'plant_manager' as viewer, channel, count(*) from marts.fct_sales group by channel;
set app.user_email = 'arg.sales@plantledger.example';
select 'sales_arg' as viewer, channel, count(*) from marts.fct_sales group by channel;
set app.user_email = 'fur1.supervisor@plantledger.example';
select 'fur1_supervisor' as viewer, machine, count(*) from marts.fct_production_shift group by machine;
set app.user_email = 'nobody@plantledger.example';
select 'unknown_user' as viewer, count(*) from marts.fct_sales;
reset role;
