"""Módulo 5 — Partidas e Fábrica de Ordem de Serviço (Scripts 7, 7.1, 7.2 + generate_os & generate_os_pf_input)."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from core.config_store import REPO_ROOT, StudyContext
from core.job_runner import run_pipeline_job
from ui.file_selector import smart_file_input
from ui.viewers import render_csv_inspector, section_header

ctx: StudyContext = st.session_state.study_ctx
OS_PIPE_DIR = REPO_ROOT / "pipelines" / "os"

etapa_os = st.segmented_control(
    "Etapa da fábrica de OS",
    [
        ":material/departure_board: 7 · Extrair lista de partidas",
        ":material/factory: Gerar tabelas de OS e Planos Gerais",
        ":material/join_inner: 7.1 & 7.2 · Resumos e combinadores",
    ],
    default=":material/departure_board: 7 · Extrair lista de partidas",
    key="os_stage_sel",
    label_visibility="collapsed",
)

# ==============================================================================
# 1. SCRIPT 7 — LISTA DE PARTIDAS DO GTFS
# ==============================================================================
if not etapa_os or "7 · Extrair" in etapa_os:
    section_header(
        "Extração oficial da lista de partidas do GTFS",
        "Expande frequencies.txt [start, end) e stop_times regulares para todos os tipos de dia selecionados, acoplando a extensão GIS oficial (EPSG:31983).",
        badge="Script 7",
        icon=":material/departure_board:",
    )

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            gtfs_7 = smart_file_input("GTFS de entrada (Combinado / Completo)", ctx.gtfs_combi_padrao, key="o7_gtfs", ctx=ctx, extensions=(".zip",))
            excl_7 = st.text_area("Linhas a excluir (opcional, separadas por vírgula)", value="", height=85, key="o7_excl")
        with c2:
            dias_7 = st.pills(
                "Tipos de dia a extrair (pf = F_REG · *_ver = verão separado)",
                ["du", "sab", "dom", "pf", "du_ver", "sab_ver", "dom_ver", "pf_ver"],
                selection_mode="multi",
                default=["du", "sab", "dom", "pf", "du_ver", "sab_ver", "dom_ver"],
                key="o7_dias",
            )
            st.caption(f":material/folder: Saída padrão em `{ctx.BASE_RESULTADOS}/partidas/`")

        if st.button("Executar Script 7 — Extrair Partidas", type="primary", icon=":material/play_arrow:", key="btn_o7"):
            linhas_ex = [x.strip() for x in excl_7.replace("\n", ",").split(",") if x.strip()]
            cfg7 = {
                "BASE_DADOS": ctx.BASE_DADOS,
                "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                "ano_gtfs": ctx.ano_gtfs,
                "endereco_gtfs": gtfs_7,
                "tipos_dia": list(dias_7) if dias_7 else ["du", "sab", "dom", "pf"],
                "linhas_excluir": linhas_ex,
            }
            run_pipeline_job(OS_PIPE_DIR / "7_lista_partidas.py", cfg7, modulo="Fábrica de OS", titulo_job="Script 7 — Lista de Partidas")

# ==============================================================================
# 2. GERADOR DE OS (GENERATE_OS & GENERATE_OS_PF_INPUT DO PROJETO GERAR_OS)
# ==============================================================================
elif "Gerar tabelas de OS" in etapa_os:
    section_header(
        "Fábrica de Ordem de Serviço e Planos Gerais por Tipo de Dia",
        "Consolida generate_os.py e generate_os_pf_input.py: gera tabela_programacao_OS.csv e as tabelas resumo de Dia Útil, Sábado, Domingo e Ponto Facultativo.",
        badge="gerar_os",
        icon=":material/precision_manufacturing:",
    )

    modo_pf = st.segmented_control(
        "Regra de Ponto Facultativo",
        [
            "PF vindo direto do input (generate_os_pf_input.py)",
            "PF sintético estimado do Dia Útil (generate_os.py)",
        ],
        default="PF vindo direto do input (generate_os_pf_input.py)",
        key="os_gen_pf_mode",
    )
    usar_pf_real = not modo_pf or "direto do input" in modo_pf

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            part_in = smart_file_input(
                "Arquivo de partidas de entrada (.parquet ou .csv)",
                ctx.partidas_parquet_padrao,
                key="os_gen_in",
                ctx=ctx,
                extensions=(".parquet", ".csv"),
            )
            default_os_out = f"{ctx.BASE_RESULTADOS}/{'arquivos_os_pf' if usar_pf_real else 'arquivos_os'}"
            pasta_os_out = st.text_input("Pasta de saída das tabelas de OS", value=default_os_out, key="os_gen_out")
        with c2:
            rt_perm = st.text_input("Route types incluídos (separados por vírgula)", value="700", key="os_gen_rt")
            ag_excl = st.text_input("Consórcios/Agências excluídos", value="MOBI-Rio", key="os_gen_ag")
            fator_pf = 0.62
            if not usar_pf_real:
                fator_pf = st.number_input(
                    "Fator multiplicador PF sobre Dia Útil (noturnos SN permanecem 100%)",
                    min_value=0.0,
                    max_value=1.5,
                    value=0.62,
                    step=0.01,
                    key="os_gen_fator",
                )

        script_alvo = OS_PIPE_DIR / ("generate_os_pf_input.py" if usar_pf_real else "generate_os.py")
        if st.button("Gerar Tabela de Programação OS e Planos Gerais", type="primary", icon=":material/fact_check:", key="btn_gen_os"):
            cfg_os = {
                "ano_gtfs": ctx.ano_gtfs,
                "mes_gtfs": ctx.mes_gtfs,
                "estudo_gtfs": ctx.estudo_gtfs,
                "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                "INPUT_PATH": part_in,
                "OUTPUT_DIR": pasta_os_out,
                "fator_pf": float(fator_pf),
                "route_types_permitidos": [x.strip() for x in rt_perm.split(",") if x.strip()],
                "agencias_excluir": [x.strip() for x in ag_excl.split(",") if x.strip()],
            }
            rec_os = run_pipeline_job(
                script_alvo,
                cfg_os,
                modulo="Fábrica de OS",
                titulo_job="Gerar OS (PF Input)" if usar_pf_real else "Gerar OS (PF 62% DU)",
            )
            if rec_os.sucesso:
                st.session_state["os_last_out_dir"] = pasta_os_out

    pasta_prev = st.session_state.get("os_last_out_dir", f"{ctx.BASE_RESULTADOS}/arquivos_os")
    if Path(pasta_prev).is_dir():
        arqs_gerados = sorted(Path(pasta_prev).glob("*.csv"))
        if arqs_gerados:
            arq_esc = st.selectbox(
                "Pré-visualizar tabela de OS gerada na pasta",
                arqs_gerados,
                format_func=lambda p: p.name,
                key="os_prev_sel",
            )
            render_csv_inspector(arq_esc, titulo="Tabela de OS", key_prefix="os_gen_prev")

# ==============================================================================
# 3. SCRIPTS 7.1 & 7.2 — RESUMO DOMINGO+DU E COMBINADOR DE PARTIDAS
# ==============================================================================
else:
    section_header(
        "Resumos especiais e combinação de grades de partidas",
        "Ferramentas auxiliares para composição híbrida entre Domingo e Dia Útil por janela horária.",
        badge="Scripts 7.1 & 7.2",
        icon=":material/join_inner:",
    )

    sub_7 = st.segmented_control("Ferramenta", ["7.1 · Resumo OS Domingo + bloco DU", "7.2 · Combinador de CSVs de partidas"], default="7.1 · Resumo OS Domingo + bloco DU", key="o7_sub")
    with st.container(border=True):
        if not sub_7 or sub_7.startswith("7.1"):
            c1, c2 = st.columns(2)
            with c1:
                ent_71 = smart_file_input("Arquivo de partidas (.parquet ou .csv)", ctx.partidas_parquet_padrao, key="o71_in", ctx=ctx, extensions=(".parquet", ".csv"))
                out_71 = st.text_input("Pasta de saída", value=f"{ctx.BASE_RESULTADOS}/arquivos_os", key="o71_out")
            with c2:
                nome_71 = st.text_input("Nome base de saída (gera .xlsx e .csv)", value="tabela_domingo_ajustada", key="o71_nome")
                hi_71 = st.text_input("Hora início janela DU", value="06:00:00", key="o71_hi")
                hf_71 = st.text_input("Hora fim janela DU (exclusivo)", value="20:00:00", key="o71_hf")

            if st.button("Executar Script 7.1", type="primary", icon=":material/play_arrow:", key="btn_o71"):
                cfg71 = {
                    "caminho_entrada": ent_71,
                    "pasta_saida": out_71,
                    "nome_base_saida": nome_71,
                    "hora_inicio": hi_71,
                    "hora_fim": hf_71,
                }
                run_pipeline_job(OS_PIPE_DIR / "7.1_resumo_os_domingo_du.py", cfg71, modulo="Fábrica de OS", titulo_job="Script 7.1 — Resumo Dom + DU")
        else:
            c1, c2 = st.columns(2)
            with c1:
                du_72 = smart_file_input("CSV partidas Dia Útil", "quadros_du.csv", key="o72_du", ctx=ctx, extensions=(".csv",))
                dom_72 = smart_file_input("CSV partidas Domingo", "quadros_dom.csv", key="o72_dom", ctx=ctx, extensions=(".csv",))
            with c2:
                out_72 = st.text_input("CSV combinado de saída", value=f"{ctx.BASE_RESULTADOS}/partidas/quadros_dom_combinado_{ctx.sufixo}.csv", key="o72_out")

            if st.button("Executar Script 7.2", type="primary", icon=":material/play_arrow:", key="btn_o72"):
                cfg72 = {"caminho_du": du_72, "caminho_dom": dom_72, "caminho_saida": out_72}
                run_pipeline_job(OS_PIPE_DIR / "7.2_combinador_partidas.py", cfg72, modulo="Fábrica de OS", titulo_job="Script 7.2 — Combinador de Partidas")
