"""Business logic: customers, OSRM routing, VRP, timetable, storage, costs. No UI code."""
import hashlib, json, math
from itertools import combinations, permutations
from pathlib import Path

import pandas as pd
import requests
from ortools.sat.python import cp_model

# STEP Marrakech, 31°41'46"N 8°03'36"W (Arab Water Council case study).
# Check the tanker loading gate on satellite view before operational use.
STEP = (31.696111, -8.060)

DEFAULTS = dict(
    trucks=2, capacity=20, rotations=3, hours=8.0,
    load_min=20, unload_min=20,
    l_per_km=0.30, diesel=13.5, maint=1.2,
    driver=250, fixed=300,
    pump_kw=7.5, pump_h=4.0, kwh=1.5,
    days=250, ef=2.68,
    truck_factor=1.5, start_h=7.0, bays=1,          # timetable
    feed=6.25, tank=120.0, reserve=20.0,            # buffer tank at the STEP
    ceiling=150.0, client_days=1.5,                 # supply ceiling, customer tank autonomy
)

HERE = Path(__file__).parent
REPORT = json.loads((HERE / "osrm_report.json").read_text(encoding="utf-8"))
CACHE = HERE / "osrm_cache.json"
TANK_SIZES = [5, 10, 15, 20, 25, 30, 40, 50, 60, 80, 100]

# Real industrial candidates in Marrakech (non-food, Law 36-15 compatible).
# Coordinates verified on Google Maps. Demand = engineering estimate with sector ratios.
SAMPLE = [
    ("R1", "BETOMAR Ciments du Maroc", "Ouahat Sidi Brahim", 31.751158, -7.981353, 30, 1),
    ("R2", "ITRANE MARBRE",             "Sidi Ghanem",        31.674548, -8.048498, 20, 1),
    ("R3", "Marbrerie Portugal",        "Sidi Ghanem",        31.690316, -8.056613, 15, 1),
    ("R4", "Yves Rocher Maroc",         "Azli",               31.633877, -8.048485, 10, 1),
    ("R5", "IRIS COSMETOLOGIE",         "Sidi Ghanem",        31.669885, -8.042313, 15, 1),
    ("R6", "Univers Clean",             "Azli",               31.622372, -8.049115, 10, 1),
]

COLS = ["id", "name", "zone", "lat", "lon", "demand", "accessible"]


MIN_DROP = 3  # smallest delivery worth a stop (m³)
MAX_CUSTOMERS, MAX_DEMAND = 15, 600  # keeps the shared server responsive


def sample():
    """Customers of the report. Each visitor edits a private copy."""
    df = pd.DataFrame(SAMPLE, columns=COLS).astype({"demand": float})
    return df.assign(accessible=df.accessible.astype(bool))


def read_csv(file):
    """Customer file exported by the app. Raises ValueError with a readable message."""
    try:
        df = pd.read_csv(file, sep=None, engine="python", encoding="utf-8-sig")
    except Exception as e:
        raise ValueError("Fichier illisible : utilisez un CSV exporté depuis l'application.") from e
    if missing := [c for c in COLS if c not in df]:
        raise ValueError("Colonnes manquantes : " + ", ".join(missing) + ".")
    df = df[COLS].copy()
    for c in ("lat", "lon", "demand"):
        df[c] = pd.to_numeric(df[c].astype(str).str.replace(",", "."), errors="coerce")
    df["accessible"] = df.accessible.astype(str).str.strip().str.lower().isin(["true", "1", "1.0", "oui", "vrai"])
    if error := validate(df):
        raise ValueError(error)
    return df.reset_index(drop=True)


def validate(df):
    if df.empty: return "Ajoutez au moins un client."
    if df[COLS].isna().any().any(): return "Tous les champs doivent être remplis."
    if len(df) > MAX_CUSTOMERS: return f"{MAX_CUSTOMERS} clients au maximum."
    if df.id.duplicated().any(): return "Les références clients doivent être uniques."
    if (df.demand <= 0).any(): return "La demande doit être positive."
    if df.demand.sum() > MAX_DEMAND: return f"Demande totale limitée à {MAX_DEMAND} m³/j."
    if not (df.lat.between(-90, 90) & df.lon.between(-180, 180)).all(): return "Coordonnées invalides."


