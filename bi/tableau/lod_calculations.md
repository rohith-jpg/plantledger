# Tableau calculated fields (LOD expressions)

Data source: the PlantLedger star schema (`bi/export/*.parquet` or the Postgres `marts` schema).
User filter for RLS: create a data-source filter `[Allowed]` = `ISMEMBEROF([allowed_channel])` or join
`dim_user_access` on `USERNAME()`.

| Field | Formula | Why LOD |
|---|---|---|
| Revenue | `SUM(IF [recon_status] = "Matched" THEN [unit_price] END)` | base measure |
| Customer first ship month | `{ FIXED [customer] : MIN(DATETRUNC('month', [ship_date])) }` | cohort start, independent of view |
| Customer lifetime revenue | `{ FIXED [customer] : SUM(IF [recon_status]="Matched" THEN [unit_price] END) }` | for share-of-total |
| Share of channel revenue | `[Revenue] / { FIXED [channel] : SUM(IF [recon_status]="Matched" THEN [unit_price] END) }` | denominator ignores customer in view |
| Item avg price vs list | `{ INCLUDE [item] : AVG([unit_price]) } - MIN([list_price])` | item grain inside a month view |
| OEE (from totals) | `SUM([run_min])/SUM([planned_min]) * SUM([ideal_output_min])/SUM([run_min]) * SUM([good_count])/SUM([total_count])` | avoid averaging ratios |
| Machine-month OEE | `{ FIXED [machine], DATETRUNC('month',[prod_date]) : SUM([run_min])/SUM([planned_min]) * SUM([ideal_output_min])/SUM([run_min]) * SUM([good_count])/SUM([total_count]) }` | stable OEE per machine-month |
| Best machine OEE | `{ EXCLUDE [machine] : MAX({ FIXED [machine] : SUM([good_count])/SUM([total_count]) }) }` | benchmark line |
| Shift scrap vs machine avg | `SUM([scrap_count])/SUM([total_count]) - { FIXED [machine] : SUM([scrap_count])/SUM([total_count]) }` | gap to machine baseline |
