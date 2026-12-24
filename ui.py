"""Affichage commun aux deux volets : couleurs, nombres, graphiques, chiffres clés."""
from html import escape

import streamlit as st

NAVY, GOLD, GREY, BLUE, GREEN = "#123254", "#B8892B", "#CBD3DB", "#2F6DB5", "#2A7F62"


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
