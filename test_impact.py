import pytest

import core, impact


def test_pilot_matches_the_supply_chain_report():
    r = impact.evaluate(impact.case("Pilote actuel (100 m³/j)"))
    assert round(r["km"], 2) == 103.66 and r["trucks"] == 2 and r["rotations"] == 5
    assert round(r["first"] / 0.3 / 2.68, 2) == 116.23
    assert (round(r["emitted"], 1), round(r["saved"], 1), round(r["net_year"], 2)) == (90.6, 10.1, -19.34)
    # même énergie de pompage que le volet supply chain : même coût
    same = impact.evaluate({**impact.BASE, "pump": impact.PUMP_REPORT})
    assert round(same["cost_m3"], 2) == 16.89


def test_every_case_is_feasible_and_balanced():
    for name in impact.CASES:
        r = impact.evaluate(impact.case(name))
        assert r["emitted"] == pytest.approx(r["transport"] + r["pumping"])
        assert r["net"] == pytest.approx(r["replaced"] - r["emitted"])
        assert r["truck_m3"] + r["pipe_m3"] == pytest.approx(r["volume"])
        assert r["rotations"] <= 3 * r["trucks"]


def test_break_even_water_footprint():
    r = impact.evaluate(impact.BASE)
    assert impact.evaluate({**impact.BASE, "water": r["per_m3"]})["net"] == pytest.approx(0)


def test_pipeline_removes_its_customers_from_the_trucks():
    r = impact.evaluate({**impact.BASE, "pipe": True})
    assert (r["truck_m3"], r["pipe_m3"]) == (50, 50)
    only = impact.evaluate({**impact.BASE, "pipe": True, "clients": ["R2", "R3"]})
    assert only["km"] == 0 and only["trucks"] == 0 and only["transport"] == 0


def test_no_customer_is_refused():
    with pytest.raises(ValueError):
        impact.evaluate({**impact.BASE, "clients": []})
