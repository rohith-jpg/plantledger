import pandas as pd

from app import security

USERS = pd.DataFrame([
    {"user_email": "pm@x", "role": "plant_manager", "allowed_channel": "ALL", "allowed_machine": "ALL"},
    {"user_email": "arg@x", "role": "sales_arg", "allowed_channel": "ARG", "allowed_machine": "ALL"},
    {"user_email": "f1@x", "role": "line_supervisor", "allowed_channel": "ALL", "allowed_machine": "FUR-1"},
])
DF = pd.DataFrame({"channel": ["ARG", "OEM", "ARG"], "machine": ["FUR-1", "FUR-2", "FUR-2"], "v": [1, 2, 3]})


def test_plant_manager_sees_all():
    assert len(security.apply(DF, security.entitlement(USERS, "pm@x"))) == 3


def test_channel_filter():
    assert set(security.apply(DF, security.entitlement(USERS, "arg@x")).channel) == {"ARG"}


def test_machine_filter():
    assert set(security.apply(DF, security.entitlement(USERS, "f1@x")).machine) == {"FUR-1"}


def test_unknown_user_denied_by_default():
    assert security.apply(DF, security.entitlement(USERS, "who@x")).empty


def test_margin_only_for_plant_manager():
    assert security.can_see_margin(security.entitlement(USERS, "pm@x"))
    assert not security.can_see_margin(security.entitlement(USERS, "arg@x"))
