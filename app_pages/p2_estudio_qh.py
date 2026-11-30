"""Módulo 2 — Estúdio de Quadros Horários (Scripts 1..1.5 + Formatador QH + Contador XLSX + Injetor 1:1)."""

from __future__ import annotations

import hashlib
import io
from datetime import datetime, time
from pathlib import Path
from typing import List, Optional

import pandas as pd
import streamlit as st

from core.config_store import REPO_ROOT, StudyContext
from core.job_runner import run_pipeline_job
from src.gtfs_carregar_qh import (
    QuadroHorarioCSV,
    aplicar_quadros_gtfs,
    detectar_alteracoes,
    parse_qh_csv,
    read_gtfs,
    write_gtfs,
)
from src.qh_format import (
    bands_from_departures,
    comparison_table,
    filter_trips,
    get_departure_seconds,
    get_time_color,
    load_gtfs_zip,
    parse_partidas,
    qh_dataframe,
    route_choices,
    route_id_from_label,
    sanitize_filename,
    schedule_display,
    summary_table,
    trip_short_name_from_label,
    unique_nonempty,
)
from ui.file_selector import smart_file_input
from ui.viewers import render_kpi_row, section_header

ctx: StudyContext = st.session_state.study_ctx
QH_PIPE_DIR = REPO_ROOT / "pipelines" / "qh"

FAIXAS_CONTADOR = [
    "00:00-01:00", "01:00-02:00", "02:00-03:00", "03:00-04:00",
    "04:00-05:00", "05:00-06:00", "06:00-09:00", "09:00-12:00",
    "12:00-15:00", "15:00-18:00", "18:00-21:00", "21:00-22:00",
    "22:00-23:00", "23:00-24:00",
]


@st.cache_data(show_spinner="Carregando GTFS para análise de QH...", max_entries=4)
def _cached_qh_gtfs_bytes(conteudo: bytes) -> dict[str, pd.DataFrame]:
    return load_gtfs_zip(conteudo)


@st.cache_data(show_spinner="Carregando GTFS para injeção de QH...", max_entries=4)
def _cached_carregar_gtfs_path(caminho: str, mtime: float) -> dict[str, pd.DataFrame]:
    return read_gtfs(caminho)


def _faixa_de_hora(h: time) -> Optional[str]:
    minutos = h.hour * 60 + h.minute
    for faixa in FAIXAS_CONTADOR:
        ini, fim = faixa.split("-")
        ini_h, ini_m = map(int, ini.split(":"))
        fim_h, fim_m = map(int, fim.split(":"))
        if ini_h * 60 + ini_m <= minutos < fim_h * 60 + fim_m:
            return faixa
    return None


def _para_hora(v) -> Optional[time]:
    if v is None:
        return None
    if isinstance(v, time):
        return v
    if isinstance(v, datetime):
        return v.time()
    try:
        return time.fromisoformat(str(v).strip())
    except ValueError:
        return None


def _ler_xlsx_quadros(fonte) -> dict:
    abas = pd.read_excel(fonte, sheet_name=None, header=None)
    resultado = {}
    for nome, df in abas.items():
        if nome == "Resumo":
            continue
        col_ida = col_volta = linha_hdr = None
        for r in range(min(10, len(df))):
            cols_h = [c for c in range(1, min(8, df.shape[1])) if str(df.iat[r, c]).strip().lower().startswith("hor")]
            if cols_h:
                linha_hdr, col_ida = r, cols_h[0]
                col_volta = cols_h[1] if len(cols_h) > 1 else None
                break
        if col_ida is None:
            for r in range(min(10, len(df))):
                cols_d = [c for c in range(1, min(8, df.shape[1])) if str(df.iat[r, c]).strip().lower().startswith("destino")]
                if cols_d:
                    linha_hdr, col_ida = r + 1, cols_d[0]
                    col_volta = cols_d[1] if len(cols_d) > 1 else None
                    break
        if col_ida is None or linha_hdr is None:
            continue
        ida, volta = set(), set()
        for _, row in df.iloc[linha_hdr + 1:].iterrows():
            h1 = _para_hora(row[col_ida] if len(row) > col_ida else None)
            if h1:
                ida.add(h1)
            if col_volta is not None:
                h2 = _para_hora(row[col_volta] if len(row) > col_volta else None)
                if h2:
                    volta.add(h2)
        if ida or volta:
            resultado[nome] = (sorted(ida), sorted(volta))
    return resultado


