"""Módulo 6 — Validação, Auditoria e Retificação (validacao_gtfs 0..5 + auditoria_app IVK)."""

from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

from core.config_store import REPO_ROOT, StudyContext
from core.job_runner import run_pipeline_job
from ui.file_selector import smart_file_input
from ui.viewers import fmt_br, render_csv_inspector, render_kpi_row, section_header

ctx: StudyContext = st.session_state.study_ctx
VAL_DIR = REPO_ROOT / "pipelines" / "validacao"


def _calc_ivk(df: pd.DataFrame) -> float:
    faixa_pattern = re.compile(r"(\d{2}:\d{2}-\d{2}:\d{2})|(\d{2}h à \d{2}h)")
    cols_all_km = [c for c in df.columns if any(x in c.lower() for x in ["km", "quilometragem", "extensão", "extensao"])]
    cols_all_part = [c for c in df.columns if any(x in c.lower() for x in ["partida", "viagem"])]

    cols_tot_km = [c for c in cols_all_km if not faixa_pattern.search(c)]
    cols_tot_part = [c for c in cols_all_part if not faixa_pattern.search(c)]

    f_km = cols_tot_km if cols_tot_km else cols_all_km
    f_part = cols_tot_part if cols_tot_part else cols_all_part
    if not f_km or not f_part:
        return 0.0

    df_km = df[f_km].apply(lambda s: pd.to_numeric(s.astype(str).str.replace(",", "."), errors="coerce"))
    df_part = df[f_part].apply(lambda s: pd.to_numeric(s.astype(str).str.replace(",", "."), errors="coerce"))
    km_total = float(df_km.sum().sum())
    part_total = float(df_part.sum().sum())
    return part_total / km_total if km_total > 0 else 0.0


def _ler_tabela_os_flex(caminho: str) -> pd.DataFrame:
    p = Path(caminho)
    if p.suffix.lower() == ".parquet":
        return pd.read_parquet(p)
    primeira = p.open("rb").readline().decode("utf-8-sig", errors="ignore")
    sep = ";" if primeira.count(";") >= primeira.count(",") else ","
    dec = "," if sep == ";" else "."
    df = pd.read_csv(p, sep=sep, decimal=dec, encoding="utf-8-sig")
    for c in df.columns:
        if any(k in c.lower() for k in ["partida", "quilometragem", "extens", "viagen", "km"]):
            if df[c].dtype == object:
                conv = pd.to_numeric(df[c].astype(str).str.strip().str.replace(",", "."), errors="coerce")
                if conv.notna().any():
                    df[c] = conv.fillna(0)
    return df


ferramenta = st.segmented_control(
    "Bancada de qualidade e conformidade",
    [
        ":material/verified: 1 · Validador estrutural (41 checks + PDF)",
        ":material/troubleshoot: 2 & 5 · OS × GTFS e Retificação",
        ":material/compare_arrows: 3 · Comparar duas OS & IVK",
        ":material/difference: 4 · Comparar dois GTFS",
    ],
    default=":material/verified: 1 · Validador estrutural (41 checks + PDF)",
    key="val_tool_sel",
    label_visibility="collapsed",
)

