import pandas as pd, plotly.graph_objects as go, streamlit as st

import core, impact
from ui import BLUE, GOLD, GREEN, GREY, NAVY, chart, m3, num, tiles

WATER = {"Eau du réseau actuel": impact.NETWORK, "Eau dessalée (mix Ember)": impact.DESAL, "Eau dessalée (mix ONEE)": impact.DESAL_ONEE}
PUMP = {"12,5 kWh/j (chargement seul)": impact.PUMP_LOAD, "30 kWh/j (volet supply chain)": impact.PUMP_REPORT}
GRID = {"0,577 kg/kWh (Ember)": impact.GRID_EMBER, "0,708 kg/kWh (ONEE)": impact.GRID_ONEE}
CHOICES = dict(water=WATER, pump=PUMP, grid=GRID)
NAMES = {row[0]: f"{row[0]} – {row[1]}" for row in core.SAMPLE}


def signed(x, d=2):
    return ("+" if x >= 0 else "−") + num(abs(x), d)


def load(name):
    """Met les réglages du cas choisi dans les champs."""
    for key, value in impact.case(name).items():
        table = CHOICES.get(key)
        st.session_state[f"dd_{key}"] = next(k for k, v in table.items() if v == value) if table else value


routes = st.cache_data(show_spinner=False, max_entries=300)(impact._routes)

st.header("Développement durable : eau et CO₂")
st.write("Suite du projet supply chain. Les mêmes tournées, vues par leur impact : l'eau potable préservée, le CO₂ émis et le CO₂ évité.")
st.page_link("supply_chain.py", label="Voir le volet supply chain", icon=":material/local_shipping:")

# ---------------------------------------------------------------- réglages
if "dd_eco" not in st.session_state:
    load(next(iter(impact.CASES)))
with st.container(border=True):
    st.selectbox("Cas étudié", list(impact.CASES), key="dd_case", on_change=lambda: load(st.session_state.dd_case),
                 help="Chaque cas règle les champs ci-dessous. Vous pouvez ensuite les modifier.")
    a, b, c = st.columns(3)
    a.selectbox("Eau remplacée", list(WATER), key="dd_water", help="L'empreinte de l'eau que les industriels n'utilisent plus.")
    b.slider("Éco-conduite (gazole économisé)", 0, 15, step=1, format="%d %%", key="dd_eco", help="Baisse de la consommation de gazole.")
    c.slider("Variation de la demande", -50, 20, step=5, format="%d %%", key="dd_demand")
    st.toggle("Canalisation pour la grappe Sidi Ghanem (R2, R3, R5)", key="dd_pipe")
    with st.expander("Autres hypothèses"):
        st.multiselect("Clients servis", impact.ALL, format_func=NAMES.get, key="dd_clients", placeholder="Choisir")
        a, b = st.columns(2)
        a.selectbox("Énergie de pompage, pour 100 m³/j", list(PUMP), key="dd_pump")
        b.selectbox("Mix électrique marocain", list(GRID), key="dd_grid")
        a.slider("Jours d'activité par an", 200, 312, key="dd_days")
        b.slider("Prix du gazole", -10, 40, step=5, format="%d %%", key="dd_diesel")
        a.slider("Appui Art. 68 (part du coût prise en charge)", 0, 50, step=5, format="%d %%", key="dd_support")

s = {k: CHOICES[k][st.session_state[f"dd_{k}"]] if k in CHOICES else st.session_state[f"dd_{k}"] for k in impact.BASE}
try:
    with st.spinner("Calcul des tournées…"):
        r = impact.evaluate(s, routes)
except ValueError as e:
    st.warning(str(e))
    st.stop()

# ---------------------------------------------------------------- réponse en une phrase
water = f"**{num(r['water_year'], 0)} m³ d'eau potable préservés par an**"
if r["net"] >= 0:
    st.success(f"{water}, et un gain net de {num(r['net_year'])} t de CO₂ par an face à l'eau remplacée.")
else:
    st.warning(f"{water}, mais le projet émet {num(-r['net_year'])} t de CO₂ par an de plus que l'eau remplacée. "
               f"Le bilan devient positif si cette eau dépasse {num(r['per_m3'])} kg de CO₂ par m³.")
tiles([("Eau préservée par an", f"{num(r['water_year'], 0)} m³"), ("CO₂ émis par jour", f"{num(r['emitted'], 1)} kg"),
       ("CO₂ évité, transport", f"{num(r['saved'], 1)} kg/j"), ("Bilan CO₂ net", f"{signed(r['net_year'])} t/an")])

t_co2, t_cases, t_cost, t_src = st.tabs(["Bilan CO₂", "Comparer les cas", "Eau, flotte et coût", "Sources"])

# ---------------------------------------------------------------- CO₂
with t_co2:
    st.subheader("Émissions par jour")
    bars = [("Transport, plan initial", r["first"], GREY), ("Transport de ce cas", r["transport"], NAVY),
            ("Pompage", r["pumping"], GOLD), ("Eau remplacée (évité)", r["replaced"], GREEN)]
    fig = go.Figure(go.Bar(x=[x[1] for x in bars], y=[x[0] for x in bars], orientation="h", marker_color=[x[2] for x in bars],
                           text=[f"{num(x[1], 1)} kg" for x in bars], textposition="outside", cliponaxis=False, hoverinfo="skip"))
    fig.update_xaxes(visible=False, range=[0, max(x[1] for x in bars) * 1.3])
    fig.update_yaxes(autorange="reversed")
    chart(fig, 260, legend=False)
    st.write(f"Le projet émet {num(r['per_m3'])} kg de CO₂ par m³ livré, soit {num(r['emitted_year'])} t par an. "
             f"Par rapport au plan initial, le transport évite {num(r['saved_year'])} t par an.")
    st.caption("Bilan net = CO₂ de l'eau remplacée − (transport + pompage). Le CO₂ évité sur le transport est déjà compté dans le bilan net.")

