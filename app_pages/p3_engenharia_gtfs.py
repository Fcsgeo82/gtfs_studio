"""Módulo 3 — Engenharia, Fusão e Recorte de GTFS (Gate 0, Scripts 2, 4, 5..5.5, 9, 10 + separar_GTFS 1 e 2)."""

from __future__ import annotations

import os
import tempfile
import zipfile
from pathlib import Path
from typing import List

import pandas as pd
import streamlit as st

from core.config_store import REPO_ROOT, StudyContext
from core.job_runner import run_pipeline_job
from pipelines.gtfs.separar_1_extract_gtfs import PRESETS_ROTAS
from ui.file_selector import smart_file_input
from ui.viewers import render_csv_inspector, section_header

ctx: StudyContext = st.session_state.study_ctx
GTFS_PIPE_DIR = REPO_ROOT / "pipelines" / "gtfs"
VAL_PIPE_DIR = REPO_ROOT / "pipelines" / "validacao"


@st.cache_data(show_spinner=False, max_entries=8)
def _listar_rotas_do_zip(caminho_zip: str, mtime: float) -> List[str]:
    """Lê route_short_name do routes.txt de um arquivo GTFS local para popular multiselects."""
    try:
        with zipfile.ZipFile(caminho_zip, "r") as z:
            if "routes.txt" not in z.namelist():
                return []
            df_r = pd.read_csv(z.open("routes.txt"), dtype=str)
            col = "route_short_name" if "route_short_name" in df_r.columns else "route_id"
            vals = sorted({str(v).strip() for v in df_r[col].dropna() if str(v).strip()})
            return vals
    except Exception:
        return []


etapa_eng = st.segmented_control(
    "Etapa de engenharia GTFS",
    [
        ":material/shield: 0 · Gate de entrada",
        ":material/speed: 2 · Ajustar stop_times (GPS)",
        ":material/alt_route: 4 · Trajetos alternativos",
        ":material/merge: 5 & 10 · Fusão e limpeza",
        ":material/content_cut: 9 & Separador · Recorte cascata",
    ],
    default=":material/speed: 2 · Ajustar stop_times (GPS)",
    key="eng_stage_sel",
    label_visibility="collapsed",
)

# ==============================================================================
# 0. GATE DE ENTRADA PRÉ-PIPELINE
# ==============================================================================
if etapa_eng and "0 · Gate" in etapa_eng:
    section_header(
        "Validação estrutural de entrada (pré-pipeline)",
        "Verifica antes do processamento se todas as rotas possuem viagens e se os letreiros de excepcionalidade ([evento]) seguem a norma sem acentos/espaços.",
        badge="Script 0",
        icon=":material/shield:",
    )
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            gtfs_in0 = smart_file_input("GTFS bruto de entrada (.zip)", ctx.gtfs_bruto_padrao, key="e0_gtfs", ctx=ctx, extensions=(".zip",))
        with c2:
            pasta_snap = st.text_input("Pasta de saída do relatório", value=f"{ctx.BASE_RESULTADOS}/validacoes_snapshot", key="e0_out")

        if st.button("Validar GTFS de entrada", type="primary", icon=":material/fact_check:", key="btn_e0"):
            Path(pasta_snap).mkdir(parents=True, exist_ok=True)
            cfg0 = {
                "BASE_DADOS": ctx.BASE_DADOS,
                "PASTA_RESULTADOS": pasta_snap,
                "ano_gtfs": ctx.ano_gtfs,
                "mes_gtfs": ctx.mes_gtfs,
                "estudo_gtfs": ctx.estudo_gtfs,
                "gtfs_processar": ctx.gtfs_processar,
                "endereco_gtfs": gtfs_in0,
                "gtfs_path": gtfs_in0,
                "output_dir": pasta_snap,
            }
            run_pipeline_job(VAL_PIPE_DIR / "0_validar_gtfs_entrada.py", cfg0, modulo="Engenharia GTFS", titulo_job="Gate 0 — Validar Entrada")