def osrm(points, service="table"):
    """Real road data from the public OSRM server. Raises on failure: no straight-line fallback."""
    xy = ";".join(f"{lon},{lat}" for lat, lon in points)
    opt = "annotations=distance,duration" if service == "table" else "overview=full&geometries=geojson"
    r = requests.get(f"https://router.project-osrm.org/{service}/v1/driving/{xy}?{opt}", timeout=8)
    r.raise_for_status()
    data = r.json()
    if service == "route":
        return [(lat, lon) for lon, lat in data["routes"][0]["geometry"]["coordinates"]]
    if any(v is None for row in data["distances"] for v in row):
        raise RuntimeError("OSRM found no road for at least one pair of points.")
    km = [[v / 1000 for v in row] for row in data["distances"]]
    minutes = [[v / 60 for v in row] for row in data["durations"]]
    return km, minutes


def _key(points, service):
    text = service + ";".join(f"{lat:.6f},{lon:.6f}" for lat, lon in points)
    return hashlib.sha1(text.encode()).hexdigest()


def _cache():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def road(points, service="table", live=True):
    """OSRM with a local memory. Returns (data, source): live, then saved answer, then report matrix."""
    points = [tuple(map(float, x)) for x in points]
    key = _key(points, service)
    try:
        if not live:
            raise ConnectionError("offline")
        data = osrm(points, service)
    except Exception:
        saved = _cache()
        if key in saved:
            return saved[key], "OSRM, réponse enregistrée sur ce poste"
        if service == "table" and _key(REPORT["points"], "table") == key:
            return (REPORT["km"], REPORT["minutes"]), "matrice OSRM du rapport (15/12/2026)"
        raise
    try:
        CACHE.write_text(json.dumps({**_cache(), key: data}), encoding="utf-8")
    except OSError:
        pass  # read-only folder: the app still works, without offline memory
    return data, "OSRM en direct"


def measure(trip, km, mins, p):
    path = [0, *trip, 0]
    legs = list(zip(path, path[1:]))
    dist = sum(km[a][b] for a, b in legs)
    time = sum(mins[a][b] for a, b in legs) + p["load_min"] + p["unload_min"] * len(set(trip))
    return dist, time


class Trip(list):
    """List of visited nodes, with the m³ delivered to each one in .qty."""
    def __init__(self, nodes=(), qty=None):
        super().__init__(nodes)
        self.qty = dict(qty or {})

    def add(self, node, q):
        if not self or self[-1] != node:
            self.append(node)
        self.qty[node] = self.qty.get(node, 0) + q


def sequential(df, p, by_zone=False):
    """Baselines: fill each tanker in ID order, or zone by zone."""
    order = df.assign(node=range(1, len(df) + 1))
    if by_zone:
        order = order.sort_values(["zone", "id"])
    trips, trip, room = [], Trip(), p["capacity"]
    for node, d in zip(order.node, order.demand):
        while d > 1e-9:
            q = min(d, room)
            trip.add(int(node), q)
            d -= q
            room -= q
            if room <= 1e-9:
                trips.append(trip)
                trip, room = Trip(), p["capacity"]
    return trips + ([trip] if trip else [])


def schedule(trips, km, mins, p):
    """Assign trips to trucks, longest first. Returns (assignment, problems)."""
    trucks = [[] for _ in range(p["trucks"])]
    used = [0.0] * p["trucks"]
    problems = []
    for trip in sorted(trips, key=lambda t: -measure(t, km, mins, p)[1]):
        t = measure(trip, km, mins, p)[1]
        free = [
            i for i in range(p["trucks"])
            if len(trucks[i]) < p["rotations"] and used[i] + t <= p["hours"] * 60
        ]
        if not free:
            problems.append("Les rotations ne tiennent pas dans les limites de rotations et de temps de travail.")
            break
        i = min(free, key=used.__getitem__)
        trucks[i].append(trip)
        used[i] += t
    return trucks, problems


