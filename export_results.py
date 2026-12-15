"""Writes results.json with road data, the three plans and the optimised timetable."""
import json
import core

p = dict(core.DEFAULTS)
df = core.sample()
(km, mins), source = core.road([core.STEP] + list(zip(df.lat, df.lon)))
plans = {
    "Initial": core.schedule(core.sequential(df, p), km, mins, p)[0],
    "Par zone": core.schedule(core.sequential(df, p, True), km, mins, p)[0],
    "Optimisé": core.optimise(df, km, mins, p)[0],
}
out = {"step": core.STEP, "params": p, "source": source, "km": km, "minutes": mins, "plans": {},
       "timetable": core.timetable(plans["Optimisé"], km, mins, p)}
for name, trucks in plans.items():
    out["plans"][name] = {
        "kpis": core.kpis(trucks, km, mins, df.demand.sum(), p)[0],
        "trucks": [[[{"id": df.id.iloc[n - 1], "m3": t.qty[n]} for n in t] for t in ts] for ts in trucks],
    }
with open("results.json", "w", encoding="utf-8") as f:
    json.dump(out, f, indent=1, default=float, ensure_ascii=False)
print("results.json écrit")
