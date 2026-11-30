"""Módulo 5 (Geoespacial) — Rua a Rua: Cruzamento espacial GTFS × Malha Viária / OSM."""

from __future__ import annotations

from pathlib import Path

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from core.config_store import StudyContext
from rua_a_rua_core.geo_processor.cache_manager import CacheManager
from rua_a_rua_core.geo_processor.gtfs_handler import GTFSHandler
from rua_a_rua_core.geo_processor.osm_handler import OSMHandler
from rua_a_rua_core.geo_processor.shapefile_handler import ShapefileHandler
from rua_a_rua_core.geo_processor.spatial_ops import SpatialOps
from rua_a_rua_core.utils.export_handler import ExportHandler
from rua_a_rua_core.utils.validators import Validators
from ui.file_selector import smart_file_input
from ui.viewers import render_kpi_row, section_header

ctx: StudyContext = st.session_state.study_ctx
CacheManager.init_session_state()

etapa_rua = st.segmented_control(
    "Etapa Rua a Rua",
    [
        ":material/public: 1 · Baixar malha OpenStreetMap",
        ":material/upload_file: 2 · Carregar GTFS e Shapefile",
        ":material/route: 3 · Cruzamento espacial e mapa",
    ],
    default=":material/upload_file: 2 · Carregar GTFS e Shapefile",
    key="rua_stage_sel",
    label_visibility="collapsed",
)

# ==============================================================================
# 1. DOWNLOADER OPENSTREETMAP (OSM)
# ==============================================================================
if etapa_rua and "1 · Baixar" in etapa_rua:
    section_header(
        "Obter malha viária do OpenStreetMap",
        "Baixa automaticamente trechos e nomes de logradouros de qualquer bairro ou cidade para cruzar com o GTFS.",
        badge="rua-a-rua · OSM",
        icon=":material/public:",
    )

    with st.container(border=True):
        c1, c2 = st.columns([2, 1])
        with c1:
            place_input = st.text_input(
                "Localidade (Bairro, Cidade, Estado)",
                placeholder="Ex: Copacabana, Rio de Janeiro, Brazil",
                key="rua_osm_place",
            )
        with c2:
            dl_fmt = st.selectbox("Formato de exportação", ["Shapefile (ZIP)", "GeoJSON"], key="rua_osm_fmt")

        if st.button("Buscar malha viária no OSM", type="primary", icon=":material/travel_explore:", key="btn_rua_osm"):
            if not place_input.strip():
                st.warning("Informe uma localidade para consultar.")
            else:
                with st.spinner(f"Consultando OpenStreetMap para '{place_input}'…"):
                    try:
                        shp_data, exp_bytes = OSMHandler.process_osm_to_data(place_input.strip(), output_format=dl_fmt)
                        CacheManager.set(CacheManager.SHAPEFILE_DATA_KEY, shp_data)
                        CacheManager.set(CacheManager.SELECTED_SHAPEFILE_KEY, f"OSM: {place_input.strip()}")
                        CacheManager.clear_analysis_results()

                        render_kpi_row([
                            ("Trechos encontrados", f"{len(shp_data.geodataframe):,}".replace(",", "."), place_input.strip()),
                            ("Coluna de logradouro", str(shp_data.street_column), "Carregado em memória"),
                        ])
                        slug = place_input.strip().replace(" ", "_").lower()
                        ext_f = "geojson" if dl_fmt == "GeoJSON" else "zip"
                        mime_f = "application/geo+json" if dl_fmt == "GeoJSON" else "application/zip"
                        st.download_button(
                            f"Baixar malha OSM (.{ext_f})",
                            data=exp_bytes,
                            file_name=f"osm_{slug}.{ext_f}",
                            mime=mime_f,
                            icon=":material/download:",
                        )
                    except Exception as exc:
                        st.error(f"Erro ao consultar OSM: {exc}")