def optimise(df, km, mins, p, seconds=6):
    """Shortest daily plan. Returns (trucks, None) or (None, reason).

    Every possible stop set (up to 4 customers) gets its best visiting order, then an integer model picks how many
    times each set is driven and how much each customer receives. CP-SAT proves the optimum for the report data.
    A stop delivers at least MIN_DROP m³ (or the full demand if smaller)."""
    if (df.accessible == 0).any():
        return None, "Au moins un client est marqué inaccessible aux citernes."
    fleet = p["trucks"] * p["rotations"] * p["capacity"]
    if df.demand.sum() > fleet + 1e-9:
        return None, f"La demande ({df.demand.sum():g} m³) dépasse la capacité de la flotte ({fleet:g} m³)."

    need = {i: round(d * 100) for i, d in enumerate(df.demand, 1)}  # 0.01 m³
    cap = round(p["capacity"] * 100)
    drop = {i: min(MIN_DROP * 100, d, cap) for i, d in need.items()}
    minutes = lambda t: measure(t, km, mins, p)[1]
    routes = []
    for size in range(1, (4 if len(need) <= 9 else 3) + 1):
        for group in combinations(need, size):
            if sum(drop[i] for i in group) <= cap:
                best = min(permutations(group), key=lambda t: (measure(t, km, mins, p)[0], t))
                if minutes(best) <= p["hours"] * 60:
                    routes.append(best)

    m = cp_model.CpModel()
    slots = p["trucks"] * p["rotations"]
    n = [m.new_int_var(0, slots, f"n{r}") for r in range(len(routes))]
    q = {(r, i): m.new_int_var(0, need[i], f"q{r}_{i}") for r, t in enumerate(routes) for i in t}
    for r, t in enumerate(routes):
        m.add(sum(q[r, i] for i in t) <= cap * n[r])
        for i in t:
            m.add(q[r, i] >= drop[i] * n[r])
            m.add(q[r, i] <= cap * n[r])
    for i, d in need.items():
        m.add(sum(q[r, i] for r, t in enumerate(routes) if i in t) == d)
    m.add(sum(n) <= slots)
    m.add(sum(math.ceil(minutes(t)) * n[r] for r, t in enumerate(routes)) <= int(p["trucks"] * p["hours"] * 60) + slots)
    # distance first (metres), then fewer stops
    m.minimize(sum((round(measure(t, km, mins, p)[0] * 1000) * 10 + len(t)) * n[r] for r, t in enumerate(routes)))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_workers = 4
    solver.parameters.random_seed = 1
    if solver.solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None, "Aucun plan ne respecte les heures de travail et les rotations."

    trips = []
    for r, t in enumerate(routes):
        for _ in range(k := solver.value(n[r])):
            trips.append(Trip(t, {i: solver.value(q[r, i]) / 100 / k for i in t}))
    trucks = share(trips, km, mins, p)
    if not trucks:
        return None, "Les rotations ne tiennent pas dans la journée : ajoutez un camion ou des heures."
    return arrange(trucks, km, mins, p), None


def share(trips, km, mins, p):
    """Split trips between trucks with the earliest common finish, or None if the day is too short."""
    time = [math.ceil(measure(t, km, mins, p)[1]) for t in trips]
    m, trucks = cp_model.CpModel(), range(p["trucks"])
    x = {(i, k): m.new_bool_var("") for i in range(len(trips)) for k in trucks}
    end = m.new_int_var(0, int(p["hours"] * 60), "end")
    for i in range(len(trips)):
        m.add_exactly_one(x[i, k] for k in trucks)
    for k in trucks:
        m.add(sum(x[i, k] for i in range(len(trips))) <= p["rotations"])
        m.add(sum(time[i] * x[i, k] for i in range(len(trips))) <= end)
    m.minimize(end)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 3
    solver.parameters.random_seed = 1
    if solver.solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    return [[t for i, t in enumerate(trips) if solver.value(x[i, k])] for k in trucks]


def arrange(trucks, km, mins, p):
    """Give trips to trucks in a stable, readable way: short trips on the first trucks, long ones on the last.
    Total distance is unchanged. Keeps the input if the new split breaks a limit."""
    trips = sorted((t for ts in trucks for t in ts), key=lambda t: (measure(t, km, mins, p)[0], list(t)))
    n, out, i = len(trucks), [], 0
    for k in range(n):
        size = math.ceil((len(trips) - i) / (n - k))
        out.append(sorted(trips[i:i + size], key=lambda t: -len(t)))  # most customers first
        i += size
    fits = all(len(ts) <= p["rotations"] and sum(measure(t, km, mins, p)[1] for t in ts) <= p["hours"] * 60 for ts in out)
    return out if fits else trucks


def kpis(trucks, km, mins, volume, p):
    values = [measure(t, km, mins, p) for truck in trucks for t in truck]
    dist = sum(v[0] for v in values)
    fuel = dist * p["l_per_km"]
    used = sum(bool(t) for t in trucks)
    costs = {
        "Carburant": fuel * p["diesel"],
        "Maintenance": dist * p["maint"],
        "Chauffeurs": used * p["driver"],
        "Coût fixe flotte": p["trucks"] * p["fixed"],
        "Pompage": p["pump_kw"] * p["pump_h"] * p["kwh"],
    }
    total = sum(costs.values())
    return {
        "Distance (km)": dist,
        "Temps cumulé (h)": sum(v[1] for v in values) / 60,
        "Rotations": len(values),
        "Camions utilisés": used,
        "Carburant (L)": fuel,
        "CO₂ transport (kg)": fuel * p["ef"],
        "Coût (MAD/j)": total,
        "MAD/m³": total / volume,
        "Coût annuel (MAD)": total * p["days"],
    }, costs