# ==============================================================================
# 2. AJUSTAR STOP TIMES POR GPS
# ==============================================================================
elif not etapa_eng or "2 · Ajustar" in etapa_eng:
    section_header(
        "Ajuste de stop_times e distâncias por velocidade GPS",
        "Recalcula shape_dist_traveled, arrival_time e departure_time gerando o arquivo intermediário _PROC.zip.",
        badge="Script 2",
        icon=":material/speed:",
    )
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            gtfs_2 = smart_file_input("GTFS original de entrada", ctx.gtfs_bruto_padrao, key="e2_gtfs", ctx=ctx, extensions=(".zip",))
            vel_padrao = st.number_input("Velocidade padrão fallback (km/h)", value=15.0, min_value=1.0, step=0.5, key="e2_vel")
        with c2:
            ano_vel = st.text_input("Ano de referência dos dados GPS", value="2025", key="e2_anovel")
            mes_vel = st.text_input("Mês de referência dos dados GPS", value="10", key="e2_mesvel")

        if st.button("Executar ajuste de stop_times", type="primary", icon=":material/play_arrow:", key="btn_e2"):
            cfg2 = {
                "BASE_DADOS": ctx.BASE_DADOS,
                "ano_velocidade": ano_vel,
                "mes_velocidade": mes_vel,
                "ano_gtfs": ctx.ano_gtfs,
                "mes_gtfs": ctx.mes_gtfs,
                "estudo_gtfs": ctx.estudo_gtfs,
                "gtfs_processar": ctx.gtfs_processar,
                "endereco_gtfs": gtfs_2,
                "velocidade_padrao_kmh": float(vel_padrao),
            }
            run_pipeline_job(GTFS_PIPE_DIR / "2_ajustar_stop_times.py", cfg2, modulo="Engenharia GTFS", titulo_job="Script 2 — Ajustar Stop Times")

# ==============================================================================
# 4. TRAJETOS ALTERNATIVOS
# ==============================================================================
elif "4 · Trajetos" in etapa_eng:
    section_header(
        "Extração de trajetos alternativos e excepcionalidades",
        "Extrai viagens vinculadas aos calendários selecionados (tipicamente EXCEP) e gera a tabela de OS de desvios/eventos.",
        badge="Script 4",
        icon=":material/alt_route:",
    )
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            gtfs_4 = smart_file_input("GTFS processado (_PROC.zip)", ctx.gtfs_proc_padrao, key="e4_gtfs", ctx=ctx, extensions=(".zip",))
            saida_4 = st.text_input("Arquivo CSV de saída", value=ctx.os_excep_padrao, key="e4_out")
        with c2:
            cals_4 = st.pills(
                "Calendários alvo (CALENDARIOS_ALVO)",
                ["EXCEP", "U", "S", "D"],
                selection_mode="multi",
                default=["EXCEP"],
                key="e4_cals",
            )

        if st.button("Gerar OS de trajetos alternativos", type="primary", icon=":material/play_arrow:", key="btn_e4"):
            cfg4 = {
                "BASE_DADOS": ctx.BASE_DADOS,
                "ano_gtfs": ctx.ano_gtfs,
                "mes_gtfs": ctx.mes_gtfs,
                "estudo_gtfs": ctx.estudo_gtfs,
                "endereco_gtfs": gtfs_4,
                "caminho_saida": saida_4,
                "CALENDARIOS_ALVO": list(cals_4) if cals_4 else ["EXCEP"],
            }
            rec4 = run_pipeline_job(GTFS_PIPE_DIR / "4_trajetos_alternativos.py", cfg4, modulo="Engenharia GTFS", titulo_job="Script 4 — Trajetos Alternativos")
            if rec4.sucesso:
                st.session_state["e4_last_csv"] = saida_4

    if "e4_last_csv" in st.session_state:
        render_csv_inspector(st.session_state["e4_last_csv"], titulo="Trajetos alternativos gerados", key_prefix="e4_res")

