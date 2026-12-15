import math
from html import escape

import folium, pandas as pd, plotly.graph_objects as go, streamlit as st
from streamlit_folium import st_folium
import core

NAVY, GOLD, GREY, BLUE = "#123254", "#B8892B", "#CBD3DB", "#2F6DB5"
TRIP_COLORS = ["#2F6DB5", "#2A9D8F", "#8E5EA2", "#C8553D", "#E0A030", "#5F7A3A", "#8A4B2D", "#4A4E69", "#B56576"]
PLANS = ("Optimisé", "Par zone", "Initial")

st.set_page_config(page_title="Eaux usées traitées, Marrakech", page_icon="💧", layout="wide",
                   initial_sidebar_state="collapsed")


def num(x, d=2):
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def chart(fig, height, legend=True):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=30 if legend else 8, b=8), font=dict(size=14, color="#222"),
                      plot_bgcolor="white", legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0), separators=", ",
                      dragmode=False)
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False, "scrollZoom": False})


def tiles(items):
    """Key figures on one row, two per row on a phone."""
    st.markdown("<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:2px 0 10px'>" + "".join(
        f"<div style='border:1px solid #E1E5EA;border-radius:8px;padding:8px 12px'><div style='font-size:14px;color:#4A5563'>{escape(a)}</div>"
        f"<div style='font-size:24px;font-weight:600;color:{NAVY};white-space:nowrap'>{escape(b)}</div></div>" for a, b in items) + "</div>",
        unsafe_allow_html=True)


def m3(x):
    return f"{num(x, 0 if round(x, 1) == round(x) else 1)} m³"


def reset():
    for key in list(st.session_state):
        del st.session_state[key]


# ---------------------------------------------------------------- données propres à chaque visiteur
if "clients" not in st.session_state:
    st.session_state.clients, st.session_state.version = core.sample(), 0

st.header("Livrer les eaux usées traitées de Marrakech")
st.write("Changez la demande ou la flotte : l'application recalcule les tournées, les horaires et les coûts.")

# ---------------------------------------------------------------- réglages principaux
p = dict(core.DEFAULTS)
with st.container(border=True):
    a, b, c, d = st.columns(4)
    factor = a.slider("Variation de la demande", -50, 100, 0, 5, format="%d %%", key="factor")
    p["trucks"] = b.slider("Camions", 1, 5, p["trucks"], key="trucks")
    p["capacity"] = c.select_slider("Citerne (m³)", [10, 15, 20, 25, 30], p["capacity"], key="capacity")
    p["diesel"] = d.number_input("Gazole (MAD/L)", 0.0, 50.0, p["diesel"], 0.5, key="diesel")

ADVANCED = {
    "Travail et horaires": dict(rotations=("Rotations max. par camion", 1, 8), hours=("Heures de travail par jour", 1.0, 24.0),
                                start_h=("Début de journée (h)", 0.0, 14.0), load_min=("Chargement (min)", 1, 120),
                                unload_min=("Dépotage (min)", 1, 120), bays=("Postes de chargement", 1, 5),
                                truck_factor=("Coefficient poids lourds", 1.0, 4.0)),
    "Réservoir et cuves": dict(feed=("Débit d'alimentation (m³/h)", 0.5, 200.0), tank=("Volume du réservoir (m³)", 10.0, 1000.0),
                               reserve=("Réserve (m³)", 0.0, 200.0), client_days=("Autonomie des cuves clients (jours)", 1.0, 10.0),
                               ceiling=("Plafond d'approvisionnement (m³/j)", 1.0, 5000.0)),
    "Coûts": dict(l_per_km=("Consommation (L/km)", 0.0, 2.0), maint=("Maintenance (MAD/km)", 0.0, 50.0),
                  driver=("Chauffeur (MAD/j)", 0, 5000), fixed=("Coût fixe (MAD/camion/j)", 0, 10000),
                  pump_kw=("Pompe (kW)", 0.0, 200.0), pump_h=("Pompage (h/j)", 0.0, 24.0), kwh=("Électricité (MAD/kWh)", 0.0, 10.0),
                  days=("Jours d'exploitation par an", 1, 366), ef=("kg CO₂ par litre", 0.0, 5.0)),
}
with st.sidebar:
    st.header("Réglages avancés")
    for group, fields in ADVANCED.items():
        with st.expander(group):
            for key, (label, lo, hi) in fields.items():
                p[key] = st.number_input(label, min_value=lo, max_value=hi, value=p[key], key=key)
    st.button("Revenir aux valeurs du rapport", on_click=reset, use_container_width=True)

