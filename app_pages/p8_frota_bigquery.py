"""Módulo 7 — Frota, GPS e BigQuery (baixar_dados + gerar_frota)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from core.config_store import REPO_ROOT, StudyContext
from core.job_runner import run_pipeline_job
from ui.file_selector import smart_file_input
from ui.viewers import render_csv_inspector, render_kpi_row, section_header

ctx: StudyContext = st.session_state.study_ctx
DADOS_PIPE_DIR = REPO_ROOT / "pipelines" / "dados"
FROTA_PIPE_DIR = REPO_ROOT / "pipelines" / "frota"

ferramenta_fb = st.segmented_control(
    "Bancada BigQuery e dimensionamento de frota",
    [
        ":material/cloud_download: baixar_dados · Viagens apuradas (Subsídio)",
        ":material/commute: gerar_frota · Ciclos GPS & Dimensionamento de frota",
    ],
    default=":material/commute: gerar_frota · Ciclos GPS & Dimensionamento de frota",
    key="fb_tool_sel",
    label_visibility="collapsed",
)

# ==============================================================================
# 1. BAIXAR_DADOS — VIAGENS APURADAS BIGQUERY
# ==============================================================================
if ferramenta_fb and "baixar_dados" in ferramenta_fb:
    section_header(
        "Download diário de viagens apuradas do subsídio SPPO (BigQuery)",
        "Consulta `rj-smtr.projeto_subsidio_sppo.viagem_completa` via basedosdados e exporta arquivos diários .rds e/ou .parquet.",
        badge="baixar_dados",
        icon=":material/cloud_download:",
    )

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            hoje = date.today()
            d_ini = st.date_input("Data inicial (DIA_INICIO)", value=hoje.replace(day=1), key="bd_ini")
            definir_fim = st.toggle("Definir data final manualmente (desmarcado = ontem D-1)", value=True, key="bd_def_fim")
            d_fim = st.date_input("Data final (DIA_FIM_CONFIG)", value=hoje - timedelta(days=1), disabled=not definir_fim, key="bd_fim")
        with c2:
            billing_id = st.text_input("Billing Project ID (GCP)", value="rj-smtr", key="bd_proj")
            pasta_viag = st.text_input("Pasta base de destino", value=f"{ctx.BASE_DADOS}/viagens/sppo", key="bd_out")
            f1, f2 = st.columns(2)
            with f1:
                sal_pq = st.toggle("Salvar .parquet", value=True, key="bd_pq")
            with f2:
                sal_rds = st.toggle("Salvar .rds (R)", value=True, key="bd_rds")

        if st.button("Baixar viagens apuradas do BigQuery", type="primary", icon=":material/cloud_download:", key="btn_bd_run"):
            if not sal_pq and not sal_rds:
                st.error("Ative ao menos um formato de saída (.parquet ou .rds).")
            else:
                cfg_bd = {
                    "DIA_INICIO": d_ini.strftime("%Y-%m-%d"),
                    "DEFINIR_DIA_FIM": definir_fim,
                    "DIA_FIM_CONFIG": d_fim.strftime("%Y-%m-%d"),
                    "BILLING_PROJECT_ID": billing_id,
                    "SALVAR_RDS": sal_rds,
                    "SALVAR_PARQUET": sal_pq,
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "PASTA_SAIDA_BASE": pasta_viag,
                }
                run_pipeline_job(
                    DADOS_PIPE_DIR / "1_baixar_viagens_apuradas_subsidio.py",
                    cfg_bd,
                    modulo="Frota & BigQuery",
                    titulo_job="baixar_dados — Viagens Apuradas",
                )

# ==============================================================================
# 2. GERAR_FROTA — CICLOS GPS (BQ) + SIMULAÇÃO CRONOLÓGICA DE DESPACHO
# ==============================================================================
else:
    section_header(
        "Dimensionamento de frota necessária (GPS real P85 + Simulação de Despacho)",
        "Passo 1 extrai tempos de ciclo reais do GPS (`view_gps_sppo_completo`); Passo 2 simula o despacho minuto a minuto cruzando com as partidas do GTFS.",
        badge="gerar_frota · Passos 1 & 2",
        icon=":material/commute:",
    )

    col_p1, col_p2 = st.columns(2)

    with col_p1:
        with st.container(border=True):
            st.markdown("**:material/query_stats: Passo 1 — Extrair ciclos reais do GPS (BigQuery)**")
            hoje = date.today()
            f_ini = st.date_input("Início do período GPS", value=hoje - timedelta(days=30), key="fr_ini")
            f_fim = st.date_input("Fim do período GPS", value=hoje - timedelta(days=1), key="fr_fim")
            f_tipo_dia = st.segmented_control("Tipo de dia", ["DU", "SAB", "DOM"], default="DU", key="fr_td") or "DU"
            f_proj = st.text_input("Projeto GCP", value="rj-smtr", key="fr_proj")
            f_tab = st.text_input("Tabela/View GPS", value="rj-smtr.monitoramento.view_gps_sppo_completo", key="fr_tab")
            ciclos_out_p = st.text_input(
                "Arquivo de saída (ciclos_medios.parquet)",
                value=f"{ctx.BASE_RESULTADOS}/frota_estimada/ciclos_medios.parquet",
                key="fr_cic_out",
            )

            if st.button("Executar Passo 1 (BigQuery Ciclos)", type="primary", icon=":material/cloud_sync:", key="btn_fr_1", width="stretch"):
                cfg_f1 = {
                    "DATA_INICIO": f_ini.strftime("%Y-%m-%d"),
                    "DATA_FIM": f_fim.strftime("%Y-%m-%d"),
                    "TIPO_DIA": f_tipo_dia,
                    "GCP_PROJECT": f_proj,
                    "BQ_TABLE_GPS": f_tab,
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "CICLOS_GPS_OUT": ciclos_out_p,
                }
                run_pipeline_job(
                    FROTA_PIPE_DIR / "1_calcular_ciclos_gps.py",
                    cfg_f1,
                    modulo="Frota & BigQuery",
                    titulo_job="gerar_frota 1 — Ciclos GPS BigQuery",
                )

    with col_p2:
        with st.container(border=True):
            st.markdown("**:material/directions_bus: Passo 2 — Consolidar frota necessária (Simulação)**")
            part_fr = smart_file_input(
                "Arquivo de partidas GTFS (.parquet ou .csv)",
                ctx.partidas_parquet_padrao,
                key="fr_part_in",
                ctx=ctx,
                extensions=(".parquet", ".csv"),
            )
            cic_fr = smart_file_input(
                "Ciclos GPS (.parquet gerado no Passo 1)",
                ciclos_out_p,
                key="fr_cic_in",
                ctx=ctx,
                extensions=(".parquet",),
            )
            frota_csv_out = st.text_input(
                "CSV final (frota_necessaria.csv)",
                value=f"{ctx.BASE_RESULTADOS}/frota_estimada/frota_necessaria.csv",
                key="fr_csv_out",
            )
            frota_pq_out = st.text_input(
                "Parquet final (frota_necessaria.parquet)",
                value=f"{ctx.BASE_RESULTADOS}/frota_estimada/frota_necessaria.parquet",
                key="fr_pq_out",
            )

            if st.button("Executar Passo 2 (Simular e Consolidar Frota)", type="primary", icon=":material/calculate:", key="btn_fr_2", width="stretch"):
                cfg_f2 = {
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "TIPO_DIA": f_tipo_dia,
                    "PARTIDAS_GTFS": part_fr,
                    "CICLOS_GPS_OUT": cic_fr,
                    "FROTA_FINAL_CSV": frota_csv_out,
                    "FROTA_FINAL_PARQUET": frota_pq_out,
                }
                rec_f2 = run_pipeline_job(
                    FROTA_PIPE_DIR / "2_consolidar_frota.py",
                    cfg_f2,
                    modulo="Frota & BigQuery",
                    titulo_job="gerar_frota 2 — Simulação de Frota",
                )
                if rec_f2.sucesso:
                    st.session_state["fr_last_csv"] = frota_csv_out

    csv_prev = st.session_state.get("fr_last_csv", frota_csv_out)
    if Path(csv_prev).is_file():
        try:
            df_fr = pd.read_csv(csv_prev, sep=";", decimal=",", encoding="utf-8-sig")
            pico_med = int(df_fr.groupby("faixa")["frota_necessaria"].sum().max()) if not df_fr.empty else 0
            pico_p85 = int(df_fr.groupby("faixa")["frota_necessaria_p85"].sum().max()) if "frota_necessaria_p85" in df_fr.columns and not df_fr.empty else 0
            render_kpi_row([
                ("Linhas dimensionadas", str(df_fr["linha"].nunique()), None),
                ("Pico simultâneo (Ciclo Médio)", f"{pico_med:,}".replace(",", "."), "Veículos"),
                ("Pico simultâneo (Ciclo P85)", f"{pico_p85:,}".replace(",", "."), "Cenário conservador"),
                ("Registros (linha × sentido × faixa)", f"{len(df_fr):,}".replace(",", "."), None),
            ])
            if not df_fr.empty:
                por_faixa = df_fr.groupby("faixa")[["frota_necessaria", "frota_necessaria_p85"]].sum().reset_index()
                st.bar_chart(por_faixa, x="faixa", y=["frota_necessaria", "frota_necessaria_p85"], width="stretch")
        except Exception:
            pass
        render_csv_inspector(csv_prev, titulo="Frota estimada por linha, sentido e faixa", key_prefix="fr_insp")