# ==============================================================================
# 1. VALIDADOR OFICIAL 41 CHECKS + PDF EXECUTIVO
# ==============================================================================
if not ferramenta or "1 · Validador" in ferramenta:
    section_header(
        "Validador oficial de conformidade GTFS & contratos dbt",
        "Executa as 41 verificações automatizadas (integridade relacional, invariante 1:1 frequencies, monotonicidade temporal, extensões e OS × GTFS) e gera o PDF executivo.",
        badge="Scripts 0 & 1",
        icon=":material/verified:",
    )

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            gtfs_alvo = smart_file_input(
                "Arquivo GTFS a validar (.zip)",
                ctx.gtfs_combi_padrao,
                key="v1_gtfs",
                ctx=ctx,
                extensions=(".zip",),
            )
            os_alvo = smart_file_input(
                "Tabela de Ordem de Serviço (.csv)",
                ctx.os_csv_padrao,
                key="v1_os",
                ctx=ctx,
                extensions=(".csv",),
            )
        with c2:
            etapa_val = st.segmented_control(
                "Etapa de validação",
                ["saida", "entrada", "todas"],
                default="saida",
                key="v1_etapa",
            ) or "saida"
            estudo_tag = st.text_input("Identificador do estudo no relatório", value=ctx.sufixo, key="v1_estudo")
            pasta_out = st.text_input(
                "Pasta de saída dos relatórios",
                value=f"{ctx.BASE_RESULTADOS}/validacoes_snapshot",
                key="v1_out_dir",
            )

        if st.button("Executar validação completa", type="primary", icon=":material/play_arrow:", key="btn_run_v1"):
            Path(pasta_out).mkdir(parents=True, exist_ok=True)
            cfg = {
                "gtfs_path": gtfs_alvo,
                "os_path": os_alvo,
                "output_dir": pasta_out,
                "estudo": estudo_tag,
            }
            rec = run_pipeline_job(
                VAL_DIR / "1_validar_gtfs.py",
                cfg,
                extra_cli_args=["--etapa", etapa_val],
                modulo="Validação",
                titulo_job=f"Validador GTFS ({etapa_val})",
            )
            st.session_state["v1_last_dir"] = pasta_out
            st.session_state["v1_last_estudo"] = estudo_tag

    pasta_inspecao = st.session_state.get("v1_last_dir", f"{ctx.BASE_RESULTADOS}/validacoes_snapshot")
    estudo_inspecao = st.session_state.get("v1_last_estudo", ctx.sufixo)
    arq_csv_val = Path(pasta_inspecao) / f"relatorio_validacao_{estudo_inspecao}.csv"
    arq_pdf_val = VAL_DIR / "relatorio_consolidado_gtfs.pdf"
    if not arq_pdf_val.is_file():
        arq_pdf_val = Path(pasta_inspecao) / "relatorio_consolidado_gtfs.pdf"

    if arq_csv_val.is_file():
        try:
            df_v = pd.read_csv(arq_csv_val, sep=None, engine="python", dtype=str)
            if "status" in df_v.columns:
                n_ok = int((df_v["status"] == "OK").sum())
                n_av = int((df_v["status"] == "AVISO").sum())
                n_er = int((df_v["status"] == "ERRO").sum())
                render_kpi_row([
                    ("Total de verificações", str(len(df_v)), estudo_inspecao),
                    ("Aprovados [OK]", str(n_ok), "Conformidade"),
                    ("Avisos [AVISO]", str(n_av), "Atenção operacional"),
                    ("Erros críticos [ERRO]", str(n_er), "Bloqueante" if n_er > 0 else "Zero falhas"),
                ])
        except Exception:
            pass
        render_csv_inspector(arq_csv_val, titulo="Relatório analítico dos checks", key_prefix="v1_res")

    if arq_pdf_val.is_file():
        st.download_button(
            "Baixar relatório executivo consolidado (PDF)",
            data=arq_pdf_val.read_bytes(),
            file_name=f"relatorio_consolidado_{estudo_inspecao}.pdf",
            mime="application/pdf",
            icon=":material/picture_as_pdf:",
            key="dl_pdf_v1",
        )

