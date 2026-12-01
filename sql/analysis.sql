-- PlantLedger SQL analysis. Each query starts with "-- name: <query_name>".
-- Runs against the dbt marts on DuckDB and PostgreSQL: CTEs, window functions (LAG, RANK, running and
-- moving windows, PARTITION BY), CASE, NULLIF.  Run: python sql/run_sql.py [--target postgres]

-- name: monthly_revenue_mom
-- Revenue and units by month, month-over-month growth (LAG) and year-to-date running total.
WITH monthly AS (
    SELECT month, COUNT(*) AS units, SUM(unit_price) AS revenue
    FROM marts.fct_sales
    WHERE recon_status = 'Matched'
    GROUP BY month
)
SELECT month,
       units,
       ROUND(CAST(revenue AS NUMERIC), 0) AS revenue,
       ROUND(CAST(100.0 * (revenue - LAG(revenue) OVER (ORDER BY month))
             / NULLIF(LAG(revenue) OVER (ORDER BY month), 0) AS NUMERIC), 2)       AS mom_growth_pct,
       ROUND(CAST(SUM(revenue) OVER (ORDER BY month) AS NUMERIC), 0)              AS running_revenue
FROM monthly
ORDER BY month;

-- name: oee_by_machine_month
-- OEE built from totals (not an average of ratios), ranked across machines each month.
WITH m AS (
    SELECT month, machine,
           SUM(run_min) * 1.0 / SUM(planned_min)                          AS availability,
           SUM(ideal_output_min) / SUM(run_min)          AS performance,
           SUM(good_count) * 1.0 / SUM(total_count)                        AS quality
    FROM marts.fct_production_shift
    GROUP BY month, machine
)
SELECT month, machine,
       ROUND(CAST(availability AS NUMERIC), 4) AS availability,
       ROUND(CAST(performance AS NUMERIC), 4)  AS performance,
       ROUND(CAST(quality AS NUMERIC), 4)      AS quality,
       ROUND(CAST(availability * performance * quality AS NUMERIC), 4) AS oee,
       RANK() OVER (PARTITION BY month ORDER BY availability * performance * quality DESC) AS oee_rank
FROM m
ORDER BY month, machine;

-- name: downtime_pareto
-- Downtime minutes by machine and reason, share of the machine's total and rank.
WITH d AS (
    SELECT machine, reason, SUM(downtime_min) AS minutes
    FROM marts.fct_downtime
    GROUP BY machine, reason
)
SELECT machine, reason,
       ROUND(CAST(minutes AS NUMERIC), 0) AS minutes,
       ROUND(CAST(100.0 * minutes / SUM(minutes) OVER (PARTITION BY machine) AS NUMERIC), 1) AS share_pct,
       RANK() OVER (PARTITION BY machine ORDER BY minutes DESC)                          AS reason_rank
FROM d
ORDER BY machine, reason_rank;

-- name: customer_revenue_rank
-- Revenue by customer with rank, share and cumulative share (Pareto).
WITH c AS (
    SELECT s.customer, dc.channel, COUNT(*) AS units, SUM(s.unit_price) AS revenue
    FROM marts.fct_sales s
    JOIN marts.dim_customer dc ON dc.customer = s.customer
    WHERE s.recon_status = 'Matched'
    GROUP BY s.customer, dc.channel
)
SELECT customer, channel, units,
       ROUND(CAST(revenue AS NUMERIC), 0) AS revenue,
       RANK() OVER (ORDER BY revenue DESC) AS revenue_rank,
       ROUND(CAST(100.0 * revenue / SUM(revenue) OVER () AS NUMERIC), 1) AS share_pct,
       ROUND(CAST(100.0 * SUM(revenue) OVER (ORDER BY revenue DESC) / SUM(revenue) OVER () AS NUMERIC), 1)
           AS cumulative_pct
FROM c
ORDER BY revenue_rank;

-- name: scrap_by_shift
-- Scrap rate by machine and shift with the gap to that machine's overall rate.
WITH s AS (
    SELECT machine, shift, SUM(scrap_count) AS scrap, SUM(total_count) AS total
    FROM marts.fct_production_shift
    GROUP BY machine, shift
)
SELECT machine, shift, scrap, total,
       ROUND(CAST(100.0 * scrap / total AS NUMERIC), 3) AS scrap_rate_pct,
       ROUND(CAST(100.0 * scrap / total
             - 100.0 * SUM(scrap) OVER (PARTITION BY machine) / SUM(total) OVER (PARTITION BY machine)
             AS NUMERIC), 3) AS gap_vs_machine_pct
FROM s
ORDER BY machine, shift;

-- name: material_price_trend
-- Average purchase price vs standard by month, with a 3-month moving average.
WITH p AS (
    SELECT material, month,
           SUM(unit_price * qty) / SUM(qty) AS avg_price,
           MAX(std_cost)                    AS std_cost
    FROM marts.fct_purchases
    GROUP BY material, month
)
SELECT material, month,
       ROUND(CAST(avg_price AS NUMERIC), 3) AS avg_price,
       std_cost,
       ROUND(CAST(AVG(avg_price) OVER (PARTITION BY material ORDER BY month
                                       ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS NUMERIC), 3) AS moving_avg_3m,
       ROUND(CAST(100.0 * (avg_price - std_cost) / std_cost AS NUMERIC), 2) AS pct_vs_standard
FROM p
ORDER BY material, month;

-- name: reconciliation_exceptions
-- Barcodes that shipped without an invoice, or were invoiced without a packing scan.
SELECT recon_status, barcode, item, customer, ship_date, invoice_id, unit_price
FROM marts.fct_sales
WHERE recon_status <> 'Matched'
ORDER BY recon_status, ship_date;