def _estilo_hora(hora) -> str:
    return f"background-color: {get_time_color(hora)}; color: #0F172A; font-weight: 500;"


bancada_qh = st.segmented_control(
    "Bancada de quadros horários",
    [
        ":material/download_for_offline: Extrair & combinar (1, 1.1, 1.2, 1.4)",
        ":material/auto_awesome_motion: Gerar por partidas + Gate (1.3 & 1.3.1)",
        ":material/edit_calendar: Formatador interativo QH",
        ":material/calculate: Contador de partidas (XLSX / Lista)",
        ":material/publish: Injetar QH no GTFS (1.5 / 1:1)",
    ],
    default=":material/download_for_offline: Extrair & combinar (1, 1.1, 1.2, 1.4)",
    key="qh_bench_sel",
    label_visibility="collapsed",
)

# ==============================================================================
# 1. EXTRAIR E COMBINAR DO GTFS (SCRIPTS 1, 1.1, 1.2, 1.4)
# ==============================================================================
if not bancada_qh or "Extrair & combinar" in bancada_qh:
    section_header(
        "Extração e combinação de quadros horários a partir do GTFS",
        "Extraia faixas de frequência (1), partidas detalhadas (1.1), combine janelas entre dias (1.2) ou gere quadros de Ponto Facultativo direto do GTFS (1.4).",
        badge="Scripts 1, 1.1, 1.2 & 1.4",
        icon=":material/download_for_offline:",
    )

    modo_ext = st.segmented_control(
        "Operação",
        [
            "1 · Faixas de frequência",
            "1.1 · Grade de partidas detalhadas",
            "1.2 · Combinar serviços por janela horária",
            "1.4 · Ponto Facultativo (F_REG) direto do GTFS",
        ],
        default="1 · Faixas de frequência",
        key="qh_ext_mode",
    )

    with st.container(border=True):
        if not modo_ext or modo_ext.startswith("1 ·"):
            c1, c2 = st.columns(2)
            with c1:
                end_g = smart_file_input("GTFS Combinado (end_gtfs)", ctx.gtfs_combi_padrao, key="q1_gtfs", ctx=ctx)
            with c2:
                linhas_1 = st.text_input("Linhas a extrair (separadas por vírgula)", value="371, 624, SN624, SV624", key="q1_lin")
                servs_1 = st.pills(
                    "Calendários alvo",
                    ["U_REG", "S_REG", "D_REG", "F_REG", "EXCEP", "U", "S", "D"],
                    selection_mode="multi",
                    default=["U_REG", "S_REG", "D_REG"],
                    key="q1_srv",
                )
            if st.button("Executar Script 1", type="primary", icon=":material/play_arrow:", key="btn_q1"):
                cfg = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "end_gtfs": end_g,
                    "linhas_rodar": linhas_1,
                    "services_to_run": list(servs_1) if servs_1 else ["U_REG"],
                }
                run_pipeline_job(QH_PIPE_DIR / "1_extrair_qh_especificado_no_gtfs.py", cfg, modulo="Estúdio QH", titulo_job="Script 1 — Extrair QH (Faixas)")

        elif modo_ext.startswith("1.1"):
            c1, c2 = st.columns(2)
            with c1:
                end_g11 = smart_file_input("GTFS Combinado", ctx.gtfs_combi_padrao, key="q11_gtfs", ctx=ctx)
                out_11 = st.text_input(
                    "Pasta de saída",
                    value=f"{ctx.BASE_RESULTADOS}/quadro_horario_extraido/{ctx.ano_gtfs}/{ctx.mes_gtfs}/qh_partidas_por_linha/{ctx.estudo_gtfs}Q",
                    key="q11_out",
                )
            with c2:
                lin_11 = st.text_input("Linhas ('todas' para o GTFS inteiro)", value="todas", key="q11_lin")
                srv_11 = st.pills(
                    "Calendários alvo",
                    ["U_REG", "S_REG", "D_REG", "F_REG", "EXCEP"],
                    selection_mode="multi",
                    default=["U_REG", "S_REG", "D_REG"],
                    key="q11_srv",
                )
            if st.button("Executar Script 1.1", type="primary", icon=":material/play_arrow:", key="btn_q11"):
                cfg = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "end_gtfs": end_g11,
                    "pasta_saida": out_11,
                    "linhas_rodar": lin_11,
                    "services_to_run": list(srv_11) if srv_11 else ["U_REG"],
                }
                run_pipeline_job(QH_PIPE_DIR / "1.1_extrair_qh_partidas.py", cfg, modulo="Estúdio QH", titulo_job="Script 1.1 — QH Partidas Detalhadas")

        elif modo_ext.startswith("1.2"):
            c1, c2 = st.columns(2)
            with c1:
                p_in = st.text_input(
                    "Pasta de entrada (CSVs do Script 1)",
                    value=f"{ctx.BASE_RESULTADOS}/quadro_horario_extraido/{ctx.ano_gtfs}/{ctx.mes_gtfs}/qh_por_linha/{ctx.estudo_gtfs}Q",
                    key="q12_in",
                )
                p_out = st.text_input(
                    "Pasta de saída combinada",
                    value=f"{ctx.BASE_RESULTADOS}/quadro_horario_extraido/{ctx.ano_gtfs}/{ctx.mes_gtfs}/qh_por_linha_combinado/{ctx.estudo_gtfs}Q",
                    key="q12_out",
                )
                lin_12 = st.text_input("Linhas a rodar (vazio = todas)", value="", key="q12_lin")
            with c2:
                cs1, cs2 = st.columns(2)
                with cs1:
                    s_orig = st.text_input("Serviço origem", value="U_REG", key="q12_so")
                    h_ini = st.text_input("Hora início", value="06:00:00", key="q12_hi")
                with cs2:
                    s_dest = st.text_input("Serviço destino", value="D_REG", key="q12_sd")
                    h_fim = st.text_input("Hora fim (exclusivo)", value="21:00:00", key="q12_hf")

            if st.button("Executar Script 1.2", type="primary", icon=":material/play_arrow:", key="btn_q12"):
                cfg = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "pasta_entrada": p_in,
                    "pasta_saida": p_out,
                    "servico_origem": s_orig,
                    "servico_destino": s_dest,
                    "hora_inicio": h_ini,
                    "hora_fim": h_fim,
                    "linhas_rodar": lin_12,
                }
                run_pipeline_job(QH_PIPE_DIR / "1.2_combinar_quadros_horarios.py", cfg, modulo="Estúdio QH", titulo_job="Script 1.2 — Combinar Quadros")

        else:  # 1.4
            c1, c2 = st.columns(2)
            with c1:
                g_14 = smart_file_input("GTFS de entrada", ctx.gtfs_combi_padrao, key="q14_gtfs", ctx=ctx)
                out_14 = st.text_input(
                    "Pasta de saída",
                    value=f"{ctx.BASE_RESULTADOS}/quadro_horario_extraido/{ctx.ano_gtfs}/{ctx.mes_gtfs}/qh_por_linha_pf_gtfs/{ctx.estudo_gtfs}Q",
                    key="q14_out",
                )
                lin_14 = st.text_input("Linhas (vazio = todas)", value="", key="q14_lin")
            with c2:
                sid_14 = st.text_input("service_id gerado", value="F_REG", key="q14_sid")
                ag_ex_14 = st.text_input("Agências excluídas", value="20001", key="q14_ag")
                rt_14 = st.text_input("Route types permitidos", value="700", key="q14_rt")
                ger_xl_14 = st.toggle("Exportar consolidado Excel (.xlsx)", value=True, key="q14_xl")

            if st.button("Executar Script 1.4 (PF direto do GTFS)", type="primary", icon=":material/play_arrow:", key="btn_q14"):
                cfg = {
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "end_gtfs": g_14,
                    "pasta_saida": out_14,
                    "service_id": sid_14,
                    "agencias_excluidas": ag_ex_14,
                    "route_types_permitidos": rt_14,
                    "linhas_rodar": lin_14,
                    "gerar_relatorio": True,
                    "gerar_excel": ger_xl_14,
                }
                run_pipeline_job(QH_PIPE_DIR / "1.4_qh_pf_a_partir_do_gtfs.py", cfg, modulo="Estúdio QH", titulo_job="Script 1.4 — QH Ponto Facultativo")