# ==============================================================================
# 2 & 5. COMPARADOR OS x GTFS + RETIFICADOR AUTOMÁTICO
# ==============================================================================
elif "2 & 5" in ferramenta:
    section_header(
        "Auditoria de conteúdo OS × GTFS e retificação operacional",
        "Compara a grade de partidas da OS contra a reexpansão do GTFS por tipo de dia e permite retificar automaticamente o GTFS assumindo a OS como verdade.",
        badge="Scripts 2 & 5",
        icon=":material/troubleshoot:",
    )

    col_comp, col_ret = st.columns([3, 2])
    with col_comp:
        with st.container(border=True):
            st.markdown("**:material/analytics: Etapa A — Comparar partidas OS × GTFS (`Script 2`)**")
            os_p2 = smart_file_input("Arquivo OS (.csv)", ctx.os_csv_padrao, key="v2_os", ctx=ctx, extensions=(".csv",))
            gtfs_p2 = smart_file_input("Arquivo GTFS (.zip)", ctx.gtfs_combi_padrao, key="v2_gtfs", ctx=ctx, extensions=(".zip",))

            c_f, c_p = st.columns(2)
            with c_f:
                formula = st.selectbox("Fórmula de reexpansão", ["ceil", "floor", "floor_mais_1"], index=0, key="v2_formula")
            with c_p:
                prefixo_v2 = st.text_input("Prefixo dos relatórios", value=f"os_vs_gtfs_{ctx.sufixo}", key="v2_pref")

            pasta_v2 = f"{ctx.BASE_RESULTADOS}/validacoes_snapshot"
            if st.button("Comparar OS × GTFS", type="primary", icon=":material/search:", key="btn_v2", width="stretch"):
                Path(pasta_v2).mkdir(parents=True, exist_ok=True)
                cfg2 = {
                    "os_path": os_p2,
                    "gtfs_path": gtfs_p2,
                    "output_dir": pasta_v2,
                    "prefixo": prefixo_v2,
                    "formula": formula,
                    "fail_se_ausente": False,
                }
                run_pipeline_job(VAL_DIR / "2_comparar_os_gtfs.py", cfg2, modulo="Validação", titulo_job="Comparar OS × GTFS")
                st.session_state["v2_last_prefix"] = (pasta_v2, prefixo_v2)

    with col_ret:
        with st.container(border=True):
            st.markdown("**:material/auto_fix_high: Etapa B — Retificar GTFS com a OS (`Script 5`)**")
            st.caption("Sincroniza headways (invariante 1:1), cria `SN805` (`O0805AAN0A`) se presente na OS e preserva `EXCEP`/desvios.")
            dias_ret = st.pills(
                "Tipos de dia a retificar",
                ["domingo", "dia util", "sabado", "ponto facultativo"],
                selection_mode="multi",
                default=["domingo"],
                key="v5_dias",
            )
            default_ret_out = str(Path(gtfs_p2).with_name(f"{Path(gtfs_p2).stem}_retificado.zip")).replace("\\", "/") if gtfs_p2 else f"{ctx.pasta_gtfs_ano}/gtfs_retificado_{ctx.sufixo}.zip"
            saida_ret = st.text_input("Caminho do GTFS retificado de saída", value=default_ret_out, key="v5_out")

            if st.button("Retificar GTFS assumindo OS como verdade", icon=":material/build:", key="btn_v5", width="stretch"):
                if not dias_ret:
                    st.warning("Selecione ao menos um tipo de dia para retificar.")
                else:
                    cfg5 = {
                        "os": os_p2,
                        "gtfs": gtfs_p2,
                        "saida": saida_ret,
                        "tipos_dia": list(dias_ret),
                    }
                    rec5 = run_pipeline_job(VAL_DIR / "5_retificar_gtfs_com_os.py", cfg5, modulo="Retificação", titulo_job="Retificar GTFS pela OS")
                    if rec5.sucesso and Path(saida_ret).is_file():
                        st.success(f"GTFS retificado gravado em `{saida_ret}`!", icon=":material/check_circle:")

    if "v2_last_prefix" in st.session_state:
        p_dir, pref = st.session_state["v2_last_prefix"]
        res_txt = Path(p_dir) / f"resumo_{pref}.txt"
        serv_csv = Path(p_dir) / f"relatorio_{pref}_servicos.csv"
        cel_csv = Path(p_dir) / f"relatorio_{pref}_celulas.csv"
        if res_txt.is_file():
            with st.expander("Resumo executivo da comparação OS × GTFS", expanded=True, icon=":material/summarize:"):
                st.code(res_txt.read_text(encoding="utf-8", errors="replace"), language="text")
        render_csv_inspector(serv_csv, titulo="Classificação por serviço", key_prefix="v2_serv")
        render_csv_inspector(cel_csv, titulo="Comparação célula a célula (serviço × sentido × faixa)", key_prefix="v2_cel")