# Les clients sont édités dans leur onglet, plus bas, mais servent aux calculs : on réserve d'abord la place.
status = st.empty()
kpi_area = st.container()
t_map, t_plan, t_tank, t_cost, t_cli, t_more = st.tabs(["Tournées", "Horaires", "Réservoir", "Coûts", "Clients", "Analyses"])

with t_cli:
    st.caption("Vos modifications restent dans votre session : elles ne changent rien pour les autres utilisateurs.")
    edited = st.data_editor(
        st.session_state.clients, num_rows="dynamic", use_container_width=True, hide_index=True,
        key=f"editor{st.session_state.version}",
        column_config={"id": "Réf.", "name": "Entreprise", "zone": "Zone",
                       "lat": st.column_config.NumberColumn("Latitude", format="%.6f"),
                       "lon": st.column_config.NumberColumn("Longitude", format="%.6f"),
                       "demand": st.column_config.NumberColumn("Demande (m³/j)", min_value=0.0),
                       "accessible": st.column_config.CheckboxColumn("Accès citerne", default=True)})

if error := core.validate(edited):
    status.error(f"Clients à corriger : {error}")
    st.stop()

df = edited.reset_index(drop=True).assign(demand=lambda x: x.demand * (1 + factor / 100))
points = [core.STEP] + list(zip(df.lat, df.lon))
volume, fleet = float(df.demand.sum()), p["trucks"] * p["rotations"] * p["capacity"]
ids = ["STEP", *df.id.astype(str)]

# ---------------------------------------------------------------- calculs
road = st.cache_data(show_spinner=False, ttl=6 * 3600, max_entries=200)(core.road)
optimise = st.cache_data(show_spinner=False, ttl=6 * 3600, max_entries=200)(core.optimise)
try:
    (km, mins), source = road(points)
except Exception:
    status.error("Distances routières indisponibles pour ces coordonnées. Vérifiez-les, ou réessayez dans une minute.")
    st.stop()

plans, problems = {}, {}
with status, st.spinner("Calcul des tournées…"):
    for name, zone in (("Initial", False), ("Par zone", True)):
        trucks, issues = core.schedule(core.sequential(df, p, zone), km, mins, p)
        if not issues and not (df.accessible == 0).any():
            plans[name] = trucks
    best, reason = optimise(df, km, mins, p)
if best:
    plans["Optimisé"] = best
results, costs = {}, {}
for name, trucks in plans.items():
    results[name], costs[name] = core.kpis(trucks, km, mins, volume, p)
rows = core.timetable(best, km, mins, p) if best else []

# ---------------------------------------------------------------- réponse en une phrase
if not best:
    if volume > fleet:
        need = math.ceil(volume / (p["rotations"] * p["capacity"]))
        status.error(f"**Flotte insuffisante.** Il faut livrer {num(volume, 0)} m³/j et la flotte peut en transporter {num(fleet, 0)}. "
                     f"Il faudrait au moins {need} camions de {p['capacity']} m³.")
    else:
        status.error(f"**Pas de solution.** {reason}")
else:
    k, late = results["Optimisé"], max(core.spans(rows).values()) > p["hours"] * 60
    text = (f"**{k['Camions utilisés']} camion{'s' if k['Camions utilisés'] > 1 else ''} pour livrer {num(volume, 0)} m³ par jour**, "
            f"en {k['Rotations']} rotations. Dernier retour à {core.hhmm(max(r['end'] for r in rows))}.")
    if volume > p["ceiling"]:
        status.warning(text + f" Attention : la demande dépasse le plafond d'approvisionnement de {num(p['ceiling'], 0)} m³/j.")
    elif late:
        status.warning(text + f" Attention : un camion dépasse {num(p['hours'], 0)} h de travail.")
    elif volume == fleet:
        status.warning(text + " Attention : aucune rotation de réserve.")
    else:
        status.success(text)
    with kpi_area:
        tiles([("Coût par m³", f"{num(k['MAD/m³'])} MAD"), ("Coût par jour", f"{num(k['Coût (MAD/j)'], 0)} MAD"),
               ("Distance par jour", f"{num(k['Distance (km)'], 1)} km"), ("CO₂ par jour", f"{num(k['CO₂ transport (kg)'], 1)} kg")])


def ready():
    if not best:
        st.info("Ajustez la flotte ou la demande pour afficher un résultat.")
    return bool(best)