# ==============================================================================
# 2. CARREGAR GTFS E SHAPEFILE DE LOGRADOUROS
# ==============================================================================
elif not etapa_rua or "2 · Carregar" in etapa_rua:
    section_header(
        "Carregar GTFS e malha de logradouros (Shapefile)",
        "Selecione o GTFS do estudo (ou envie um ZIP) e o Shapefile de ruas (ou utilize a malha baixada do OSM na etapa 1).",
        badge="rua-a-rua · Insumos",
        icon=":material/upload_file:",
    )

    c_g, c_s = st.columns(2)
    with c_g:
        with st.container(border=True):
            st.markdown("**:material/directions_bus: 1. Feed GTFS (.zip)**")
            gtfs_p = smart_file_input(
                "Arquivo GTFS",
                ctx.gtfs_pub_padrao,
                key="rua_gtfs_in",
                ctx=ctx,
                extensions=(".zip",),
            )
            if gtfs_p and Path(gtfs_p).is_file():
                if st.button("Carregar GTFS na memória do Rua a Rua", type="primary", icon=":material/memory:", key="btn_rua_load_g", width="stretch"):
                    raw_b = Path(gtfs_p).read_bytes()
                    ok, msg = Validators.validate_gtfs_upload(raw_b, Path(gtfs_p).name)
                    if not ok:
                        st.error(msg)
                    else:
                        with st.spinner("Processando shapes e rotas do GTFS…"):
                            g_data = GTFSHandler.load_gtfs(raw_b, file_path=Path(gtfs_p))
                            CacheManager.set(CacheManager.UPLOAD_GTFS_KEY, Path(gtfs_p).name)
                            CacheManager.set(CacheManager.GTFS_DATA_KEY, g_data)
                            CacheManager.clear_analysis_results()
                            st.success(f"GTFS carregado: {len(g_data.shapes)} shapes ({g_data.crs}).")

            if CacheManager.has_gtfs_data():
                gd = CacheManager.get(CacheManager.GTFS_DATA_KEY)
                st.caption(f":green[:material/check_circle: Em memória:] `{CacheManager.get(CacheManager.UPLOAD_GTFS_KEY)}` · {len(gd.shapes)} shapes")

    with c_s:
        with st.container(border=True):
            st.markdown("**:material/signpost: 2. Shapefile de logradouros (.zip)**")
            up_shp = st.file_uploader("Upload de Shapefile.zip (com .shp, .shx, .dbf)", type=["zip"], key="rua_up_shp")
            if up_shp is not None:
                shp_bytes = up_shp.getvalue()
                ok_s, msg_s = Validators.validate_shapefile_upload(shp_bytes, up_shp.name)
                if not ok_s:
                    st.error(msg_s)
                else:
                    shps_internos = ShapefileHandler.list_shapefiles_in_zip(shp_bytes)
                    shp_esc = st.selectbox("Camada .shp dentro do ZIP", shps_internos, key="rua_shp_layer") if shps_internos else None
                    if shp_esc and st.button("Carregar Shapefile na memória", type="primary", icon=":material/memory:", key="btn_rua_load_s", width="stretch"):
                        with st.spinner("Lendo geometrias de logradouros…"):
                            gdf_raw = ShapefileHandler.extract_shapefile_from_zip(shp_bytes, shp_esc)
                            col_sug = ShapefileHandler.guess_street_column(gdf_raw)
                            st.session_state["rua_temp_gdf"] = (gdf_raw, shp_esc, col_sug)

            if "rua_temp_gdf" in st.session_state:
                gdf_raw, shp_esc, col_sug = st.session_state["rua_temp_gdf"]
                cols_texto = list(gdf_raw.columns)
                idx_c = cols_texto.index(col_sug) if col_sug in cols_texto else 0
                col_rua = st.selectbox("Coluna com o nome da rua", cols_texto, index=idx_c, key="rua_col_sel")
                if st.button("Confirmar coluna de logradouros", icon=":material/check:", key="btn_rua_confirm_col"):
                    shp_data = ShapefileHandler.build_shapefile_data(gdf_raw, street_column=col_rua)
                    CacheManager.set(CacheManager.SHAPEFILE_DATA_KEY, shp_data)
                    CacheManager.set(CacheManager.SELECTED_SHAPEFILE_KEY, shp_esc)
                    CacheManager.clear_analysis_results()
                    st.success(f"Shapefile pronto: {len(shp_data.geodataframe):,} trechos ({col_rua}).")

            if CacheManager.has_shapefile_data():
                sd = CacheManager.get(CacheManager.SHAPEFILE_DATA_KEY)
                st.caption(f":green[:material/check_circle: Em memória:] `{CacheManager.get(CacheManager.SELECTED_SHAPEFILE_KEY)}` · {len(sd.geodataframe):,} trechos (coluna `{sd.street_column}`)")