# ==============================================================================
# 2. GERAR QH POR PARTIDAS + CONFERÊNCIA INDEPENDENTE (1.3 & 1.3.1)
# ==============================================================================
elif "1.3 & 1.3.1" in bancada_qh:
    section_header(
        "Síntese de quadros horários factíveis a partir de partidas + Gate 1.3.1",
        "Distribui partidas de forma contínua na faixa (calcular_bandas_faixa) e valida independentemente os CSVs e o Excel gerados.",
        badge="Scripts 1.3 & 1.3.1",
        icon=":material/auto_awesome_motion:",
    )

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            cam_part = smart_file_input("Tabela de contagens de partidas (.csv)", ctx.os_csv_padrao, key="q13_csv", ctx=ctx, extensions=(".csv",))
            out_13 = st.text_input(
                "Pasta de saída dos quadros",
                value=f"{ctx.BASE_RESULTADOS}/quadro_horario_extraido/{ctx.ano_gtfs}/{ctx.mes_gtfs}/qh_por_linha_partidas/{ctx.estudo_gtfs}Q",
                key="q13_out",
            )
            lin_13 = st.text_input("Filtro de linhas (vazio = todas)", value="", key="q13_lin")
        with c2:
            sid_13 = st.text_input("service_id alvo", value="F_REG", key="q13_sid")
            gran_13 = st.number_input("Granularidade do headway (segundos)", min_value=1, value=300, step=60, key="q13_gran")
            traco_13 = st.selectbox("Tratamento de '-' ausente", ["zerar", "erro"], index=0, key="q13_traco")
            ger_xl_13 = st.toggle("Gerar planilha Excel consolidada", value=True, key="q13_xl")
            rodar_gate_auto = st.toggle("Executar Gate de Conferência 1.3.1 automaticamente após gerar", value=True, key="q13_autogate")

        cb1, cb2 = st.columns(2)
        with cb1:
            btn_13 = st.button("Gerar quadros horários (Script 1.3)", type="primary", icon=":material/play_arrow:", width="stretch", key="btn_q13")
        with cb2:
            btn_131 = st.button("Rodar apenas conferência independente (Script 1.3.1)", icon=":material/verified_user:", width="stretch", key="btn_q131")

        if btn_13:
            cfg13 = {
                "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                "ano_gtfs": ctx.ano_gtfs,
                "mes_gtfs": ctx.mes_gtfs,
                "estudo_gtfs": ctx.estudo_gtfs,
                "caminho_partidas": cam_part,
                "pasta_saida": out_13,
                "service_id": sid_13,
                "granularidade_headway": int(gran_13),
                "traco_ausente": traco_13,
                "linhas_rodar": lin_13,
                "gerar_relatorio": True,
                "gerar_excel": ger_xl_13,
            }
            rec = run_pipeline_job(QH_PIPE_DIR / "1.3_qh_a_partir_de_partidas.py", cfg13, modulo="Estúdio QH", titulo_job="Script 1.3 — Gerar QH por Partidas")
            if rec.sucesso and rodar_gate_auto:
                cfg131 = {
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "caminho_partidas": cam_part,
                    "pasta_saida": out_13,
                    "service_id": sid_13,
                    "traco_ausente": traco_13,
                    "linhas_rodar": lin_13,
                    "verificar_excel": ger_xl_13,
                }
                run_pipeline_job(QH_PIPE_DIR / "1.3.1_conferir_partidas_geradas.py", cfg131, modulo="Estúdio QH", titulo_job="Gate 1.3.1 — Conferir Partidas")

        if btn_131:
            cfg131 = {
                "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                "ano_gtfs": ctx.ano_gtfs,
                "mes_gtfs": ctx.mes_gtfs,
                "estudo_gtfs": ctx.estudo_gtfs,
                "caminho_partidas": cam_part,
                "pasta_saida": out_13,
                "service_id": sid_13,
                "traco_ausente": traco_13,
                "linhas_rodar": lin_13,
                "verificar_excel": ger_xl_13,
            }
            run_pipeline_job(QH_PIPE_DIR / "1.3.1_conferir_partidas_geradas.py", cfg131, modulo="Estúdio QH", titulo_job="Gate 1.3.1 — Conferir Partidas")