def timetable(trucks, km, mins, p):
    """Hour by hour plan. Travel times are raised by truck_factor; trucks queue for the loading bays.
    Returns one row per phase: truck, rotation, phase, place, start, end (minutes), m3."""
    leg = lambda a, b: math.ceil(mins[a][b] * p["truck_factor"])
    start = p["start_h"] * 60
    bays = [start] * int(p["bays"])
    clock = [start] * len(trucks)
    left = [list(t) for t in trucks]
    rows = []
    while any(left):
        k = min((i for i in range(len(left)) if left[i]), key=clock.__getitem__)
        trip, rot = left[k].pop(0), len(trucks[k]) - len(left[k])
        b = min(range(len(bays)), key=bays.__getitem__)
        t = max(clock[k], bays[b])
        bays[b] = end = t + p["load_min"]
        add = lambda phase, place, s, e, m3=0.0: rows.append(
            dict(truck=k + 1, rotation=rot, phase=phase, place=place, start=s, end=e, m3=m3))
        add("Chargement", 0, t, end, sum(trip.qty.values()))
        t, here = end, 0
        for node in trip:
            add("Trajet", node, t, t + leg(here, node))
            t += leg(here, node)
            add("Dépotage", node, t, t + p["unload_min"], trip.qty[node])
            t, here = t + p["unload_min"], node
        add("Trajet", 0, t, t + leg(here, 0))
        clock[k] = t + leg(here, 0)
    return rows


def hhmm(m):
    return f"{int(m) // 60:02d} h {int(m) % 60:02d}"


def spans(rows):
    """Minutes between first loading and last return, per truck."""
    out = {}
    for k in sorted({r["truck"] for r in rows}):
        mine = [r for r in rows if r["truck"] == k]
        out[k] = max(r["end"] for r in mine) - min(r["start"] for r in mine)
    return out


def tank_need(rows, feed):
    """Largest cumulative gap between loadings and a constant feed (m³), from the first loading."""
    loads = [r for r in rows if r["phase"] == "Chargement"]
    t0, worst = min(r["start"] for r in loads), 0.0
    for end in sorted(r["end"] for r in loads):
        out = sum(r["m3"] for r in loads if r["end"] <= end)
        worst = max(worst, out - feed * (end - t0) / 60)
    return worst


def tank_levels(rows, feed, tank, hours=10):
    """Minute by minute level, tank full at the first loading."""
    loads = [r for r in rows if r["phase"] == "Chargement"]
    t0, level, out = min(r["start"] for r in loads), float(tank), []
    for m in range(int(t0), int(t0 + hours * 60) + 1):
        out.append((m, level))
        flow = sum(r["m3"] / (r["end"] - r["start"]) for r in loads if r["start"] <= m < r["end"])
        level = min(tank, level + feed / 60 - flow)
    return out


def client_tank(demand, p):
    need = demand * p["client_days"]
    return next((s for s in TANK_SIZES if s >= need), math.ceil(need / 10) * 10)


def sensitivity(df, km, mins, p, seconds=3):
    """Scenarios of the report, each one re-optimised."""
    def demand(factor=1.0, **fixed):
        d = df.assign(demand=df.demand * factor)
        for ref, v in fixed.items():
            d.loc[d.id == ref, "demand"] = v
        return d
    cases = [("Cas de base", df, {}), ("Demande +20 %", demand(1.2), {}), ("Demande +25 %", demand(1.25), {}),
             ("Demande +25 %, 3 camions", demand(1.25), dict(trucks=3)),
             ("Diesel +20 %", df, dict(diesel=p["diesel"] * 1.2)), ("Un camion en panne", df, dict(trucks=p["trucks"] - 1))]
    if (df.id == "R1").any():
        cases += [("Béton à 450 L/m³ (R1 = 45 m³/j)", demand(R1=45.0), {}), ("Gâchage exclu (R1 = 12 m³/j)", demand(R1=12.0), {})]
    out = []
    for name, d, change in cases:
        q = {**p, **change}
        row = {"Scénario": name, "Demande (m³/j)": d.demand.sum()}
        trucks, why = optimise(d, km, mins, q, seconds) if q["trucks"] >= 1 else (None, "Aucun camion disponible.")
        if trucks:
            k, _ = kpis(trucks, km, mins, d.demand.sum(), q)
            row |= {"Faisable": "Oui", "Rotations": k["Rotations"], "Distance (km)": k["Distance (km)"],
                    "Coût (MAD/j)": k["Coût (MAD/j)"], "MAD/m³": k["MAD/m³"], "Remarque": ""}
        else:
            row |= {"Faisable": "Non", "Remarque": why}
        out.append(row)
    return pd.DataFrame(out)