# ==============================================================================
# 3. CRUZAMENTO ESPACIAL E MAPA FOLIUM
# ==============================================================================
else:
    section_header(
        "Cruzamento espacial ordenado (Rua a Rua) e mapa de depuração",
        "Identifica em ordem sequencial (Início → Meio → Fim) todas as ruas percorridas por cada linha/sentido usando índice espacial RTree.",
        badge="rua-a-rua · Análise",
        icon=":material/route:",
    )

    if not CacheManager.has_gtfs_data() or not CacheManager.has_shapefile_data():
        st.warning("Carregue primeiro o GTFS e o Shapefile de logradouros (ou baixe via OSM) nas etapas anteriores.", icon=":material/warning:")
    else:
        gtfs_data = CacheManager.get(CacheManager.GTFS_DATA_KEY)
        shapefile_data = CacheManager.get(CacheManager.SHAPEFILE_DATA_KEY)

        all_routes_df = gtfs_data.routes if gtfs_data.routes is not None else pd.DataFrame()
        trips = gtfs_data.trips

        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                selected_routes = []
                if not all_routes_df.empty:
                    all_routes_df = all_routes_df.copy()
                    all_routes_df["display_label"] = all_routes_df.apply(
                        lambda x: f"{x['route_short_name']} - {x['route_long_name']}" if pd.notna(x.get("route_short_name")) else str(x["route_id"]),
                        axis=1,
                    )
                    rmap = dict(zip(all_routes_df["display_label"], all_routes_df["route_id"]))
                    sel_lbls = st.multiselect("Filtrar linhas (vazio = todas)", sorted(all_routes_df["display_label"].unique()), key="rua_sel_routes")
                    selected_routes = [rmap[l] for l in sel_lbls]
            with c2:
                rel_trips = trips[trips["route_id"].isin(selected_routes)] if selected_routes else trips
                selected_directions = []
                if rel_trips is not None and not rel_trips.empty:
                    dir_opts = rel_trips.drop_duplicates(subset=["trip_headsign", "shape_id"]).copy()
                    dir_opts["label"] = dir_opts.apply(lambda x: f"{x['trip_headsign']} - {x['shape_id']}", axis=1)
                    sel_d_lbls = st.multiselect("Refinar sentidos / shapes (opcional)", sorted(dir_opts["label"].unique()), key="rua_sel_dirs")
                    if sel_d_lbls:
                        selected_directions = dir_opts[dir_opts["label"].isin(sel_d_lbls)][["trip_headsign", "shape_id"]].to_dict("records")

            selected_shape_ids = None
            if selected_routes or selected_directions:
                ft = trips.copy()
                if selected_routes:
                    ft = ft[ft["route_id"].isin(selected_routes)]
                if selected_directions:
                    cond = False
                    for d in selected_directions:
                        cond = cond | ((ft["trip_headsign"] == d["trip_headsign"]) & (ft["shape_id"] == d["shape_id"]))
                    ft = ft[cond]
                selected_shape_ids = list(ft["shape_id"].unique())
                st.caption(f":material/polyline: **{len(selected_shape_ids)}** shape(s) selecionado(s) para análise.")

            with st.expander("Parâmetros geométricos de precisão", expanded=False, icon=":material/tune:"):
                p1, p2, p3 = st.columns(3)
                with p1:
                    search_radius = st.slider("Raio de busca (m)", 1, 100, 50, key="rua_rad")
                with p2:
                    tolerance = st.slider("Tolerância de encosto (m)", 1, 10, 5, key="rua_tol")
                with p3:
                    min_overlap = st.slider("Sobreposição mínima (m)", 1, 30, 15, key="rua_ovl")

            if st.button("Executar cruzamento espacial Rua a Rua", type="primary", icon=":material/play_arrow:", key="btn_rua_run"):
                pbar = st.progress(0.0, text="Iniciando análise espacial…")

                def _cb(val):
                    if isinstance(val, float):
                        pbar.progress(min(val, 1.0), text=f"Processando cruzamento… {int(val * 100)}%")
                    else:
                        pbar.progress(0.5, text=str(val))

                try:
                    res = SpatialOps.perform_full_analysis(
                        gtfs_data,
                        shapefile_data,
                        progress_callback=_cb,
                        selected_shape_ids=selected_shape_ids,
                        min_overlap_meters=min_overlap,
                        tolerance_meters=tolerance,
                        search_radius_meters=search_radius,
                    )
                    CacheManager.set(CacheManager.INTERSECTION_RESULT_KEY, res)
                    pbar.progress(1.0, text="Cruzamento concluído!")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Erro durante análise espacial: {exc}")

        if CacheManager.has_intersection_result():
            result = CacheManager.get(CacheManager.INTERSECTION_RESULT_KEY)
            render_kpi_row([
                ("Ruas identificadas", str(result.total_streets), None),
                ("Rotas / sentidos", str(result.routes_count), None),
                ("Intersecções válidas", str(result.total_intersections), None),
                ("Tempo de processamento", f"{result.processing_time_seconds:.2f}s", None),
            ])

            tab_tab, tab_map = st.tabs(["Tabela sequencial de ruas", "Mapa de depuração (Folium)"])
            all_r = sorted(list(result.streets_by_route.keys()))
            sel_r_disp = st.multiselect(
                "Filtrar rotas exibidas",
                all_r,
                default=all_r if len(all_r) <= 5 else all_r[:5],
                key="rua_res_filter",
            )
            q_rua = st.text_input("Buscar nome de rua", placeholder="Ex: Avenida Brasil", key="rua_res_q")

            filtered = {}
            for r_id, s_str in result.streets_by_route.items():
                if sel_r_disp and r_id not in sel_r_disp:
                    continue
                if s_str:
                    s_list = s_str.split(";")
                    if q_rua.strip():
                        s_list = [s for s in s_list if q_rua.strip().lower() in s.lower()]
                    if s_list:
                        filtered[r_id] = ";".join(s_list)

            with tab_tab:
                if filtered:
                    df_disp = pd.DataFrame([
                        {
                            "Linha | Sentido (Shape)": str(k),
                            "Ruas (Ordem do Trajeto)": v.replace(";", " → "),
                            "Qtd. Ruas": len(v.split(";")),
                        }
                        for k, v in filtered.items()
                    ])
                    st.dataframe(df_disp, width="stretch", hide_index=True)

                    cd1, cd2, cd3 = st.columns(3)
                    with cd1:
                        st.download_button(
                            "Baixar CSV (Ruas por rota)",
                            data=ExportHandler.export_result_csv(result),
                            file_name="ruas_por_rota.csv",
                            mime="text/csv",
                            icon=":material/download:",
                            width="stretch",
                        )
                    with cd2:
                        st.download_button(
                            "Baixar GeoJSON",
                            data=ExportHandler.export_geojson(result.intersection_gdf, include_streets=True, streets_by_route=result.streets_by_route),
                            file_name="intersecoes.geojson",
                            mime="application/json",
                            icon=":material/download:",
                            width="stretch",
                        )
                    with cd3:
                        st.download_button(
                            "Baixar Resumo TXT",
                            data=ExportHandler.export_summary_txt(
                                result,
                                gtfs_filename=CacheManager.get(CacheManager.UPLOAD_GTFS_KEY),
                                shapefile_name=CacheManager.get(CacheManager.SELECTED_SHAPEFILE_KEY),
                            ),
                            file_name="resumo_rua_a_rua.txt",
                            mime="text/plain",
                            icon=":material/download:",
                            width="stretch",
                        )

            with tab_map:
                if filtered:
                    map_gdf = result.intersection_gdf[result.intersection_gdf["label"].isin(filtered.keys())].copy()
                    if not map_gdf.empty:
                        minx, miny, maxx, maxy = map_gdf.total_bounds
                        tiles = "CartoDB dark_matter" if getattr(st.context.theme, "type", "dark") != "light" else "CartoDB positron"
                        m = folium.Map(location=[(miny + maxy) / 2, (minx + maxx) / 2], zoom_start=13, tiles=tiles)

                        shapes_draw = map_gdf[["shape_id", "geometry"]].drop_duplicates(subset=["shape_id"])
                        folium.GeoJson(
                            shapes_draw.__geo_interface__,
                            name="Shapes GTFS",
                            style_function=lambda _: {"color": "#3B82F6", "weight": 4, "opacity": 0.75},
                            tooltip=folium.GeoJsonTooltip(fields=["shape_id"], aliases=["Shape:"]),
                        ).add_to(m)

                        if "shapefile_geometry" in map_gdf.columns:
                            scol = shapefile_data.street_column
                            st_draw = map_gdf[map_gdf["shapefile_geometry"].notna()].copy()
                            if not st_draw.empty:
                                st_draw["street_label"] = st_draw[scol].astype(str) if scol in st_draw.columns else "Logradouro"
                                st_draw["overlap_fmt"] = st_draw.get("overlap_length", 0).round(1)
                                sgdf = st_draw[["street_label", "overlap_fmt", "shapefile_geometry"]].set_geometry("shapefile_geometry")
                                sgdf.crs = map_gdf.crs
                                folium.GeoJson(
                                    sgdf.__geo_interface__,
                                    name="Ruas Detectadas",
                                    style_function=lambda _: {"color": "#EF4444", "weight": 3, "opacity": 0.85},
                                    tooltip=folium.GeoJsonTooltip(fields=["street_label", "overlap_fmt"], aliases=["Rua:", "Sobreposição (m):"]),
                                ).add_to(m)

                        st_folium(m, width=None, height=560)
