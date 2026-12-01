from semantic import validate_lookml


def test_lookml_is_valid(warehouse):
    assert validate_lookml.validate() == []


def test_validator_catches_bad_reference(monkeypatch):
    real = validate_lookml.load

    def broken():
        views, explores = real()
        explores[0]["joins"][0]["sql_on"] = "${fct_sales.not_a_field} = ${dim_item.item}"
        return views, explores
    monkeypatch.setattr(validate_lookml, "load", broken)
    assert any("not_a_field" in e for e in validate_lookml.validate())


def test_dax_measures_present():
    from pathlib import Path
    dax = (Path(validate_lookml.ROOT) / "bi/powerbi/measures.dax").read_text()
    for m in ["OEE =", "Revenue YTD", "RANKX", "DATEADD", "DIVIDE"]:
        assert m in dax
