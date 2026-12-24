"""Calculs du volet développement durable : eau préservée, CO₂, coût. Aucun code d'interface.

Les tournées viennent de l'optimiseur du volet supply chain (core.py), sur la matrice routière du rapport."""
import math

import core

PIPE_ZONE = "Sidi Ghanem"      # grappe qui peut passer en canalisation
PIPE_HEAD = 1.15               # surcroît d'énergie de pompage avec la canalisation (hypothèse)
STEP_FLOW = 102186             # débit de la STEP, m³/j (2020)
USER_M3, POOL_M3 = 48, 2500    # m³ par usager et par an, m³ par piscine olympique

NETWORK, DESAL, DESAL_ONEE = 0.132, 2.02, 2.48   # kg CO₂e par m³ d'eau remplacée
GRID_EMBER, GRID_ONEE = 0.577, 0.708             # kg CO₂e par kWh
PUMP_LOAD, PUMP_REPORT = 12.5, 30.0              # kWh/j pour 100 m³/j

ALL = [row[0] for row in core.SAMPLE]
PHASE1 = ["R1", "R4", "R5"]

BASE = dict(clients=ALL, demand=0, eco=0, pipe=False, water=NETWORK, pump=PUMP_LOAD, grid=GRID_EMBER,
            days=250, diesel=0, support=0)

CASES = {
    "Pilote actuel (100 m³/j)": {},
    "Phase 1, conformité (55 m³/j)": dict(clients=PHASE1, eco=5, support=20),
    "Extension de la demande (120 m³/j)": dict(demand=20),
    "Canalisation Sidi Ghanem": dict(pipe=True, eco=10, support=25),
    "Horizon dessalement": dict(water=DESAL, eco=5, support=20),
    "Canalisation et dessalement": dict(pipe=True, water=DESAL, eco=10, support=25),
    "Hypothèses prudentes": dict(pump=PUMP_REPORT, grid=GRID_ONEE),
}


def case(name):
    return {**BASE, **CASES[name]}


def _routes(refs, demand):
    """Plan initial et plan optimisé pour ces clients : (km initial, camions, plan, km, minutes, volume)."""
    df = core.sample()
    keep = [i for i, ref in enumerate(df.id) if ref in refs]
    nodes = [0] + [i + 1 for i in keep]
    km = [[core.REPORT["km"][a][b] for b in nodes] for a in nodes]
    mins = [[core.REPORT["minutes"][a][b] for b in nodes] for a in nodes]
    df = df.iloc[keep].reset_index(drop=True)
    df["demand"] *= 1 + demand / 100
    volume = float(df.demand.sum())
    if not keep:
        return 0.0, 0, [], km, mins, 0.0
    p = dict(core.DEFAULTS)
    first = sum(core.measure(t, km, mins, p)[0] for t in core.sequential(df, p))
    need = math.ceil(volume / (p["capacity"] * p["rotations"]) - 1e-9)
    for trucks in range(need, need + 3):
        plan, _ = core.optimise(df, km, mins, {**p, "trucks": trucks})
        if plan:
            return first, trucks, plan, km, mins, volume
    raise ValueError("Aucune tournée possible pour ces clients.")


def evaluate(s, routes=_routes):
    """Bilan complet d'un cas. `routes` permet à l'interface de garder les tournées en mémoire."""
    refs = tuple(sorted(s["clients"]))
    zone = {row[0]: row[2] for row in core.SAMPLE}
    by_truck = tuple(r for r in refs if not (s["pipe"] and zone[r] == PIPE_ZONE))
    first_km, *_, volume = routes(refs, s["demand"])
    if volume == 0:
        raise ValueError("Choisissez au moins un client.")
    _, trucks, plan, km, mins, truck_m3 = routes(by_truck, s["demand"])
    pipe_m3 = volume - truck_m3

    d = core.DEFAULTS
    kwh = s["pump"] * volume / 100 * (PIPE_HEAD if pipe_m3 > 0 else 1)
    p = {**d, "trucks": trucks, "diesel": d["diesel"] * (1 + s["diesel"] / 100),
         "l_per_km": d["l_per_km"] * (1 - s["eco"] / 100), "pump_kw": kwh, "pump_h": 1}
    k, costs = core.kpis(plan, km, mins, volume, p)

    transport, pumping = k["CO₂ transport (kg)"], kwh * s["grid"]
    first = first_km * d["l_per_km"] * d["ef"]
    emitted, replaced = transport + pumping, volume * s["water"]
    net_cost = k["Coût (MAD/j)"] * (1 - s["support"] / 100)
    year = s["days"] / 1000    # kg/j vers t/an
    return dict(
        volume=volume, truck_m3=truck_m3, pipe_m3=pipe_m3, water_year=volume * s["days"],
        km=k["Distance (km)"], fuel=k["Carburant (L)"], rotations=k["Rotations"], trucks=trucks,
        first=first, transport=transport, pumping=pumping, emitted=emitted, replaced=replaced,
        saved=first - transport, net=replaced - emitted, per_m3=emitted / volume,
        emitted_year=emitted * year, saved_year=(first - transport) * year, net_year=(replaced - emitted) * year,
        costs=costs, cost_day=net_cost, cost_m3=net_cost / volume, cost_year=net_cost * s["days"],
        users=volume * s["days"] / USER_M3, pools=volume * s["days"] / POOL_M3, share=volume / STEP_FLOW * 100)