# ---------------------------------------------------------------- comparaison
with t_cases:
    st.subheader("Bilan CO₂ net de chaque cas")
    with st.spinner("Calcul des cas…"):
        table = {name: impact.evaluate(impact.case(name), routes) for name in impact.CASES}
    nets = [x["net_year"] for x in table.values()]
    span = max(nets) - min(nets)
    fig = go.Figure(go.Bar(x=nets, y=list(table), orientation="h", marker_color=[GREEN if v >= 0 else GOLD for v in nets],
                           text=[signed(v, 1) for v in nets], textposition="outside", cliponaxis=False, hoverinfo="skip"))
    fig.update_xaxes(visible=False, range=[min(nets) - span * 0.2, max(nets) + span * 0.2], zeroline=True, zerolinecolor="#888")
    fig.update_yaxes(autorange="reversed", automargin=True)
    chart(fig, 380, legend=False)
    st.caption("En tonnes de CO₂ par an. Vert : le projet évite plus de CO₂ qu'il n'en émet. Ces cas gardent leurs réglages d'origine.")
    st.dataframe(pd.DataFrame([{"Cas": n, "Volume (m³/j)": num(x["volume"], 0), "Distance (km/j)": num(x["km"], 1),
                                "CO₂ émis (kg/j)": num(x["emitted"], 1), "CO₂ par m³ (kg)": num(x["per_m3"]),
                                "Bilan net (t/an)": signed(x["net_year"]), "Coût (MAD/m³)": num(x["cost_m3"])} for n, x in table.items()]),
                 hide_index=True, use_container_width=True)

# ---------------------------------------------------------------- eau, flotte, coût
with t_cost:
    fleet = f"{r['trucks']} camion{'s' if r['trucks'] > 1 else ''}, {r['rotations']} rotations" if r["trucks"] else "Aucun camion"
    tiles([("Usagers équivalents", num(r["users"], 0)), ("Piscines olympiques", num(r["pools"], 1)),
           ("Part du débit de la STEP", f"{num(r['share'])} %"), ("Coût par m³", f"{num(r['cost_m3'])} MAD")])
    st.table(pd.DataFrame({"Valeur": {
        "Flotte": fleet, "Livré par camion": f"{m3(r['truck_m3'])}/j", "Livré par canalisation": f"{m3(r['pipe_m3'])}/j",
        "Distance": f"{num(r['km'])} km/j", "Distance par m³": f"{num(r['km'] / r['volume'])} km", "Gazole": f"{num(r['fuel'])} L/j",
        "Coût par an": f"{num(r['cost_year'], 0)} MAD"}}))
    if s["pipe"]:
        st.info("Le coût ne comprend pas l'investissement de la canalisation.")
    if s["pump"] == impact.PUMP_LOAD:
        st.caption("Le volet supply chain compte 30 kWh/j de pompage : avec cette hypothèse, le cas pilote revient à 16,89 MAD/m³.")

# ---------------------------------------------------------------- sources
with t_src:
    st.write("Chaque donnée est vérifiée dans une source, calculée par l'application, ou posée comme hypothèse à valider sur le terrain.")
    st.dataframe(pd.DataFrame([
        ("Gazole", "2,68 kg CO₂/L", "Vérifié", "Base Empreinte ADEME, combustion directe"),
        ("Mix électrique marocain", "0,577 à 0,708 kg CO₂e/kWh", "Vérifié", "Ember 2025 ; SustainCarbon–ONEE 2024-2025"),
        ("Eau potable du réseau", "0,132 kg CO₂e/m³", "Vérifié", "Base Carbone ADEME, production et distribution hors infrastructures"),
        ("Dessalement par osmose inverse", "3,5 kWh/m³, soit 2,02 kg CO₂e/m³", "Vérifié", "Plage de 3 à 5 kWh/m³ × mix marocain"),
        ("Distances du pilote", "116,23 → 103,66 km/j", "Calculé", "OSRM et OR-Tools, volet supply chain"),
        ("Énergie de pompage", "12,5 ou 30 kWh/j", "À réconcilier", "7,5 kW × 1,67 h (chargement seul) ou × 4 h (rapport initial)"),
        ("Canalisation", "+15 % d'énergie de pompage", "Hypothèse", "À préciser par une étude hydraulique"),
        ("Demande des industriels", "100 m³/j, plafond 150 m³/j", "À valider", "Audit des compteurs, bilan SRM-MS / ABHT, loi n° 36-15"),
        ("Équivalences", "48 m³/an par usager, 2 500 m³ par piscine", "Repère", "ADEME ; bassin olympique"),
    ], columns=["Donnée", "Valeur", "Statut", "Source"]), hide_index=True, use_container_width=True)

st.divider()
st.caption("Projet étudiant, EMSI Marrakech. Les demandes sont des estimations à confirmer par audit, et les entreprises citées n'ont pas "
           "confirmé leur participation. Distances : matrice OSRM du rapport.")
