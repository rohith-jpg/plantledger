"""Offline LookML validation (no Looker instance needed): parses every file with `lkml`, then checks
that every ${view.field} reference, join, access_filter and sql_table_name points at something real.
sql_table_name targets are checked against the dbt-built warehouse."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import duckdb
import lkml

ROOT = Path(__file__).resolve().parents[1]
LK = ROOT / "semantic" / "lookml"


def load():
    views, explores = {}, []
    for f in LK.rglob("*.lkml"):
        doc = lkml.load(f.read_text())
        for v in doc.get("views", []):
            fields = {x["name"] for kind in ("dimensions", "measures") for x in v.get(kind, [])}
            for g in v.get("dimension_groups", []):
                fields |= {f"{g['name']}_{tf}" for tf in g.get("timeframes", [])} | {g["name"]}
            views[v["name"]] = {"fields": fields, "table": v.get("sql_table_name", "").strip(" ;"), "raw": v}
        explores += doc.get("explores", [])
    return views, explores


def validate() -> list[str]:
    views, explores = load()
    errors = []
    ref = re.compile(r"\$\{(\w+)\.(\w+)\}")
    local = re.compile(r"\$\{(\w+)\}")
    for name, v in views.items():
        for kind in ("dimensions", "measures", "dimension_groups"):
            for fld in v["raw"].get(kind, []):
                sql = fld.get("sql", "")
                for (ln,) in [(m,) for m in local.findall(sql)]:
                    if ln != "TABLE" and ln not in v["fields"]:
                        errors.append(f"{name}.{fld['name']}: unknown field ${{{ln}}}")
                for flt in fld.get("filters", []):
                    if flt["field"] not in v["fields"]:
                        errors.append(f"{name}.{fld['name']}: filter on unknown field {flt['field']}")
    for e in explores:
        base = e.get("view_name", e["name"])
        scope = {base} | {j["name"] for j in e.get("joins", [])}
        for s in scope:
            if s not in views:
                errors.append(f"explore {e['name']}: unknown view {s}")
        for j in e.get("joins", []):
            for vv, ff in ref.findall(j.get("sql_on", "")):
                if vv not in scope or ff not in views.get(vv, {}).get("fields", set()):
                    errors.append(f"explore {e['name']} join {j['name']}: bad ref {vv}.{ff}")
        for af in e.get("access_filters", []):
            vv, ff = af["field"].split(".")
            if ff not in views.get(vv, {}).get("fields", set()):
                errors.append(f"explore {e['name']}: access_filter on unknown field {af['field']}")
    wh = ROOT / "data" / "warehouse.duckdb"
    if wh.exists():
        with duckdb.connect(str(wh), read_only=True) as con:
            tables = {f"{s}.{t}" for s, t in con.execute(
                "select table_schema, table_name from information_schema.tables").fetchall()}
        for name, v in views.items():
            if v["table"] not in tables:
                errors.append(f"view {name}: table {v['table']} not in warehouse")
    return errors


if __name__ == "__main__":
    v, e = load()
    errs = validate()
    print(f"{len(v)} views, {len(e)} explores, {sum(len(x['fields']) for x in v.values())} fields")
    for x in errs:
        print("ERROR", x)
    sys.exit(1 if errs else 0)