# ==============================================================================
# 5 & 10. FUSÃO MULTI-MODAL E DEDUPLICAÇÃO
# ==============================================================================
elif "5 & 10" in etapa_eng:
    section_header(
        "Central de fusão multi-modal e higienização de duplicatas",
        "Consolida todas as estratégias de junção do pipeline (Scripts 5, 5.1, 5.2, 5.3, 5.4, 5.5 e 10).",
        badge="Scripts 5..5.5 & 10",
        icon=":material/merge:",
    )

    estrategia = st.selectbox(
        "Estratégia de junção / higienização",
        [
            "5.5 · Processar _PROC unificado (preserva route_type 702/200 sem substituir insumos)",
            "5 · Juntar SPPO + BRT + etapas GTFS Rio",
            "5.1 · Juntar modal único (apenas SPPO, BRT ou Rio)",
            "5.2 · Concatenar múltiplos arquivos GTFS (.zip)",
            "5.3 · Juntar dois GTFS com substituição de rotas equivalentes",
            "5.4 · Eliminar duplicatas em linhas regulares (preserva 100% de EXCEP/desvios)",
            "10 · Juntar dois GTFS com prioridade de chave para o principal",
        ],
        key="e5_estrategia",
    )

    with st.container(border=True):
        if estrategia.startswith("5.5"):
            c1, c2 = st.columns(2)
            with c1:
                g_in = smart_file_input("GTFS _PROC unificado de entrada", ctx.gtfs_proc_padrao, key="e55_in", ctx=ctx, extensions=(".zip",))
                excl = st.text_input("Linhas a excluir (opcional, separadas por vírgula)", value="", key="e55_excl")
            with c2:
                g_combi = st.text_input("Saída GTFS Combinado", value=ctx.gtfs_combi_padrao, key="e55_combi")
                g_pub = st.text_input("Saída GTFS Público", value=ctx.gtfs_pub_padrao, key="e55_pub")

            if st.button("Executar Script 5.5", type="primary", icon=":material/play_arrow:", key="btn_55"):
                cfg = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "gtfs_processar": ctx.gtfs_processar,
                    "endereco_gtfs": g_in,
                    "endereco_gtfs_combi": g_combi,
                    "caminho_gtfs_pub": g_pub,
                    "linhas_excluir": [x.strip() for x in excl.split(",") if x.strip()],
                }
                run_pipeline_job(GTFS_PIPE_DIR / "5.5_juntar_gtfs_unificado.py", cfg, modulo="Fusão GTFS", titulo_job="Script 5.5 — Unificado")

        elif estrategia.startswith("5 ·"):
            c1, c2 = st.columns(2)
            with c1:
                g_sppo = smart_file_input("GTFS SPPO (_PROC)", f"{ctx.pasta_gtfs_ano}/sppo_{ctx.sufixo}_PROC.zip", key="e50_sppo", ctx=ctx)
                g_brt = smart_file_input("GTFS BRT (_PROC)", f"{ctx.pasta_gtfs_ano}/brt_{ctx.sufixo}_PROC.zip", key="e50_brt", ctx=ctx)
            with c2:
                etapa_rio = st.text_input("Etapa(s) GTFS Rio", value="ETAPA_01", key="e50_etapa")
                excl = st.text_input("Linhas a excluir (separadas por vírgula)", value="", key="e50_excl")
                g_out = st.text_input("Saída GTFS Combinado", value=ctx.gtfs_combi_padrao, key="e50_out")

            if st.button("Executar Script 5", type="primary", icon=":material/play_arrow:", key="btn_50"):
                cfg = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "gtfs_processar": ctx.gtfs_processar,
                    "etapa_gtfs_rio": etapa_rio,
                    "endereco_sppo": g_sppo,
                    "endereco_brt": g_brt,
                    "endereco_gtfs_combi": g_out,
                    "linhas_excluir": [x.strip() for x in excl.split(",") if x.strip()],
                }
                run_pipeline_job(GTFS_PIPE_DIR / "5_juntar_gtfs.py", cfg, modulo="Fusão GTFS", titulo_job="Script 5 — Juntar SPPO + BRT")

        elif estrategia.startswith("5.1"):
            c1, c2 = st.columns(2)
            with c1:
                mod_51 = st.selectbox("Modal a processar", ["rio", "brt", "sppo"], index=0, key="e51_mod")
                etapa_51 = st.text_input("Etapa GTFS Rio", value="ETAPA_01", key="e51_etapa")
            with c2:
                g_sppo = st.text_input("Endereço SPPO", value=f"{ctx.pasta_gtfs_ano}/sppo_{ctx.sufixo}_PROC.zip", key="e51_sppo")
                g_brt = st.text_input("Endereço BRT", value=f"{ctx.pasta_gtfs_ano}/brt_{ctx.sufixo}_PROC.zip", key="e51_brt")
                g_out = st.text_input("Endereço Saída", value=ctx.gtfs_combi_padrao, key="e51_out")

            if st.button("Executar Script 5.1", type="primary", icon=":material/play_arrow:", key="btn_51"):
                cfg = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "gtfs_processar": mod_51,
                    "etapa_gtfs_rio": etapa_51,
                    "endereco_sppo": g_sppo,
                    "endereco_brt": g_brt,
                    "endereco_gtfs_combi": g_out,
                }
                run_pipeline_job(GTFS_PIPE_DIR / "5.1_juntar_gtfs_sppo.py", cfg, modulo="Fusão GTFS", titulo_job="Script 5.1 — Modal Único")

        elif estrategia.startswith("5.2"):
            ups = st.file_uploader("Upload de múltiplos GTFS (.zip) — opcional", type=["zip"], accept_multiple_files=True, key="e52_up")
            lista_txt = st.text_area(
                "Ou informe um caminho .zip por linha",
                value=f"{ctx.pasta_gtfs_ano}/GTFS_Filtrado_1.zip\n{ctx.pasta_gtfs_ano}/GTFS_Filtrado_2.zip",
                key="e52_txt",
            )
            out_52 = st.text_input("GTFS concatenado de saída", value=f"{ctx.pasta_gtfs_ano}/gtfs_concatenado_{ctx.sufixo}.zip", key="e52_out")

            if st.button("Executar Script 5.2", type="primary", icon=":material/play_arrow:", key="btn_52"):
                temps = []
                entradas = []
                try:
                    if ups:
                        for uf in ups:
                            tf = tempfile.NamedTemporaryFile(delete=False, suffix=".zip")
                            tf.write(uf.getvalue())
                            tf.close()
                            temps.append(tf.name)
                            entradas.append(tf.name)
                    else:
                        entradas = [x.strip() for x in lista_txt.splitlines() if x.strip()]
                    run_pipeline_job(
                        GTFS_PIPE_DIR / "5.2_juntar_gtfs_simples.py",
                        {"INPUT_ZIPS": entradas, "OUTPUT_ZIP": out_52},
                        modulo="Fusão GTFS",
                        titulo_job="Script 5.2 — Concatenar Simples",
                    )
                finally:
                    for t in temps:
                        if os.path.exists(t):
                            os.remove(t)

        elif estrategia.startswith("5.3"):
            c1, c2 = st.columns(2)
            with c1:
                g1 = smart_file_input("GTFS 1 — Base (terá rotas equivalentes substituídas)", ctx.gtfs_combi_padrao, key="e53_g1", ctx=ctx)
                g2 = smart_file_input("GTFS 2 — Modificador (prevalece)", f"{ctx.pasta_gtfs_ano}/GTFS_Filtrado.zip", key="e53_g2", ctx=ctx)
            with c2:
                out_53 = st.text_input("GTFS de saída", value=f"{ctx.pasta_gtfs_ano}/gtfs_substituido_{ctx.sufixo}.zip", key="e53_out")

            if st.button("Executar Script 5.3", type="primary", icon=":material/play_arrow:", key="btn_53"):
                run_pipeline_job(
                    GTFS_PIPE_DIR / "5.3_juntar_gtfs_substituicao.py",
                    {"GTFS_1_PATH": g1, "GTFS_2_PATH": g2, "OUTPUT_ZIP": out_53},
                    modulo="Fusão GTFS",
                    titulo_job="Script 5.3 — Juntar c/ Substituição",
                )

        elif estrategia.startswith("5.4"):
            c1, c2 = st.columns(2)
            with c1:
                g_54 = smart_file_input("GTFS a deduplicar", ctx.gtfs_combi_padrao, key="e54_in", ctx=ctx)
            with c2:
                out_54 = st.text_input("GTFS limpo de saída (vazio sobrescreve a entrada)", value="", key="e54_out")

            if st.button("Executar Script 5.4", type="primary", icon=":material/play_arrow:", key="btn_54"):
                run_pipeline_job(
                    GTFS_PIPE_DIR / "5.4_eliminar_duplicatas_gtfs.py",
                    {"endereco_gtfs": g_54, "caminho_saida": out_54},
                    modulo="Fusão GTFS",
                    titulo_job="Script 5.4 — Eliminar Duplicatas",
                )

        else:  # Script 10
            c1, c2 = st.columns(2)
            with c1:
                gp_10 = smart_file_input("GTFS Principal (prioridade em conflito de IDs)", f"{ctx.pasta_gtfs_ano}/sppo_{ctx.sufixo}_FILTRADO.zip", key="e10_p", ctx=ctx)
                gs_10 = smart_file_input("GTFS Secundário", ctx.gtfs_proc_padrao, key="e10_s", ctx=ctx)
            with c2:
                out_10 = st.text_input("GTFS combinado de saída", value=f"{ctx.pasta_gtfs_ano}/sppo_{ctx.sufixo}_COMBINADO.zip", key="e10_out")

            if st.button("Executar Script 10", type="primary", icon=":material/play_arrow:", key="btn_10"):
                cfg10 = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "GTFS_PRINCIPAL": gp_10,
                    "GTFS_SECUNDARIO": gs_10,
                    "GTFS_SAIDA": out_10,
                }
                run_pipeline_job(GTFS_PIPE_DIR / "10_juntar_dois_gtfs.py", cfg10, modulo="Fusão GTFS", titulo_job="Script 10 — Juntar Dois GTFS")