# ==============================================================================
# 3. FORMATADOR INTERATIVO DE QH (APP_FORMAT_QH INTEGRADO)
# ==============================================================================
elif "Formatador interativo" in bancada_qh:
    section_header(
        "Formatador e comparador interativo de programação horária",
        "Compare horários colados contra o GTFS atual por linha/sentido/calendário e exporte o CSV padronizado para o Sigmob.",
        badge="Formatador QH",
        icon=":material/edit_calendar:",
    )

    gtfs_fmt_path = smart_file_input("GTFS de referência (.zip)", ctx.gtfs_combi_padrao, key="fmt_gtfs_sel", ctx=ctx, extensions=(".zip",))
    if not gtfs_fmt_path or not Path(gtfs_fmt_path).is_file():
        st.info("Selecione um arquivo GTFS existente no disco ou envie via Upload avulso acima para inspecionar as linhas.", icon=":material/info:")
    else:
        raw_bytes = Path(gtfs_fmt_path).read_bytes()
        chave_fmt = hashlib.md5(raw_bytes[:65536] + str(len(raw_bytes)).encode()).hexdigest()
        gtfs_f = _cached_qh_gtfs_bytes(raw_bytes)
        opcoes_l = route_choices(gtfs_f["routes"])

        if not opcoes_l:
            st.error("Nenhuma rota encontrada em routes.txt.")
        else:
            with st.container(border=True):
                cf1, cf2, cf3, cf4 = st.columns(4)
                with cf1:
                    linha_sel = st.selectbox("Linha", opcoes_l, key=f"f_lin_{chave_fmt}")
                    rid_sel = route_id_from_label(linha_sel)
                    t_lin = filter_trips(gtfs_f["trips"], rid_sel)
                with cf2:
                    sents = unique_nonempty(t_lin.get("direction_id", [])) or ["0"]
                    dir_sel = st.selectbox("Sentido (direction_id)", sents, key=f"f_dir_{chave_fmt}_{rid_sel}")
                    t_sent = filter_trips(gtfs_f["trips"], rid_sel, direction_id=dir_sel)
                with cf3:
                    srvs = unique_nonempty(t_sent.get("service_id", [])) or ["U_REG"]
                    srv_sel = st.selectbox("Calendário", srvs, key=f"f_srv_{chave_fmt}_{rid_sel}_{dir_sel}")
                with cf4:
                    hss = unique_nonempty(t_sent.get("trip_headsign", [])) or [""]
                    hs_sel = st.selectbox("Destino (headsign)", hss, key=f"f_hs_{chave_fmt}_{rid_sel}_{dir_sel}")

            t_alvo = filter_trips(gtfs_f["trips"], rid_sel, direction_id=dir_sel, service_id=srv_sel, trip_headsign=hs_sel)
            gtfs_secs = get_departure_seconds(gtfs_f, t_alvo)

            c_paste, c_gtfs_t, c_prop_t, c_comp_t = st.columns(4)
            with c_paste:
                st.markdown("**Programação proposta (HH:MM:SS)**")
                partidas_txt = st.text_area(
                    "Horários propostos",
                    height=380,
                    placeholder="04:00:00\n04:20:00\n04:40:00",
                    key="fmt_paste_area",
                    label_visibility="collapsed",
                )

            user_secs: List[int] = []
            erro_p = None
            if partidas_txt.strip():
                try:
                    user_secs = parse_partidas(partidas_txt)
                except ValueError as err:
                    erro_p = str(err)

            with c_gtfs_t:
                st.markdown(f"**GTFS atual ({len(gtfs_secs)} part.)**")
                if gtfs_secs:
                    df_g = schedule_display(gtfs_secs)
                    vis_g = df_g.drop(columns=[c for c in df_g.columns if c.startswith("_")])
                    st.dataframe(vis_g, width="stretch", hide_index=True, height=380)
                else:
                    st.caption("Sem frequências cadastradas para este filtro.")

            with c_prop_t:
                st.markdown(f"**Proposta ({len(user_secs)} part.)**")
                if erro_p:
                    st.error(erro_p)
                elif user_secs:
                    df_u = schedule_display(user_secs)
                    vis_u = df_u.drop(columns=[c for c in df_u.columns if c.startswith("_")])
                    st.dataframe(vis_u, width="stretch", hide_index=True, height=380)
                else:
                    st.caption("Cole horários na primeira coluna.")

            with c_comp_t:
                st.markdown("**Comparação direta**")
                if gtfs_secs and user_secs:
                    df_c = comparison_table(gtfs_secs, user_secs)
                    vis_c = df_c.drop(columns=[c for c in df_c.columns if c.startswith("_")])
                    st.dataframe(vis_c, width="stretch", hide_index=True, height=380)
                else:
                    st.caption("Aguardando GTFS e proposta válida.")

            if gtfs_secs and user_secs:
                res_faixa = summary_table(gtfs_secs, user_secs)
                st.markdown("**Resumo comparativo por faixa horária**")
                st.dataframe(res_faixa.drop(columns=[c for c in res_faixa.columns if c.startswith("_")]), width="stretch", hide_index=True)

            if user_secs:
                try:
                    bandas_qh = bands_from_departures(user_secs)
                    df_qh_out = qh_dataframe(bandas_qh, trip_short_name=trip_short_name_from_label(linha_sel), trip_headsign=hs_sel)
                    nome_csv_qh = f"horarios_{sanitize_filename(trip_short_name_from_label(linha_sel))}_{sanitize_filename(hs_sel)}_{sanitize_filename(srv_sel)}.csv"
                    st.download_button(
                        f"Baixar quadro horário Sigmob ({nome_csv_qh})",
                        data=df_qh_out.to_csv(index=False).encode("utf-8"),
                        file_name=nome_csv_qh,
                        mime="text/csv",
                        type="primary",
                        icon=":material/download:",
                    )
                except ValueError as err_b:
                    st.warning(str(err_b))