# ---------------------------------------------------------------- tournées
with t_map:
    if ready():
        online = source == "OSRM en direct"
        a, b = st.columns([2, 1])
        choice = a.radio("Plan", [x for x in PLANS if x in plans], horizontal=True, key="plan",
                         help="Initial : clients servis dans l'ordre. Par zone : clients regroupés par quartier. Optimisé : distance minimale.")
        view = b.radio("Affichage", ["Carte", "Schéma"], index=0 if online else 1, horizontal=True, key="view")
        lines, table = [], []
        for i, trips in enumerate(plans[choice]):
            for j, t in enumerate(trips):
                path = [points[x] for x in [0, *t, 0]]
                try:
                    line, real = road(path, "route", online)[0], True
                except Exception:
                    line, real = path, False
                lines.append((TRIP_COLORS[len(lines) % len(TRIP_COLORS)], f"Camion {i + 1}, rotation {j + 1}", line, real))
                table.append({"Camion": i + 1, "Rotation": j + 1, "Itinéraire": " → ".join(ids[x] for x in [0, *t, 0]),
                              "Livraisons": ", ".join(f"{ids[x]} : {m3(t.qty[x])}" for x in t),
                              "Distance": f"{num(core.measure(t, km, mins, p)[0])} km"})
        if view == "Schéma":
            fig = go.Figure()
            for color, label, line, _ in lines:
                fig.add_scatter(x=[q[1] for q in line], y=[q[0] for q in line], mode="lines", line=dict(color=color, width=3), name=label, hoverinfo="name")
            fig.add_scatter(x=df.lon, y=df.lat, mode="markers+text", text=[f"<b>{escape(x)}</b>" for x in ids[1:]], textposition="middle right",
                            hovertext=[f"{escape(str(n))} : {m3(d)}/j" for n, d in zip(df.name, df.demand)], hoverinfo="text", showlegend=False,
                            marker=dict(size=10 + df.demand.clip(upper=100) ** 0.5 * 2.5, color=NAVY, opacity=1, line=dict(color="white", width=2)))
            fig.add_scatter(x=[core.STEP[1]], y=[core.STEP[0]], mode="markers+text", text=["<b>STEP</b>"], textposition="middle left",
                            marker=dict(size=18, symbol="square", color=GOLD), showlegend=False, hoverinfo="text")
            fig.update_yaxes(scaleanchor="x", scaleratio=1 / 0.851, visible=False)
            fig.update_xaxes(visible=False)
            chart(fig, 520)
        else:
            fmap = folium.Map(location=core.STEP, zoom_start=12)
            for color, label, line, real in lines:
                folium.PolyLine(line, color=color, weight=5, opacity=0.85, dash_array=None if real else "6 8", tooltip=label).add_to(fmap)
            for ref, name, (lat, lon), dem in zip(ids[1:], df.name, points[1:], df.demand):
                tip = f"{escape(ref)} {escape(str(name))} : {m3(dem)}/j"
                folium.CircleMarker((lat, lon), radius=5 + min(dem, 100) ** 0.5 * 1.8, color="white", weight=2, fill=True,
                                    fill_color=NAVY, fill_opacity=0.9, tooltip=tip).add_to(fmap)
                folium.Marker((lat, lon), icon=folium.DivIcon(icon_anchor=(-19, 10), html=(
                    f"<b style='font-size:13px;color:{NAVY};text-shadow:0 0 3px #fff'>{escape(ref)}</b>"))).add_to(fmap)
            folium.Marker(core.STEP, tooltip="STEP de Marrakech (point de chargement à confirmer)", icon=folium.DivIcon(
                icon_anchor=(26, 12), html=f"<b style='background:{GOLD};color:white;padding:3px 7px;border-radius:4px'>STEP</b>")).add_to(fmap)
            fmap.fit_bounds([[min(q[0] for q in points), min(q[1] for q in points)], [max(q[0] for q in points), max(q[1] for q in points)]], padding=(30, 30))
            st_folium(fmap, use_container_width=True, height=480, returned_objects=[], key=f"map{choice}")
        if not all(x[3] for x in lines):
            st.caption("Tracés simplifiés en ligne droite. Les distances restent routières.")
        st.dataframe(pd.DataFrame(table), hide_index=True, use_container_width=True)

