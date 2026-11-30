"""Módulo 4 — Laboratório Geoespacial (Shapes 6, Extensões GIS 8/8.1 e Mapa Interativo Hausdorff PyDeck)."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pydeck as pdk
import streamlit as st
from pyproj import Geod
from shapely.geometry import LineString

from core.config_store import REPO_ROOT, StudyContext
from core.job_runner import run_pipeline_job
from ui.file_selector import smart_file_input
from ui.viewers import fmt_br, render_kpi_row, section_header

ctx: StudyContext = st.session_state.study_ctx
GIS_PIPE_DIR = REPO_ROOT / "pipelines" / "gis"
_GEOD = Geod(ellps="WGS84")


def _ler_txt_zip(zf: zipfile.ZipFile, nome: str) -> pd.DataFrame:
    cands = [f for f in zf.namelist() if f.lower().endswith(nome.lower())]
    if not cands:
        return pd.DataFrame()
    raw = zf.read(cands[0])
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, encoding="utf-8-sig")
    except Exception:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, encoding="latin-1")
    df.columns = [c.strip() for c in df.columns]
    return df


@st.cache_data(show_spinner="Processando geometrias e extensões geodésicas do GTFS...", max_entries=4)
def _processar_geometria_gtfs(caminho_zip: str, mtime: float) -> dict:
    with zipfile.ZipFile(caminho_zip, "r") as zf:
        df_ag = _ler_txt_zip(zf, "agency.txt")
        df_rt = _ler_txt_zip(zf, "routes.txt")
        df_tr = _ler_txt_zip(zf, "trips.txt")
        df_sh = _ler_txt_zip(zf, "shapes.txt")

    ag_map = dict(zip(df_ag["agency_id"], df_ag["agency_name"])) if {"agency_id", "agency_name"}.issubset(df_ag.columns) else {}
    df_rt["agency_name"] = df_rt["agency_id"].map(ag_map).fillna("N/D") if "agency_id" in df_rt.columns else "N/D"
    df_rt["servico"] = df_rt["route_short_name"].fillna(df_rt["route_id"]) if "route_short_name" in df_rt.columns else df_rt["route_id"]
    if "route_long_name" not in df_rt.columns:
        df_rt["route_long_name"] = ""

    df_sh["shape_pt_lat"] = pd.to_numeric(df_sh["shape_pt_lat"], errors="coerce")
    df_sh["shape_pt_lon"] = pd.to_numeric(df_sh["shape_pt_lon"], errors="coerce")
    df_sh["shape_pt_sequence"] = pd.to_numeric(df_sh["shape_pt_sequence"], errors="coerce").fillna(0).astype(int)
    df_sh = df_sh.dropna(subset=["shape_pt_lat", "shape_pt_lon", "shape_id"]).sort_values(["shape_id", "shape_pt_sequence"])

    shapes_info = {}
    for sid, grp in df_sh.groupby("shape_id"):
        lons = grp["shape_pt_lon"].tolist()
        lats = grp["shape_pt_lat"].tolist()
        if len(lons) < 2:
            continue
        ext_m = float(_GEOD.line_length(lons, lats))
        coords = list(zip(lons, lats))
        shapes_info[str(sid)] = {
            "coords": coords,
            "extensao_m": round(ext_m, 1),
            "wkt": LineString(coords).wkt,
        }

    # Exclui desvios com '[' e EXCEP para pegar o shape principal representativo
    tr_base = df_tr.copy()
    if "service_id" in tr_base.columns:
        tr_reg = tr_base[tr_base["service_id"] != "EXCEP"]
        if not tr_reg.empty:
            tr_base = tr_reg
    if "trip_headsign" in tr_base.columns:
        tr_sem_col = tr_base[~tr_base["trip_headsign"].fillna("").str.contains(r"\[", regex=True)]
        if not tr_sem_col.empty:
            tr_base = tr_sem_col

    merged = tr_base[["route_id", "trip_id", "trip_headsign", "direction_id", "shape_id"]].merge(
        df_rt[["route_id", "servico", "route_long_name", "agency_name"]], on="route_id", how="inner"
    )
    merged["sentido"] = merged.apply(
        lambda r: "Circular" if "circular" in str(r.get("trip_headsign", "")).lower() else ("Ida" if str(r.get("direction_id", "")) == "0" else "Volta"),
        axis=1,
    )
    resumo = (
        merged.groupby(["servico", "sentido", "trip_headsign", "route_long_name", "agency_name", "shape_id"])
        .size()
        .reset_index(name="qtd_viagens")
    )
    resumo = resumo[resumo["shape_id"].isin(shapes_info.keys())].sort_values(
        ["servico", "sentido", "qtd_viagens"], ascending=[True, True, False]
    )
    resumo["extensao_m"] = resumo["shape_id"].map(lambda s: shapes_info[s]["extensao_m"])
    return {"resumo": resumo, "shapes": shapes_info}


def _comparar_tracados(d_a: dict, d_b: dict, tol_hausdorff_m: float = 50.0) -> pd.DataFrame:
    from shapely import wkt as shp_wkt

    ra = d_a["resumo"].groupby(["servico", "sentido"]).first().reset_index()
    rb = d_b["resumo"].groupby(["servico", "sentido"]).first().reset_index()
    comp = pd.merge(ra, rb, on=["servico", "sentido"], how="outer", suffixes=("_a", "_b"), indicator=True)

    linhas = []
    for _, r in comp.iterrows():
        m = r["_merge"]
        sid_a = str(r["shape_id_a"]) if pd.notna(r.get("shape_id_a")) else ""
        sid_b = str(r["shape_id_b"]) if pd.notna(r.get("shape_id_b")) else ""
        ext_a = float(r["extensao_m_a"]) if pd.notna(r.get("extensao_m_a")) else 0.0
        ext_b = float(r["extensao_m_b"]) if pd.notna(r.get("extensao_m_b")) else 0.0
        cons = r.get("agency_name_b") if pd.notna(r.get("agency_name_b")) else r.get("agency_name_a", "")
        vista = r.get("route_long_name_b") if pd.notna(r.get("route_long_name_b")) else r.get("route_long_name_a", "")

        if m == "left_only":
            status = "➖ Rota removida (só Anterior)"
            desvio = np.nan
            dif = -ext_a
        elif m == "right_only":
            status = "➕ Rota nova (só Atual)"
            desvio = np.nan
            dif = ext_b
        else:
            dif = round(ext_b - ext_a, 1)
            ca = d_a["shapes"].get(sid_a, {}).get("coords", [])
            cb = d_b["shapes"].get(sid_b, {}).get("coords", [])
            if sid_a == sid_b and ca == cb:
                desvio = 0.0
                status = "🟢 Sem mudança (< 50 m)"
            elif ca and cb:
                ga = shp_wkt.loads(d_a["shapes"][sid_a]["wkt"])
                gb = shp_wkt.loads(d_b["shapes"][sid_b]["wkt"])
                desvio = round(float(ga.hausdorff_distance(gb) * 111139.0), 1)
                if desvio < tol_hausdorff_m:
                    status = "🟢 Sem mudança (< 50 m)"
                elif desvio <= 200.0:
                    status = "🟡 Mudança leve (50–200 m)"
                else:
                    status = "🔴 Mudança severa (> 200 m)"
            else:
                desvio = np.nan
                status = "Sem geometria"

        linhas.append({
            "Serviço": r["servico"],
            "Sentido": r["sentido"],
            "Consórcio": cons,
            "Vista": vista,
            "Status": status,
            "Desvio Hausdorff (m)": desvio,
            "Extensão Anterior (m)": ext_a,
            "Extensão Atual (m)": ext_b,
            "Delta Extensão (m)": dif,
            "Shape Anterior": sid_a,
            "Shape Atual": sid_b,
        })
    return pd.DataFrame(linhas)


modo_gis = st.segmented_control(
    "Ferramenta geoespacial",
    [
        ":material/satellite_alt: Auditoria visual de traçados (Mapa Hausdorff)",
        ":material/polyline: 6 · Gerar shapes vetoriais",
        ":material/straighten: 8 & 8.1 · Gerar extensões oficiais (EPSG:31983)",
    ],
    default=":material/satellite_alt: Auditoria visual de traçados (Mapa Hausdorff)",
    key="gis_tool_sel",
    label_visibility="collapsed",
)

# ==============================================================================
# 1. MAPA INTERATIVO HAUSDORFF (AUDITORIA_GTFS_APP INTEGRADO)
# ==============================================================================
if not modo_gis or "Mapa Hausdorff" in modo_gis:
    section_header(
        "Auditoria geoespacial comparativa de traçados GTFS (Hausdorff + PyDeck)",
        "Compara geometricamente dois feeds GTFS, classifica desvios espaciais (<50m, 50-200m, >200m) e sobrepõe os traçados Anterior (vermelho) e Atual (ciano) no mapa.",
        badge="GIS Visual",
        icon=":material/satellite_alt:",
    )

    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            gtfs_ant = smart_file_input("GTFS Anterior / Referência (.zip)", ctx.gtfs_combi_padrao, key="gis_ga", ctx=ctx, extensions=(".zip",))
        with c2:
            gtfs_atu = smart_file_input("GTFS Atual / Comparado (.zip)", ctx.gtfs_pub_padrao, key="gis_gb", ctx=ctx, extensions=(".zip",))

        if st.button("Processar comparação geoespacial", type="primary", icon=":material/map:", key="btn_gis_comp"):
            if not Path(gtfs_ant).is_file() or not Path(gtfs_atu).is_file():
                st.error("Selecione dois arquivos GTFS válidos para executar a auditoria espacial.")
            else:
                da = _processar_geometria_gtfs(gtfs_ant, Path(gtfs_ant).stat().st_mtime)
                db = _processar_geometria_gtfs(gtfs_atu, Path(gtfs_atu).stat().st_mtime)
                df_comp = _comparar_tracados(da, db)
                st.session_state["gis_comp_result"] = (df_comp, da["shapes"], db["shapes"])

    if "gis_comp_result" in st.session_state:
        df_comp, sh_a, sh_b = st.session_state["gis_comp_result"]
        n_sev = int(df_comp["Status"].str.contains("severa").sum())
        n_lev = int(df_comp["Status"].str.contains("leve").sum())
        n_nov = int(df_comp["Status"].str.contains("nova").sum())
        n_rem = int(df_comp["Status"].str.contains("removida").sum())

        render_kpi_row([
            ("Itinerários auditados", str(len(df_comp)), None),
            ("Mudanças severas (>200m)", str(n_sev), "Atenção crítica" if n_sev else "Nenhuma"),
            ("Mudanças leves (50–200m)", str(n_lev), None),
            ("Novas / Removidas", f"+{n_nov} / -{n_rem}", None),
        ])

        col_f1, col_f2 = st.columns([2, 2])
        with col_f1:
            statuses_disp = sorted(df_comp["Status"].unique().tolist())
            filtro_st = st.multiselect("Filtrar por classificação", statuses_disp, default=statuses_disp, key="gis_f_st")
        with col_f2:
            busca_lin = st.text_input("Buscar serviço ou vista", value="", key="gis_q_lin")

        vis_comp = df_comp[df_comp["Status"].isin(filtro_st)].copy()
        if busca_lin.strip():
            q = busca_lin.strip().lower()
            vis_comp = vis_comp[
                vis_comp["Serviço"].astype(str).str.lower().str.contains(q)
                | vis_comp["Vista"].astype(str).str.lower().str.contains(q)
            ]

        st.dataframe(vis_comp, width="stretch", hide_index=True, height=280)

        if not vis_comp.empty:
            opcoes_mapa = [
                f"{r['Serviço']} · {r['Sentido']} — {r['Status']} (Desvio: {fmt_br(r['Desvio Hausdorff (m)'], 1, unidade='m')})"
                for _, r in vis_comp.iterrows()
            ]
            idx_m = st.selectbox("Inspecionar traçado sobreposto no mapa", range(len(opcoes_mapa)), format_func=lambda i: opcoes_mapa[i], key="gis_map_sel")
            row_m = vis_comp.iloc[idx_m]
            coords_a = sh_a.get(row_m["Shape Anterior"], {}).get("coords", [])
            coords_b = sh_b.get(row_m["Shape Atual"], {}).get("coords", [])

            layers = []
            lons_all, lats_all = [], []
            if coords_a:
                lons_all.extend(p[0] for p in coords_a)
                lats_all.extend(p[1] for p in coords_a)
                layers.append(
                    pdk.Layer(
                        "PathLayer",
                        data=[{"path": coords_a, "name": f"Anterior ({row_m['Shape Anterior']})"}],
                        get_path="path",
                        get_color=[239, 68, 68, 220],
                        width_scale=20,
                        width_min_pixels=4,
                        get_width=4,
                        pickable=True,
                    )
                )
            if coords_b:
                lons_all.extend(p[0] for p in coords_b)
                lats_all.extend(p[1] for p in coords_b)
                layers.append(
                    pdk.Layer(
                        "PathLayer",
                        data=[{"path": coords_b, "name": f"Atual ({row_m['Shape Atual']})"}],
                        get_path="path",
                        get_color=[56, 189, 248, 245],
                        width_scale=20,
                        width_min_pixels=2,
                        get_width=2,
                        pickable=True,
                    )
                )

            c_lon = float(np.mean(lons_all)) if lons_all else -43.2096
            c_lat = float(np.mean(lats_all)) if lats_all else -22.9035
            tema_escuro = getattr(st.context.theme, "type", "dark") != "light"
            estilo_mapa = "dark" if tema_escuro else "light"

            st.caption(":red[━━ Traçado Anterior (GTFS A)] · :blue[━━ Traçado Atual (GTFS B)]")
            st.pydeck_chart(
                pdk.Deck(
                    layers=layers,
                    initial_view_state=pdk.ViewState(latitude=c_lat, longitude=c_lon, zoom=12),
                    map_style=estilo_mapa,
                    tooltip={"text": "{name}"},
                ),
                width="stretch",
            )

# ==============================================================================
# 2. SCRIPT 6 — GERAR SHAPES
# ==============================================================================
elif "6 · Gerar shapes" in modo_gis:
    section_header(
        "Geração de arquivos vetoriais geoespaciais (Shapes)",
        "Converte shapes.txt em camadas geoespaciais prontas para SIG (QGIS / ArcGIS).",
        badge="Script 6",
        icon=":material/polyline:",
    )
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            g6 = smart_file_input("GTFS de entrada", ctx.gtfs_pub_padrao, key="g6_in", ctx=ctx)
        with c2:
            out6 = st.text_input("Pasta de saída dos shapes", value=f"{ctx.BASE_DADOS}/shapes/{ctx.ano_gtfs}", key="g6_out")

        if st.button("Executar Script 6 — Gerar Shapes", type="primary", icon=":material/play_arrow:", key="btn_g6"):
            cfg6 = {
                "BASE_DADOS": ctx.BASE_DADOS,
                "ano_gtfs": ctx.ano_gtfs,
                "mes_gtfs": ctx.mes_gtfs,
                "estudo_gtfs": ctx.estudo_gtfs,
                "endereco_gtfs_combi": g6,
                "pasta_shape_sppo": out6,
            }
            run_pipeline_job(GIS_PIPE_DIR / "6_gerar_shapes.py", cfg6, modulo="Lab Geoespacial", titulo_job="Script 6 — Gerar Shapes")

# ==============================================================================
# 3. SCRIPTS 8 & 8.1 — EXTENSÕES OFICIAIS EPSG:31983
# ==============================================================================
else:
    section_header(
        "Cálculo oficial de extensões de linha (GIS EPSG:31983)",
        "Calcula o comprimento métrico oficial por itinerário excluindo viagens EXCEP e desvios ('[' no headsign).",
        badge="Scripts 8 & 8.1",
        icon=":material/straighten:",
    )
    var_8 = st.segmented_control("Variante", ["8 · Padrão (SPPO)", "8.1 · Formato GTFS Rio"], default="8 · Padrão (SPPO)", key="g8_var")
    with st.container(border=True):
        if not var_8 or var_8.startswith("8 ·"):
            g8 = smart_file_input("GTFS de entrada", ctx.gtfs_pub_padrao, key="g8_in", ctx=ctx)
            if st.button("Executar Script 8", type="primary", icon=":material/play_arrow:", key="btn_g8"):
                cfg8 = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "mes_gtfs": ctx.mes_gtfs,
                    "estudo_gtfs": ctx.estudo_gtfs,
                    "endereco_gtfs": g8,
                }
                run_pipeline_job(GIS_PIPE_DIR / "8_gerar_extensoes.py", cfg8, modulo="Lab Geoespacial", titulo_job="Script 8 — Gerar Extensões")
        else:
            c1, c2 = st.columns(2)
            with c1:
                suf_81 = st.text_input("Sufixo Rio", value=f"rio_{ctx.ano_gtfs}-{ctx.mes_gtfs}", key="g81_suf")
            with c2:
                g81 = smart_file_input("GTFS Rio de entrada", f"{ctx.pasta_gtfs_ano}/rio_{ctx.ano_gtfs}-{ctx.mes_gtfs}.zip", key="g81_in", ctx=ctx)
            if st.button("Executar Script 8.1", type="primary", icon=":material/play_arrow:", key="btn_g81"):
                cfg81 = {
                    "BASE_DADOS": ctx.BASE_DADOS,
                    "BASE_RESULTADOS": ctx.BASE_RESULTADOS,
                    "ano_gtfs": ctx.ano_gtfs,
                    "sufixo": suf_81,
                    "endereco_gtfs": g81,
                }
                run_pipeline_job(GIS_PIPE_DIR / "8.1_gerar_extensoes_rio.py", cfg81, modulo="Lab Geoespacial", titulo_job="Script 8.1 — Extensões Rio")