# ==============================================================================
# 4. CONTADOR DE PARTIDAS POR FAIXA (CONTAR_PARTIDAS_APP DO GERAR_OS)
# ==============================================================================
elif "Contador de partidas" in bancada_qh:
    section_header(
        "Contador de partidas por faixa horária (planilhas XLSX ou lista colada)",
        "Detecta automaticamente os layouts de planilha (Intersul, Modelo padrão e Santa Cruz) ou conta horários colados, consolidando as 14 faixas da OS.",
        badge="Contador gerar_os",
        icon=":material/calculate:",
    )

    modo_cnt = st.segmented_control("Fonte dos horários", ["Planilha Excel (.xlsx)", "Colar lista de horários"], default="Planilha Excel (.xlsx)", key="cnt_modo")
    with st.container(border=True):
        if not modo_cnt or "Excel" in modo_cnt:
            up_xl = st.file_uploader("Envie a planilha de quadros horários (.xlsx)", type=["xlsx"], key="cnt_up_xl")
            if up_xl is not None:
                abas_lidas = _ler_xlsx_quadros(up_xl)
                if not abas_lidas:
                    st.warning("Nenhuma aba com cabeçalho de horários ('Horário' ou 'DESTINO') identificada.")
                else:
                    registros = []
                    resumo_abas = []
                    for aba_nome, (ida_h, volta_h) in abas_lidas.items():
                        c_i = {f: 0 for f in FAIXAS_CONTADOR}
                        c_v = {f: 0 for f in FAIXAS_CONTADOR}
                        for h in ida_h:
                            fx = _faixa_de_hora(h)
                            if fx:
                                c_i[fx] += 1
                        for h in volta_h:
                            fx = _faixa_de_hora(h)
                            if fx:
                                c_v[fx] += 1
                        resumo_abas.append({"Aba / Linha": aba_nome, "Partidas Ida": len(ida_h), "Partidas Volta": len(volta_h), "Total": len(ida_h) + len(volta_h)})
                        for fx in FAIXAS_CONTADOR:
                            registros.append({"Aba": aba_nome, "Faixa": fx, "Ida": c_i[fx], "Volta": c_v[fx], "Total": c_i[fx] + c_v[fx]})

                    df_res_a = pd.DataFrame(resumo_abas)
                    df_det_a = pd.DataFrame(registros)
                    st.dataframe(df_res_a, width="stretch", hide_index=True)
                    st.dataframe(df_det_a, width="stretch", hide_index=True)
                    st.download_button(
                        "Baixar contagem por faixa (CSV padrão BR)",
                        data=df_det_a.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                        file_name=f"contagem_faixas_{Path(up_xl.name).stem}.csv",
                        mime="text/csv",
                        icon=":material/download:",
                    )
        else:
            txt_colado = st.text_area("Cole os horários (HH:MM ou HH:MM:SS, um por linha)", height=220, key="cnt_txt")
            if txt_colado.strip():
                horas_ok = set()
                for ln in txt_colado.strip().splitlines():
                    campo = ln.split("\t")[0].strip()
                    if not campo or campo.lower().startswith("hor"):
                        continue
                    h = _para_hora(campo)
                    if h:
                        horas_ok.add(h)
                cont = {f: 0 for f in FAIXAS_CONTADOR}
                for h in sorted(horas_ok):
                    fx = _faixa_de_hora(h)
                    if fx:
                        cont[fx] += 1
                df_c_out = pd.DataFrame([{"Faixa": k, "Partidas": v} for k, v in cont.items()])
                st.metric("Total de partidas únicas válidas", len(horas_ok), border=True)
                st.dataframe(df_c_out, width="stretch", hide_index=True)

