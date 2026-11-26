from decimal import Decimal as D

import pytest

from afsois.tools import PermissionDenied, StationTools, ToolGateway


def test_wetstock_identity_holds(simulate):
    res = simulate(days=6)
    w = StationTools(res.station).calculate_wetstock("T-PET", res.dates[3])
    assert w["status"] == "COMPUTED"
    book = w["opening_litres"] + w["receipts_litres"] - w["sales_litres"]
    assert w["expected_closing_litres"] == book.quantize(D("0.001"))
    assert w["residual_litres"] == (w["measured_closing_litres"] - w["expected_closing_litres"]).quantize(D("0.001"))
    assert sum(w["sales_by_nozzle"].values()) == w["sales_litres"]
    assert w["evidence_refs"] and all(res.station.store.exists(r) for r in w["evidence_refs"])


@pytest.mark.parametrize("authority,tool", [("A0", "get_policy"), ("A1", "create_incident_draft"),
                                            ("A2", "approve_delivery"), ("A2", "set_pump_state")])
def test_gateway_denies_outside_authority_and_audits(simulate, authority, tool):
    res = simulate(days=2)
    gw = ToolGateway(res.station, "agent:probe", authority)
    with pytest.raises(PermissionDenied):
        gw.call(tool)
    denied = [e for e in res.station.store.audit_entries() if e["action"] == "tool.denied"]
    assert denied and denied[-1]["ref"] == tool and denied[-1]["actor"] == "agent:probe"


def test_gateway_refuses_tanks_outside_station_scope(simulate):
    res = simulate(days=2)
    gw = ToolGateway(res.station, "agent:probe", "A1")
    with pytest.raises(PermissionDenied):
        gw.call("calculate_wetstock", tank_id="T-OTHER-STATION", business_date=res.dates[0])


def test_every_allowed_call_is_audited(simulate):
    res = simulate(days=2)
    gw = ToolGateway(res.station, "agent:probe", "A1")
    gw.call("calculate_wetstock", tank_id="T-DSL", business_date=res.dates[1])
    calls = [e for e in res.station.store.audit_entries() if e["action"] == "tool.call"]
    assert calls[-1]["ref"] == "calculate_wetstock"


def test_supplier_note_is_returned_as_untrusted_data(simulate):
    res = simulate(days=3)
    ev = StationTools(res.station).get_delivery_evidence("T-PET", res.dates[0]) or \
        StationTools(res.station).get_delivery_evidence("T-DSL", res.dates[1])
    for d in ev:
        assert "supplier_note_untrusted" in d and "supplier_note" not in d
