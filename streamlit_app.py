"""Entry point principal do GTFS Studio (Streamlit >= 1.61)."""

from __future__ import annotations

import streamlit as st

from ui.shell import render_sidebar_context, render_top_shell

st.set_page_config(
    page_title="GTFS Studio — Engenharia, Validação e OS",
    page_icon=":material/directions_bus:",
    layout="wide",
    initial_sidebar_state="expanded",
)

ctx = render_sidebar_context()

page = st.navigation(
    {
        "Workspace": [
            st.Page(
                "app_pages/p1_central_estudo.py",
                title="Central do estudo",
                icon=":material/space_dashboard:",
                default=True,
            ),
        ],
        "Engenharia e dados": [
            st.Page(
                "app_pages/p2_estudio_qh.py",
                title="Estúdio de quadros horários",
                icon=":material/schedule:",
            ),
            st.Page(
                "app_pages/p3_engenharia_gtfs.py",
                title="Engenharia e fusão GTFS",
                icon=":material/build_circle:",
            ),
            st.Page(
                "app_pages/p4_lab_geoespacial.py",
                title="Laboratório geoespacial",
                icon=":material/map:",
            ),
            st.Page(
                "app_pages/p7_rua_a_rua.py",
                title="Rua a Rua (logradouros)",
                icon=":material/signpost:",
            ),
        ],
        "Operação, frota e qualidade": [
            st.Page(
                "app_pages/p5_fabrica_os.py",
                title="Partidas e fábrica de OS",
                icon=":material/fact_check:",
            ),
            st.Page(
                "app_pages/p8_frota_bigquery.py",
                title="Frota, GPS e BigQuery",
                icon=":material/commute:",
            ),
            st.Page(
                "app_pages/p6_validacao_retificacao.py",
                title="Validação e retificação",
                icon=":material/verified:",
            ),
        ],
    },
    position="sidebar",
)

render_top_shell(ctx, page.title, page.icon)
page.run()