# ==============================================================================
# 5. INJETAR QH NO GTFS — INVARIANTE 1:1 (APP_CARREGAR_QH + SCRIPT 1.5)
# ==============================================================================
else:
    section_header(
        "Carregador cirúrgico de quadros horários no GTFS (Invariante 1:1)",
        "Substitui frequências por sentido e calendário garantindo 1 trip_id exclusivo por faixa horária em trips.txt e stop_times.txt.",
        badge="Script 1.5 + App Interativo",
        icon=":material/publish:",
    )

    modo_inj = st.segmented_control(
        "Modo de operação",
        ["Inspeção interativa com aprovação de clonagem", "Execução direta em lote (CLI Script 1.5)"],
        default="Inspeção interativa com aprovação de clonagem",
        key="inj_modo",
    )

    if not modo_inj or "Inspeção interativa" in modo_inj:
        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                gtfs_inj_p = smart_file_input("GTFS base a atualizar (.zip)", ctx.gtfs_combi_padrao, key="inj_gtfs", ctx=ctx, extensions=(".zip",))
                sid_fb = st.selectbox("Calendário fallback (se ausente no nome do CSV)", ["F_REG", "U_REG", "S_REG", "D_REG", "EXCEP"], index=0, key="inj_fb")
            with c2:
                origem_csv = st.segmented_control("Origem dos CSVs de QH", ["Upload de CSVs", "Pasta no disco"], default="Pasta no disco", key="inj_orig")
                quadros_carregados: List[QuadroHorarioCSV] = []
                if origem_csv == "Upload de CSVs":
                    ups_qh = st.file_uploader("Arquivos CSV de quadros horários", type=["csv"], accept_multiple_files=True, key="inj_ups")
                    for uq in ups_qh or []:
                        try:
                            quadros_carregados.append(parse_qh_csv(uq, nome_arquivo=uq.name, fallback_service_id=sid_fb))
                        except Exception as exc:
                            st.error(f"Erro em {uq.name}: {exc}")
                else:
                    pasta_qh_in = st.text_input(
                        "Pasta contendo os CSVs de QH",
                        value=f"{ctx.BASE_RESULTADOS}/quadro_horario_extraido/{ctx.ano_gtfs}/{ctx.mes_gtfs}/qh_por_linha_partidas/{ctx.estudo_gtfs}Q",
                        key="inj_dir_qh",
                    )
                    if pasta_qh_in and Path(pasta_qh_in).is_dir():
                        arqs_csv = sorted(p for p in Path(pasta_qh_in).glob("*.csv") if not p.name.startswith("relatorio"))
                        st.caption(f":material/folder_open: **{len(arqs_csv)}** arquivo(s) CSV detectado(s) na pasta.")
                        for arq_p in arqs_csv:
                            try:
                                quadros_carregados.append(parse_qh_csv(arq_p, fallback_service_id=sid_fb))
                            except Exception:
                                continue

        if gtfs_inj_p and Path(gtfs_inj_p).is_file() and quadros_carregados:
            gtfs_d = _cached_carregar_gtfs_path(gtfs_inj_p, Path(gtfs_inj_p).stat().st_mtime)
            planejados = detectar_alteracoes(gtfs_d, quadros_carregados)

            df_plan = pd.DataFrame([
                {
                    "Arquivo": it.quadro.nome_origem,
                    "Linha": it.quadro.servico,
                    "Headsign": it.quadro.headsign,
                    "Calendário": it.quadro.service_id,
                    "Bandas": it.quadro.total_bandas,
                    "Partidas": it.quadro.total_partidas,
                    "Status": it.status,
                    "Detalhes": it.mensagem,
                }
                for it in planejados
            ])

            n_dir = sum(1 for i in planejados if i.status == "SUBSTITUICAO_DIRETA")
            n_clo = sum(1 for i in planejados if i.status == "REQUER_CLONAGEM")
            n_ign = sum(1 for i in planejados if i.status in ("LINHA_NAO_ENCONTRADA", "ITINERARIO_NAO_ENCONTRADO"))

            render_kpi_row([
                ("Quadros lidos", str(len(planejados)), None),
                ("Substituições diretas", str(n_dir), "Já possuem calendário"),
                ("Requerem clonagem de molde", str(n_clo), "Clona paradas/shape de U_REG"),
                ("Não encontrados", str(n_ign), None),
            ])
            st.dataframe(df_plan, width="stretch", hide_index=True)

            aut_clone = True
            if n_clo > 0:
                aut_clone = st.checkbox(
                    f"Autorizo clonar viagens molde para os {n_clo} quadro(s) que ainda não possuem este calendário no GTFS",
                    value=False,
                    key="inj_aut_chk",
                )

            saida_inj_disco = st.text_input(
                "Salvar novo GTFS diretamente em disco (opcional)",
                value=f"{ctx.pasta_gtfs_ano}/gtfs_combi_{ctx.sufixo}_com_qh.zip",
                key="inj_save_path",
            )

            if st.button("Aplicar quadros no GTFS", type="primary", disabled=(n_clo > 0 and not aut_clone), icon=":material/rocket_launch:", key="btn_inj_go"):
                logs_inj: List[str] = []
                novo_g, _ = aplicar_quadros_gtfs(gtfs_d, planejados, permitir_clonagem=aut_clone, logger=logs_inj.append)
                buf_out = io.BytesIO()
                write_gtfs(novo_g, buf_out)
                raw_zip_out = buf_out.getvalue()

                if saida_inj_disco.strip():
                    Path(saida_inj_disco).parent.mkdir(parents=True, exist_ok=True)
                    Path(saida_inj_disco).write_bytes(raw_zip_out)
                    st.success(f"GTFS atualizado gravado em `{saida_inj_disco}`!", icon=":material/check_circle:")

                st.download_button(
                    "Baixar GTFS atualizado (.zip)",
                    data=raw_zip_out,
                    file_name=f"{Path(gtfs_inj_p).stem}_atualizado_qh.zip",
                    mime="application/zip",
                    icon=":material/download:",
                )
    else:
        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                g_b15 = smart_file_input("GTFS base", ctx.gtfs_combi_padrao, key="q15_gtfs", ctx=ctx)
                arqs_15 = st.text_input(
                    "Pasta ou CSV(s) de QH",
                    value=f"{ctx.BASE_RESULTADOS}/quadro_horario_extraido/{ctx.ano_gtfs}/{ctx.mes_gtfs}/qh_por_linha_partidas/{ctx.estudo_gtfs}Q",
                    key="q15_arqs",
                )
            with c2:
                out_15 = st.text_input("GTFS de saída", value=f"{ctx.pasta_gtfs_ano}/gtfs_combi_{ctx.sufixo}_com_qh.zip", key="q15_out")
                fb_15 = st.text_input("Calendário fallback", value="F_REG", key="q15_fb")
                clon_15 = st.toggle("Permitir clonagem automática de viagem molde", value=False, key="q15_clon")

            if st.button("Executar Script 1.5", type="primary", icon=":material/play_arrow:", key="btn_q15"):
                cfg15 = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "endereco_gtfs_base": g_b15,
                    "caminho_saida": out_15,
                    "arquivos_qh": arqs_15,
                    "service_id_fallback": fb_15,
                    "permitir_clonagem": clon_15,
                }
                run_pipeline_job(QH_PIPE_DIR / "1.5_carregar_qh_no_gtfs.py", cfg15, modulo="Estúdio QH", titulo_job="Script 1.5 — Carregar QH no GTFS")