# ==============================================================================
# 9 & SEPARADOR_GTFS. RECORTE E FILTRAGEM EM CASCATA
# ==============================================================================
else:
    section_header(
        "Bancada unificada de recorte e filtragem GTFS em cascata",
        "Integra os motores em memória do separar_GTFS (inclusão e exclusão de rotas com limpeza referencial completa) e o filtro de viagens por tabela de eventos (Script 9).",
        badge="separar_GTFS 1 & 2 + Script 9",
        icon=":material/content_cut:",
    )

    modo_recorte = st.segmented_control(
        "Operação de recorte",
        [
            "Extrair linhas específicas (separar_GTFS 1)",
            "Remover linhas específicas (separar_GTFS 2)",
            "Filtrar viagens por tabela de eventos/desvios (Script 9)",
        ],
        default="Extrair linhas específicas (separar_GTFS 1)",
        key="rec_modo",
    )

    with st.container(border=True):
        gtfs_rec_in = smart_file_input("Arquivo GTFS de entrada (.zip)", ctx.gtfs_combi_padrao, key="rec_gtfs_in", ctx=ctx, extensions=(".zip",))
        rotas_disponiveis: List[str] = []
        if gtfs_rec_in and Path(gtfs_rec_in).is_file():
            rotas_disponiveis = _listar_rotas_do_zip(gtfs_rec_in, Path(gtfs_rec_in).stat().st_mtime)

        if not modo_recorte or "Extrair linhas" in modo_recorte:
            c1, c2 = st.columns(2)
            with c1:
                preset_nome = st.selectbox(
                    "Preset rápido de linhas (ou Personalizado)",
                    ["Personalizado"] + list(PRESETS_ROTAS.keys()),
                    index=0,
                    key="rec_preset",
                )
                default_linhas = PRESETS_ROTAS[preset_nome] if preset_nome != "Personalizado" else (rotas_disponiveis[:5] if rotas_disponiveis else ["805"])

                if rotas_disponiveis and preset_nome == "Personalizado":
                    escolhidas = st.multiselect(
                        f"Linhas encontradas no GTFS ({len(rotas_disponiveis)} disponíveis)",
                        rotas_disponiveis,
                        default=[r for r in default_linhas if r in rotas_disponiveis],
                        key="rec_ms_inc",
                    )
                    linhas_finais = escolhidas
                else:
                    txt_linhas = st.text_area(
                        "Linhas a manter (route_short_name separadas por vírgula)",
                        value=", ".join(default_linhas),
                        height=110,
                        key="rec_txt_inc",
                    )
                    linhas_finais = [x.strip() for x in txt_linhas.replace("\n", ",").split(",") if x.strip()]

            with c2:
                cals_inc = st.pills(
                    "Filtrar calendários (vazio = todos)",
                    ["U_REG", "S_REG", "D_REG", "F_REG", "EXCEP"],
                    selection_mode="multi",
                    default=[],
                    key="rec_cals_inc",
                )
                rem_garagem = st.toggle("Remover automaticamente viagens de 'garagem'", value=True, key="rec_garagem")
                out_inc = st.text_input(
                    "GTFS filtrado de saída",
                    value=f"{ctx.pasta_gtfs_ano}/GTFS_Filtrado_{ctx.sufixo}.zip",
                    key="rec_out_inc",
                )

            if st.button("Extrair linhas em memória", type="primary", icon=":material/filter_alt:", key="btn_rec_inc"):
                cfg_inc = {
                    "INPUT_ZIP": gtfs_rec_in,
                    "OUTPUT_ZIP": out_inc,
                    "TARGET_ROUTES": linhas_finais,
                    "CALENDARIOS_ALVO": list(cals_inc) if cals_inc else [],
                    "REMOVER_GARAGEM": rem_garagem,
                }
                run_pipeline_job(
                    GTFS_PIPE_DIR / "separar_1_extract_gtfs.py",
                    cfg_inc,
                    modulo="Recorte GTFS",
                    titulo_job="separar_GTFS 1 — Extrair Linhas",
                )

        elif "Remover linhas" in modo_recorte:
            c1, c2 = st.columns(2)
            with c1:
                if rotas_disponiveis:
                    rem_sel = st.multiselect(
                        f"Selecione as linhas a remover ({len(rotas_disponiveis)} no GTFS)",
                        rotas_disponiveis,
                        default=[],
                        key="rec_ms_rem",
                    )
                    linhas_rem = rem_sel
                else:
                    txt_rem = st.text_area("Linhas a remover (separadas por vírgula)", value="SP324", key="rec_txt_rem")
                    linhas_rem = [x.strip() for x in txt_rem.replace("\n", ",").split(",") if x.strip()]
            with c2:
                out_rem = st.text_input(
                    "GTFS de saída (sem as linhas removidas)",
                    value=f"{ctx.pasta_gtfs_ano}/GTFS_SemRotas_{ctx.sufixo}.zip",
                    key="rec_out_rem",
                )

            if st.button("Remover linhas em cascata", type="primary", icon=":material/person_remove:", key="btn_rec_rem"):
                if not linhas_rem:
                    st.warning("Informe pelo menos uma linha para remover.")
                else:
                    cfg_rem = {
                        "INPUT_ZIP": gtfs_rec_in,
                        "OUTPUT_ZIP": out_rem,
                        "REMOVED_ROUTES": linhas_rem,
                    }
                    run_pipeline_job(
                        GTFS_PIPE_DIR / "separar_2_remove_gtfs.py",
                        cfg_rem,
                        modulo="Recorte GTFS",
                        titulo_job="separar_GTFS 2 — Remover Linhas",
                    )

        else:  # Script 9
            c1, c2 = st.columns(2)
            with c1:
                out_s9 = st.text_input(
                    "GTFS filtrado de saída",
                    value=f"{ctx.pasta_gtfs_ano}/sppo_{ctx.sufixo}_FILTRADO.zip",
                    key="rec_out_s9",
                )
            with c2:
                cals_s9 = st.pills(
                    "Calendários alvo",
                    ["EXCEP", "U", "S", "D"],
                    selection_mode="multi",
                    default=["EXCEP"],
                    key="rec_cals_s9",
                )

            up_s9 = st.file_uploader("Upload de tabela de eventos/desvios (CSV/TSV) — opcional", type=["csv", "tsv", "txt"], key="rec_up_s9")
            default_tsv = (
                "Serviço\tVista\tConsórcio\tSentido\tExtensão\tEvento\n"
                "104\tSão Conrado - Terminal Gentileza\tIntersul\tIda\t27.085\t[desvio_feira]\n"
                "104\tSão Conrado - Terminal Gentileza\tIntersul\tVolta\t26.369\t[desvio_feira]"
            )
            if up_s9 is not None:
                sep_u = "\t" if up_s9.name.endswith(("tsv", "txt")) else ","
                df_u = pd.read_csv(up_s9, sep=sep_u, dtype=str)
                lista_raw_9 = df_u.to_csv(index=False, sep="\t")
                st.caption(f":material/check_circle: Tabela carregada ({len(df_u)} registros).")
            else:
                lista_raw_9 = st.text_area("Tabela de filtro (TSV ou CSV)", value=default_tsv, height=180, key="rec_raw_s9")

            if st.button("Executar Script 9 (filtro por eventos)", type="primary", icon=":material/play_arrow:", key="btn_s9"):
                cfg9 = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "endereco_gtfs": gtfs_rec_in,
                    "caminho_saida": out_s9,
                    "CALENDARIOS_ALVO": list(cals_s9) if cals_s9 else ["EXCEP"],
                    "LISTA_FILTRO_RAW": lista_raw_9,
                }
                run_pipeline_job(GTFS_PIPE_DIR / "9_filtrar_gtfs_por_lista.py", cfg9, modulo="Recorte GTFS", titulo_job="Script 9 — Filtrar por Lista")
