import core, pandas as pd, pytest
P = dict(core.DEFAULTS)
DF = pd.DataFrame(core.SAMPLE, columns=core.COLS)
# Artificial matrix for tests only, not road data.
KM = [[0 if i == j else 10 for j in range(7)] for i in range(7)]

def test_base_case_fits_fleet():
    assert DF.demand.sum() == 100
    assert DF.demand.sum() <= P["trucks"]*P["capacity"]*P["rotations"]

def test_optimiser_respects_limits():
    trucks, reason = core.optimise(DF, KM, KM, P)
    assert reason is None
    assert all(len(t) <= P["rotations"] for t in trucks)
    delivered = {n: sum(x.qty.get(n, 0) for t in trucks for x in t) for n in range(1, 7)}
    assert list(delivered.values()) == list(DF.demand)
    assert all(sum(core.measure(x, KM, KM, P)[1] for x in t) <= 480 for t in trucks)

def test_truck_unavailable_is_infeasible():
    # with 1 truck capacity = 60 m3 < 100 m3 demand -> infeasible
    assert core.optimise(DF, KM, KM, {**P, "trucks": 1})[0] is None

def test_costs():
    k, c = core.kpis([[[1]], [], []], KM, KM, 20, P)
    assert k["Carburant (L)"] == 6 and k["CO₂ transport (kg)"] == 6*2.68
    assert sum(c.values()) == 81 + 24 + 250 + 600 + 45


# ---- Report values: OSRM matrix of 2026-12-15 -------------------------------
RKM, RMIN = core.REPORT["km"], core.REPORT["minutes"]


def best():
    trucks, reason = core.optimise(DF, RKM, RMIN, P)
    assert reason is None
    return trucks


def test_report_figures():
    plans = {"Initial": core.schedule(core.sequential(DF, P), RKM, RMIN, P)[0],
             "Par zone": core.schedule(core.sequential(DF, P, True), RKM, RMIN, P)[0], "Optimisé": best()}
    expected = {"Initial": (116.23, 7.94, 1755.18), "Par zone": (106.32, 7.30, 1703.19), "Optimisé": (103.66, 7.27, 1689.24)}
    for name, trucks in plans.items():
        k, _ = core.kpis(trucks, RKM, RMIN, 100, P)
        assert (round(k["Distance (km)"], 2), round(k["Temps cumulé (h)"], 2), round(k["Coût (MAD/j)"], 2)) == expected[name]


def test_timetable_is_consistent():
    trucks = best()
    rows = core.timetable(trucks, RKM, RMIN, P)
    for k in (1, 2):  # no gap or overlap inside a rotation, no overlap between rotations
        mine = [r for r in rows if r["truck"] == k]
        for a, b in zip(mine, mine[1:]):
            assert b["start"] == a["end"] if a["rotation"] == b["rotation"] else b["start"] >= a["end"]
    loads = sorted((r["start"], r["end"]) for r in rows if r["phase"] == "Chargement")
    assert all(a[1] <= b[0] for a, b in zip(loads, loads[1:]))  # a single loading bay
    assert sum(r["m3"] for r in rows if r["phase"] == "Dépotage") == 100
    assert all(m <= P["hours"] * 60 for m in core.spans(rows).values())


def test_tank_size_is_enough_and_minimal():
    rows = core.timetable(best(), RKM, RMIN, P)
    for feed in (100 / 24, 6.25, 25):
        need = core.tank_need(rows, feed)
        low = min(v for _, v in core.tank_levels(rows, feed, need + P["reserve"]))
        assert abs(low - P["reserve"]) < 0.5


def test_offline_fallback(monkeypatch, tmp_path):
    def down(*a): raise ConnectionError
    monkeypatch.setattr(core, "osrm", down)
    monkeypatch.setattr(core, "CACHE", tmp_path / "c.json")
    pts = [core.STEP] + list(zip(DF.lat, DF.lon))
    (km, _), source = core.road(pts)
    assert "rapport" in source and km == RKM
    with pytest.raises(ConnectionError):  # unknown point: no invented distance
        core.road([core.STEP, (31.6, -8.0)])
    monkeypatch.setattr(core, "osrm", lambda *a: ([[0]], [[0]]))
    core.road([core.STEP])
    monkeypatch.setattr(core, "osrm", down)
    assert core.road([core.STEP])[0] == [[[0]], [[0]]]


def test_client_tanks():
    assert [core.client_tank(d, P) for d in DF.demand] == [50, 30, 25, 15, 25, 15]


def test_customer_file_round_trip(tmp_path):
    f = tmp_path / "clients.csv"
    core.sample().to_csv(f, index=False, sep=";", decimal=",")
    assert core.read_csv(f).equals(core.sample())
    f.write_text("a;b\n1;2")
    with pytest.raises(ValueError, match="Colonnes manquantes"):
        core.read_csv(f)


def test_limits_protect_the_server():
    assert core.validate(core.sample()) is None
    assert "maximum" in core.validate(pd.concat([core.sample()] * 3).assign(id=range(18)))
    assert "limitée" in core.validate(core.sample().assign(demand=200.0))


def test_optimum_does_not_depend_on_delivery_size(monkeypatch):
    # 103.66 km is the proven minimum, even when stops of 1 m³ are allowed
    for drop in (1, 3, 5):
        monkeypatch.setattr(core, "MIN_DROP", drop)
        assert round(core.kpis(best(), RKM, RMIN, 100, P)[0]["Distance (km)"], 2) == 103.66


def test_other_scenarios_never_worse_than_known_plans():
    table = core.sensitivity(core.sample(), RKM, RMIN, P).set_index("Scénario")
    assert table.loc["Demande +20 %", "Distance (km)"] < 124.3
    assert round(table.loc["Béton à 450 L/m³ (R1 = 45 m³/j)", "Distance (km)"], 2) == 133.22
    assert round(table.loc["Gâchage exclu (R1 = 12 m³/j)", "Distance (km)"], 2) == 72.98
    assert list(table.Faisable).count("Non") == 2


def test_short_day_still_balanced():
    trucks, reason = core.optimise(DF, RKM, RMIN, {**P, "hours": 4.0})
    assert reason is None
    assert all(sum(core.measure(t, RKM, RMIN, P)[1] for t in ts) <= 240 for ts in trucks)
