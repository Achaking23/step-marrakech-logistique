"""Point d'entrée : les deux volets du projet, dans une seule application."""
import streamlit as st

st.set_page_config(page_title="Eaux usées traitées, Marrakech", page_icon="💧", layout="wide",
                   initial_sidebar_state="collapsed")

st.navigation([
    st.Page("supply_chain.py", title="Supply chain", icon=":material/local_shipping:", default=True),
    st.Page("developpement_durable.py", title="Développement durable", icon=":material/eco:", url_path="developpement-durable"),
], position="top").run()
