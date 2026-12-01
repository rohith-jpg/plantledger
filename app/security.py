"""Row-level security for the dashboard. Same entitlement table (marts.dim_user_access) as the Postgres
policies, Power BI roles and LookML access_filters - one source of truth for who sees what."""
from __future__ import annotations

import pandas as pd


def entitlement(users: pd.DataFrame, email: str) -> dict:
    row = users[users.user_email == email]
    if row.empty:                                   # unknown user -> sees nothing (deny by default)
        return {"role": "none", "channel": None, "machine": None}
    r = row.iloc[0]
    return {"role": r.role, "channel": r.allowed_channel, "machine": r.allowed_machine}


def apply(df: pd.DataFrame, ent: dict) -> pd.DataFrame:
    if ent["role"] == "none":
        return df.iloc[0:0]
    out = df
    if "channel" in out.columns and ent["channel"] != "ALL":
        out = out[out.channel == ent["channel"]]
    if "machine" in out.columns and ent["machine"] != "ALL":
        out = out[out.machine == ent["machine"]]
    return out


def can_see_margin(ent: dict) -> bool:
    return ent["role"] == "plant_manager"