# ---------------------------------------------------------------- horaires
with t_plan:
    if ready():
        fig, seen = go.Figure(), set()
        for r in rows:
            color = {"Chargement": GOLD, "Trajet": GREY, "Dépotage": NAVY}[r["phase"]]
            fig.add_bar(y=[f"Camion {r['truck']}"], x=[r["end"] - r["start"]], base=[r["start"]], orientation="h",
                        marker=dict(color=color, line=dict(color="white", width=1)), width=0.55, name=r["phase"],
                        legendgroup=r["phase"], showlegend=r["phase"] not in seen,
                        text=ids[r["place"]] if r["phase"] == "Dépotage" else "", textposition="inside",
                        insidetextanchor="middle", textangle=0, textfont=dict(color="white", size=13),
                        hovertemplate=f"{r['phase']} {escape(ids[r['place']])}<br>{core.hhmm(r['start'])} – {core.hhmm(r['end'])}<extra></extra>")
            seen.add(r["phase"])
        lo, hi = min(r["start"] for r in rows), max(r["end"] for r in rows)
        ticks = list(range(int(lo // 60) * 60, int(hi // 60 + 2) * 60, 60))
        fig.update_xaxes(range=[lo - 5, hi + 10], tickvals=ticks, ticktext=[f"{t // 60} h" for t in ticks], gridcolor="#E9ECEF")
        fig.update_yaxes(autorange="reversed")
        fig.update_layout(barmode="overlay")
        chart(fig, 110 + 75 * len({r["truck"] for r in rows}))
        plan = []
        for r in sorted(rows, key=lambda x: x["start"]):
            if r["phase"] != "Trajet":
                plan.append({"Heure": f"{core.hhmm(r['start'])} – {core.hhmm(r['end'])}", "Camion": r["truck"], "Rotation": r["rotation"],
                             "Action": "Chargement à la STEP" if r["phase"] == "Chargement" else f"Livraison {ids[r['place']]} – {df.name[r['place'] - 1]}",
                             "Volume": m3(r["m3"])})
        plan = pd.DataFrame(plan)
        st.dataframe(plan, hide_index=True, use_container_width=True, height=38 + 35 * len(plan))
        st.download_button("Télécharger le planning (CSV)", plan.to_csv(index=False, sep=";").encode("utf-8-sig"), "planning.csv")

# ---------------------------------------------------------------- réservoir
with t_tank:
    if ready():
        need = core.tank_need(rows, p["feed"]) + p["reserve"]
        if p["tank"] >= need:
            st.success(f"Le réservoir de {num(p['tank'], 0)} m³ suffit : il en faut au moins {num(need, 1)}, réserve comprise.")
        else:
            st.error(f"Le réservoir de {num(p['tank'], 0)} m³ est trop petit : il faut au moins {num(need, 1)} m³, réserve comprise.")
        if p["feed"] * 24 < volume - 1e-6:
            st.error("Le débit d'alimentation ne reconstitue pas la demande en 24 h.")
        levels = core.tank_levels(rows, p["feed"], p["tank"])
        fig = go.Figure(go.Scatter(x=[a for a, _ in levels], y=[b for _, b in levels], line=dict(color=BLUE, width=3),
                                   hovertemplate="%{y:.0f} m³<extra></extra>"))
        fig.add_hline(y=p["reserve"], line=dict(color="#888", dash="dash"), annotation_text="Réserve")
        ticks = [a for a, _ in levels if a % 60 == 0]
        fig.update_xaxes(tickvals=ticks, ticktext=[f"{t // 60} h" for t in ticks], gridcolor="#E9ECEF")
        fig.update_yaxes(title="Niveau (m³)", rangemode="tozero", gridcolor="#E9ECEF")
        chart(fig, 340, legend=False)
        st.caption("Le débit, le volume et la réserve se changent dans les réglages avancés (flèche en haut à gauche).")

# ---------------------------------------------------------------- coûts
with t_cost:
    if ready():
        st.subheader("D'où vient le coût")
        c, total = costs["Optimisé"], results["Optimisé"]["Coût (MAD/j)"]
        order = sorted(c, key=c.get)
        fig = go.Figure(go.Bar(x=[c[i] for i in order], y=order, orientation="h", marker_color=NAVY, cliponaxis=False,
                               text=[f"{num(c[i], 0)} MAD" for i in order], textposition="outside", hoverinfo="skip"))
        fig.update_xaxes(visible=False, range=[0, max(c.values()) * 1.3])
        chart(fig, 260, legend=False)
        st.subheader("Face à l'eau du réseau")
        price = st.number_input("Prix de l'eau du réseau (MAD/m³)", 0.0, 100.0, 8.88, 0.5, key="price",
                                help="Repères : 6,45 à Agadir et 8,88 à Rabat. Le tarif de Marrakech est à demander à la SRM.")
        gap = results["Optimisé"]["MAD/m³"] - price
        st.write(f"L'eau livrée coûte **{num(abs(gap))} MAD/m³ de {'plus' if gap > 0 else 'moins'}** que l'eau du réseau, "
                 f"soit {num(abs(gap) * volume * p['days'], 0)} MAD par an. Le prix de l'eau traitée et les investissements ne sont pas inclus.")
        st.subheader("Les trois plans")
        cols = [x for x in ("Initial", "Par zone", "Optimisé") if x in results]
        keep = ["Distance (km)", "Temps cumulé (h)", "Rotations", "Carburant (L)", "CO₂ transport (kg)", "Coût (MAD/j)", "MAD/m³", "Coût annuel (MAD)"]
        st.table(pd.DataFrame({x: {i: num(results[x][i], 0 if i == "Rotations" else 2) for i in keep} for x in cols}))

# ---------------------------------------------------------------- clients : cuves et fichiers
with t_cli:
    st.subheader("Cuve conseillée chez chaque client")
    st.dataframe(pd.DataFrame({"Client": [f"{i} – {n}" for i, n in zip(ids[1:], df.name)], "Demande (m³/j)": df.demand.round(1),
                               "Distance STEP (km)": [round(km[0][i], 2) for i in range(1, len(ids))],
                               "Cuve (m³)": [core.client_tank(d, p) for d in df.demand]}), hide_index=True, use_container_width=True)
    with st.expander("Enregistrer ou charger une liste de clients"):
        st.download_button("Télécharger mes clients (CSV)", edited.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"), "clients.csv")
        file = st.file_uploader("Charger un fichier CSV", type="csv")
        if file and st.button("Remplacer la liste"):
            try:
                st.session_state.clients = core.read_csv(file)
                st.session_state.version += 1
                st.rerun()
            except ValueError as e:
                st.error(str(e))

# ---------------------------------------------------------------- analyses
with t_more:
    st.subheader("Et si la situation change ?")
    st.write("L'application recalcule huit situations, par exemple une hausse de la demande ou un camion en panne.")
    inputs = repr((sorted(p.items()), df.to_dict("list")))
    if st.button("Lancer l'analyse", type="primary"):
        with st.spinner("Calcul en cours…"):
            st.session_state.sens = (inputs, core.sensitivity(df, km, mins, p))
    if "sens" in st.session_state:
        if st.session_state.sens[0] != inputs:
            st.info("Les réglages ont changé : relancez l'analyse.")
        else:
            s = st.session_state.sens[1]
            show = lambda col, d: [num(v, d) if pd.notna(v) else "–" for v in s[col]]
            st.table(pd.DataFrame({"Situation": s["Scénario"], "Possible": s["Faisable"], "Rotations": show("Rotations", 0),
                                   "Distance (km)": show("Distance (km)", 1), "Coût (MAD/m³)": show("MAD/m³", 2)}).set_index("Situation"))
    st.subheader("Citernes, réservoir central ou canalisation ?")
    st.write("Notes de 1 (défavorable) à 5 (favorable). Changez les poids et les notes pour tester le choix.")
    grid = st.data_editor(pd.DataFrame(
        [("Investissement initial", 20, 4, 3, 1), ("Flexibilité", 15, 5, 3, 2), ("Coût par m³ à 100 m³/j", 25, 4, 2, 1),
         ("Délai de mise en œuvre", 15, 4, 2, 1), ("Pertes et risques qualité", 10, 3, 2, 4),
         ("Émissions de transport", 5, 2, 3, 5), ("Capacité d'évolution", 10, 3, 4, 4)],
        columns=["Critère", "Poids (%)", "Citernes", "Réservoir", "Canalisation"]), hide_index=True, use_container_width=True,
        disabled=["Critère"], key="grid", column_config={
            "Poids (%)": st.column_config.NumberColumn(min_value=0, max_value=100),
            **{n: st.column_config.NumberColumn(min_value=1, max_value=5) for n in ("Citernes", "Réservoir", "Canalisation")}})
    if grid.isna().any().any() or grid["Poids (%)"].sum() <= 0:
        st.error("Remplissez toutes les cases, avec au moins un poids positif.")
    else:
        score = {n: (grid[n] * grid["Poids (%)"]).sum() / grid["Poids (%)"].sum() for n in ("Citernes", "Réservoir", "Canalisation")}
        tiles([(n, f"{num(v)} / 5") for n, v in score.items()])
        st.write(f"Meilleure note : **{max(score, key=score.get).lower()}**.")

st.divider()
st.caption(f"Projet étudiant, EMSI Marrakech. Les demandes sont des estimations à confirmer par audit, et les entreprises citées n'ont pas "
           f"confirmé leur participation. Distances : {source}. Usages alimentaires exclus (loi n° 36-15).")