# ==============================================================================
# 3. COMPARADOR DUAS OS & AUDITORIA EXECUTIVA IVK
# ==============================================================================
elif "3 · Comparar duas OS" in ferramenta:
    section_header(
        "Comparação entre duas Ordens de Serviço e auditoria de eficiência (IVK)",
        "Une o comparador analítico de faixas e extensões (Script 3) ao painel executivo de variação quinzenal e IVK (auditoria_app).",
        badge="Script 3 + Auditoria OS",
        icon=":material/compare_arrows:",
    )

    sub_modo_os = st.segmented_control(
        "Modo de auditoria entre OS",
        ["Grade completa & extensões (Script 3)", "Painel executivo IVK & variação quinzenal (CSV/Parquet)"],
        default="Grade completa & extensões (Script 3)",
        key="v3_submodo",
    )

    c1, c2 = st.columns(2)
    with c1:
        os_a = smart_file_input("OS de Referência / Anterior (A)", ctx.os_csv_padrao, key="v3_osa", ctx=ctx, extensions=(".csv", ".parquet"))
    with c2:
        os_b = smart_file_input("OS Comparada / Atual (B)", ctx.os_csv_padrao, key="v3_osb", ctx=ctx, extensions=(".csv", ".parquet"))

    if not sub_modo_os or "Script 3" in sub_modo_os:
        with st.container(border=True):
            cp1, cp2 = st.columns(2)
            with cp1:
                pref_3 = st.text_input("Prefixo dos relatórios", value=f"comp_os_{ctx.sufixo}", key="v3_pref")
            with cp2:
                out_3 = st.text_input("Pasta de saída", value=f"{ctx.BASE_RESULTADOS}/validacoes_snapshot", key="v3_out")

            if st.button("Executar comparação detalhada OS × OS", type="primary", icon=":material/play_arrow:", key="btn_v3"):
                Path(out_3).mkdir(parents=True, exist_ok=True)
                cfg3 = {"end_os_a": os_a, "end_os_b": os_b, "prefixo": pref_3, "pasta_saida": out_3}
                run_pipeline_job(VAL_DIR / "3_comparar_duas_os.py", cfg3, modulo="Validação", titulo_job="Comparar duas OS")
                st.session_state["v3_last"] = (out_3, pref_3)

        if "v3_last" in st.session_state:
            o3, p3 = st.session_state["v3_last"]
            txt3 = Path(o3) / f"resumo_{p3}.txt"
            if txt3.is_file():
                with st.expander("Resumo da comparação OS × OS", expanded=True, icon=":material/description:"):
                    st.code(txt3.read_text(encoding="utf-8", errors="replace"), language="text")
            render_csv_inspector(Path(o3) / f"relatorio_{p3}_extensoes.csv", titulo="Comparação de extensões por sentido", key_prefix="v3_ext")
            render_csv_inspector(Path(o3) / f"relatorio_{p3}_servicos.csv", titulo="Totais por serviço e sentido", key_prefix="v3_srv")
            render_csv_inspector(Path(o3) / f"relatorio_{p3}_celulas.csv", titulo="Grade completa por faixa horária", key_prefix="v3_cel")
    else:
        if st.button("Calcular indicadores executivos e IVK", type="primary", icon=":material/query_stats:", key="btn_ivk"):
            if not Path(os_a).is_file() or not Path(os_b).is_file():
                st.error("Selecione dois arquivos existentes (.csv ou .parquet) para calcular o IVK.")
            else:
                antigo = _ler_tabela_os_flex(os_a)
                novo = _ler_tabela_os_flex(os_b)
                chaves = [c for c in ["Serviço", "Vista", "Consórcio", "Sentido"] if c in antigo.columns and c in novo.columns]
                if not chaves:
                    st.error("Colunas de chave ('Serviço', 'Vista', 'Consórcio') não identificadas nos dois arquivos.")
                else:
                    ivk_ant = _calc_ivk(antigo)
                    ivk_atu = _calc_ivk(novo)
                    var_ivk = ((ivk_atu / ivk_ant) - 1.0) * 100.0 if ivk_ant > 0 else 0.0

                    lin_ant = antigo[chaves].drop_duplicates()
                    lin_nov = novo[chaves].drop_duplicates()
                    novas = pd.merge(lin_nov, lin_ant, on=chaves, how="left", indicator=True).query("_merge == 'left_only'").drop(columns=["_merge"])
                    excluidas = pd.merge(lin_ant, lin_nov, on=chaves, how="left", indicator=True).query("_merge == 'left_only'").drop(columns=["_merge"])

                    num_cols = [c for c in antigo.select_dtypes(include=[np.number]).columns if c not in chaves and c in novo.columns]
                    ant_l = antigo.melt(id_vars=chaves, value_vars=num_cols, var_name="Campo", value_name="Valor_Anterior")
                    nov_l = novo.melt(id_vars=chaves, value_vars=num_cols, var_name="Campo", value_name="Valor_Atual")
                    comp = pd.merge(ant_l, nov_l, on=chaves + ["Campo"], how="outer")
                    comp["Valor_Anterior"] = comp["Valor_Anterior"].fillna(0)
                    comp["Valor_Atual"] = comp["Valor_Atual"].fillna(0)
                    comp["Diferenca"] = (comp["Valor_Atual"] - comp["Valor_Anterior"]).round(3)
                    comp = comp[comp["Diferenca"] != 0]

                    render_kpi_row([
                        ("IVK Referência (A)", f"{ivk_ant:.5f}", None),
                        ("IVK Comparado (B)", f"{ivk_atu:.5f}", f"{var_ivk:+.2f}% eficiência"),
                        ("Linhas novas em B", str(len(novas)), "Inclusões"),
                        ("Linhas removidas de A", str(len(excluidas)), "Exclusões"),
                    ])

                    t_dif, t_nov, t_exc = st.tabs(["Campos alterados", f"Novas linhas ({len(novas)})", f"Linhas excluídas ({len(excluidas)})"])
                    with t_dif:
                        st.dataframe(comp, width="stretch", hide_index=True)
                    with t_nov:
                        st.dataframe(novas, width="stretch", hide_index=True)
                    with t_exc:
                        st.dataframe(excluidas, width="stretch", hide_index=True)

# ==============================================================================
# 4. COMPARADOR OPERACIONAL DOIS GTFS
# ==============================================================================
else:
    section_header(
        "Comparador operacional entre dois feeds GTFS",
        "Reexpande partidas com a convenção oficial do pipeline, calcula extensão GIS (EPSG:31983 sem desvios/EXCEP) e cruza A × B nas 14 faixas horárias.",
        badge="Script 4",
        icon=":material/difference:",
    )
    st.caption(":material/map: Para comparar geometricamente os traçados no mapa interativo com distância de Hausdorff, acesse também o **Laboratório geoespacial**.")

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            gtfs_4a = smart_file_input("GTFS de Referência (A)", ctx.gtfs_combi_padrao, key="v4_ga", ctx=ctx, extensions=(".zip",))
            gtfs_4b = smart_file_input("GTFS Comparado (B)", ctx.gtfs_pub_padrao, key="v4_gb", ctx=ctx, extensions=(".zip",))
        with c2:
            dias_4 = st.pills(
                "Tipos de dia",
                ["du", "sab", "dom", "pf"],
                selection_mode="multi",
                default=["du", "sab", "dom", "pf"],
                key="v4_dias",
            )
            pref_4 = st.text_input("Prefixo dos relatórios", value=f"gtfs_a_vs_b_{ctx.sufixo}", key="v4_pref")
            out_4 = st.text_input("Pasta de saída", value=f"{ctx.BASE_RESULTADOS}/validacoes_snapshot", key="v4_out")
            excl_4 = st.text_input("Linhas a excluir (separadas por vírgula)", value="", key="v4_excl")

        if st.button("Comparar feeds GTFS A × B", type="primary", icon=":material/play_arrow:", key="btn_v4"):
            Path(out_4).mkdir(parents=True, exist_ok=True)
            linhas_ex = [x.strip() for x in excl_4.split(",") if x.strip()]
            cfg4 = {
                "end_gtfs_a": gtfs_4a,
                "end_gtfs_b": gtfs_4b,
                "prefixo": pref_4,
                "pasta_saida": out_4,
                "tipos_dia": list(dias_4) if dias_4 else ["du", "sab", "dom", "pf"],
                "linhas_excluir": linhas_ex,
                "BASE_DADOS": ctx.BASE_DADOS,
            }
            run_pipeline_job(VAL_DIR / "4_comparar_dois_gtfs.py", cfg4, modulo="Validação", titulo_job="Comparar dois GTFS")
            st.session_state["v4_last"] = (out_4, pref_4)

    if "v4_last" in st.session_state:
        o4, p4 = st.session_state["v4_last"]
        txt4 = Path(o4) / f"resumo_{p4}.txt"
        if txt4.is_file():
            with st.expander("Resumo executivo GTFS A × B", expanded=True, icon=":material/description:"):
                st.code(txt4.read_text(encoding="utf-8", errors="replace"), language="text")
        render_csv_inspector(Path(o4) / f"relatorio_{p4}_servicos.csv", titulo="Totais e extensões GIS por serviço", key_prefix="v4_srv")
        render_csv_inspector(Path(o4) / f"relatorio_{p4}_celulas.csv", titulo="Diferenças de partidas por faixa horária", key_prefix="v4_cel")
