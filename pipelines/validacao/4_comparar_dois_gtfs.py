"""Compara dois arquivos GTFS por linha, sentido, tipo de dia e faixa horária.

Extrai as partidas de dois arquivos GTFS (.zip) seguindo a mesma regra do
script 7 (7_lista_partidas.py do processar_gtfs):
  - Tipos de dia: Dia Útil (U), Sábado (S), Domingo (D) e Ponto Facultativo (F)
  - Exclui frescões (route_type == 200), viagens DESAT, EXCEP e trip_ids fantasmas
  - Expande frequencies.txt em [start_time, end_time) com passo headway_secs
  - Inclui viagens regulares (sem frequencies) pelo 1º ponto de stop_times.txt
  - Calcula extensão GIS em metros (EPSG:31983, máximo por itinerário regular,
    excluindo EXCEP e desvios com '[')

Em seguida, monta a grade completa de 14 faixas horárias padrão e faz o
cruzamento A × B no mesmo padrão do script 3 (3_comparar_duas_os.py) por
(Serviço, Sentido, TipoDia, Faixa). Delta = A − B; ausente = 0.

Status por célula:
    IGUAL   — A == B (par presente nos dois GTFS)
    A_MAIOR — A > B
    B_MAIOR — A < B
    SÓ_A    — (Serviço, Sentido) presente apenas no GTFS A
    SÓ_B    — (Serviço, Sentido) presente apenas no GTFS B

Saídas (na pasta configurada, default = raiz do repositório):
    relatorio_<prefixo>_celulas.csv   — grade completa (todas as células)
    relatorio_<prefixo>_servicos.csv  — totais por (Serviço, Sentido, TipoDia)
    resumo_<prefixo>.txt              — totais, serviços exclusivos, top deltas

Uso:
    python 4_comparar_dois_gtfs.py [--config <json|caminho>]
    python 4_comparar_dois_gtfs.py --gtfs-a GTFS_A.zip --gtfs-b GTFS_B.zip [--prefixo meu_prefixo]
"""

import os
import json
import zipfile
import argparse
import warnings
from datetime import datetime
from pathlib import Path

import pandas as pd
import geopandas as gpd
from shapely.geometry import LineString

warnings.filterwarnings("ignore", category=pd.errors.DtypeWarning)

try:
    sys_stdout = __import__("sys").stdout
    sys_stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ==============================================================================
# LEITURA DE CONFIGURAÇÃO (Linha de Comando / JSON)
# ==============================================================================
_parser = argparse.ArgumentParser(
    description="Compara dois GTFS por linha, sentido, tipo de dia e faixa horária."
)
_parser.add_argument(
    "--config",
    type=str,
    default="",
    help="Caminho para arquivo JSON de configuração (ou JSON inline)",
)
_parser.add_argument("--gtfs-a", dest="end_gtfs_a", type=str, default="", help="Caminho do GTFS A (referência)")
_parser.add_argument("--gtfs-b", dest="end_gtfs_b", type=str, default="", help="Caminho do GTFS B (comparação)")
_parser.add_argument("--output-dir", dest="pasta_saida", type=str, default="", help="Pasta de saída dos relatórios")
_parser.add_argument("--prefixo", type=str, default="", help="Prefixo dos arquivos de saída")
_args, _ = _parser.parse_known_args()
_config = {}
if _args.config:
    if os.path.isfile(_args.config):
        with open(_args.config, "r", encoding="utf-8-sig") as _f:
            _config = json.load(_f)
    else:
        try:
            _config = json.loads(_args.config)
        except Exception:
            with open(_args.config, "r", encoding="utf-8-sig") as _f:
                _config = json.load(_f)

for _k in ("end_gtfs_a", "end_gtfs_b", "pasta_saida", "prefixo"):
    _val = getattr(_args, _k, "")
    if _val:
        _config[_k] = _val

_REPO_RAIZ = Path(__file__).resolve().parent
BASE_DADOS = Path(_config.get("BASE_DADOS", "C:/R_SMTR/dados"))

end_gtfs_a = Path(_config.get(
    "end_gtfs_a",
    BASE_DADOS / "gtfs/2026/gtfs_combi_2026-11-02Q_completo.zip",
))
end_gtfs_b = Path(_config.get(
    "end_gtfs_b",
    BASE_DADOS / "gtfs/2026/gtfs_combi_2026-10-02Q_completo.zip",
))

prefixo = str(_config.get("prefixo", "gtfs_a_vs_gtfs_b"))
pasta_saida = Path(_config.get("pasta_saida", _REPO_RAIZ))

# Filtro opcional de tipos de dia (aceita tokens 'du','sab','dom','pf' ou nomes completos)
tipos_dia_cfg = _config.get("tipos_dia", ["du", "sab", "dom", "pf"])
if isinstance(tipos_dia_cfg, str):
    tipos_dia_cfg = [x.strip() for x in tipos_dia_cfg.split(",") if x.strip()]
if not tipos_dia_cfg:
    tipos_dia_cfg = ["du", "sab", "dom", "pf"]

# Filtro opcional de linhas a excluir
linhas_excluir = _config.get("linhas_excluir", [])
if isinstance(linhas_excluir, str):
    linhas_excluir = [x.strip() for x in linhas_excluir.split(",") if x.strip()]

# ==============================================================================
# CONSTANTES E FUNÇÕES UTILITÁRIAS
# ==============================================================================
FAIXAS_ORDEM = [
    "00:00-01:00", "01:00-02:00", "02:00-03:00", "03:00-04:00",
    "04:00-05:00", "05:00-06:00", "06:00-09:00", "09:00-12:00",
    "12:00-15:00", "15:00-18:00", "18:00-21:00", "21:00-22:00",
    "22:00-23:00", "23:00-24:00",
]

MAPA_TIPO_TOKEN = {
    "du": "du",
    "dia util": "du",
    "dia útil": "du",
    "u": "du",
    "u_reg": "du",
    "sab": "sab",
    "sabado": "sab",
    "sábado": "sab",
    "s": "sab",
    "s_reg": "sab",
    "dom": "dom",
    "domingo": "dom",
    "d": "dom",
    "d_reg": "dom",
    "pf": "pf",
    "ponto facultativo": "pf",
    "f": "pf",
    "f_reg": "pf",
}

NOME_TIPO_DIA = {
    "du": "Dia Útil",
    "sab": "Sábado",
    "dom": "Domingo",
    "pf": "Ponto Facultativo",
}

PADRAO_SERVICE = {
    "du": "U",
    "sab": "S",
    "dom": "D",
    "pf": "F",
}

ORDEM_SENTIDO = {"Ida": 0, "Volta": 1, "Circular": 2}
ORDEM_TIPO = {"Dia Útil": 0, "Sábado": 1, "Domingo": 2, "Ponto Facultativo": 3}


def log_msg(msg):
    t = datetime.now().strftime("%H:%M:%S")
    print(f"[{t}] {msg}")


def normalizar_tipos_dia(lista_tipos):
    tokens = []
    for item in lista_tipos:
        chave = str(item).strip().lower()
        if chave not in MAPA_TIPO_TOKEN:
            raise SystemExit(
                f"Tipo de dia desconhecido: {item!r}. "
                f"Valores aceitos: du, sab, dom, pf (ou Dia Útil, Sábado, Domingo, Ponto Facultativo)."
            )
        tok = MAPA_TIPO_TOKEN[chave]
        if tok not in tokens:
            tokens.append(tok)
    return tokens


def horario_to_timedelta(hk_str):
    if pd.isna(hk_str) or hk_str == "":
        return pd.NaT
    parts = str(hk_str).strip().split(":")
    if len(parts) != 3:
        return pd.NaT
    try:
        return pd.Timedelta(hours=int(parts[0]), minutes=int(parts[1]), seconds=int(parts[2]))
    except (ValueError, TypeError):
        return pd.NaT


def get_faixa(td):
    if pd.isna(td):
        return ""
    total_horas = int(td.total_seconds()) // 3600
    horas = total_horas % 24
    if horas < 1:
        return "00:00-01:00"
    if horas < 2:
        return "01:00-02:00"
    if horas < 3:
        return "02:00-03:00"
    if horas < 4:
        return "03:00-04:00"
    if horas < 5:
        return "04:00-05:00"
    if horas < 6:
        return "05:00-06:00"
    if horas < 9:
        return "06:00-09:00"
    if horas < 12:
        return "09:00-12:00"
    if horas < 15:
        return "12:00-15:00"
    if horas < 18:
        return "15:00-18:00"
    if horas < 21:
        return "18:00-21:00"
    if horas < 22:
        return "21:00-22:00"
    if horas < 23:
        return "22:00-23:00"
    return "23:00-24:00"


def map_sentido(direction_id):
    d = str(direction_id).strip().lower()
    if d == "0":
        return "Ida"
    if d == "1":
        return "Volta"
    return "Circular"


def carregar_gtfs(caminho: Path, rotulo: str) -> dict:
    if not caminho.exists():
        raise SystemExit(f"[{rotulo}] Arquivo GTFS não encontrado: {caminho}")
    gtfs = {}
    arquivos = ["routes.txt", "trips.txt", "stop_times.txt", "frequencies.txt", "agency.txt", "shapes.txt"]
    with zipfile.ZipFile(caminho, "r") as z:
        nomes_zip = set(z.namelist())
        for fname in arquivos:
            if fname in nomes_zip:
                with z.open(fname) as f:
                    gtfs[fname.split(".")[0]] = pd.read_csv(f, dtype=str)
            else:
                gtfs[fname.split(".")[0]] = pd.DataFrame()
    if gtfs["routes"].empty or gtfs["trips"].empty:
        raise SystemExit(f"[{rotulo}] GTFS inválido: routes.txt ou trips.txt ausente/vazio em {caminho}")
    return gtfs


def extrair_grade_gtfs(
    caminho: Path,
    rotulo: str,
    tokens_dia: list,
    trips_fantasma: list,
    excluir_linhas: list,
) -> tuple[pd.DataFrame, int]:
    """Extrai partidas e metadados de um GTFS e devolve a grade completa no formato longo."""
    gtfs = carregar_gtfs(caminho, rotulo)
    df_routes = gtfs["routes"].copy()
    df_trips = gtfs["trips"].copy()
    df_st = gtfs["stop_times"]
    df_freq = gtfs["frequencies"]
    df_agency = gtfs["agency"]
    df_shapes = gtfs["shapes"]

    for col in ("route_id", "route_long_name", "route_type", "agency_id"):
        if col in df_routes.columns:
            df_routes[col] = df_routes[col].fillna("").astype(str).str.strip()
    for col in ("trip_id", "route_id", "service_id", "trip_short_name", "trip_headsign", "direction_id", "shape_id"):
        if col in df_trips.columns:
            df_trips[col] = df_trips[col].fillna("").astype(str).str.strip()

    # Filtrar frescões (route_type == 200), alinhado ao script 7
    frescoes = df_routes[df_routes["route_type"] == "200"]["route_id"].tolist()
    df_trips = df_trips[~df_trips["route_id"].isin(frescoes)].copy()
    if excluir_linhas:
        df_trips = df_trips[~df_trips["trip_short_name"].isin(excluir_linhas)].copy()

    # Identificar linhas circulares (todas as trips regulares têm trip_headsign == 'Circular')
    mask_reg_base = (
        (df_trips["service_id"] != "EXCEP")
        & ~df_trips["service_id"].str.contains("DESAT", na=False)
        & ~df_trips["trip_headsign"].str.contains(r"\[", na=False)
        & ~df_trips["trip_id"].isin(trips_fantasma)
    )
    df_trips_reg_base = df_trips[mask_reg_base].copy()

    if not df_trips_reg_base.empty:
        circ_por_servico = df_trips_reg_base.groupby("trip_short_name")["trip_headsign"].apply(
            lambda s: (s.str.lower() == "circular").all()
        )
        servicos_circulares = set(circ_por_servico[circ_por_servico].index)
    else:
        servicos_circulares = set()

    def resolver_sentido(df_in: pd.DataFrame) -> pd.Series:
        sent_base = df_in["direction_id"].apply(map_sentido)
        eh_circ = (
            df_in["trip_short_name"].isin(servicos_circulares)
            | (df_in["trip_headsign"].str.lower() == "circular")
        )
        return sent_base.where(~eh_circ, "Circular")

    df_trips["sentido"] = resolver_sentido(df_trips)
    df_trips_reg_base["sentido"] = resolver_sentido(df_trips_reg_base)

    # Cálculo de extensões via GIS (EPSG:31983), sem EXCEP/desvio (regra dos scripts 7 e 8)
    if not df_shapes.empty and not df_trips_reg_base.empty:
        sh = df_shapes.copy()
        sh["shape_pt_lon"] = pd.to_numeric(sh["shape_pt_lon"], errors="coerce")
        sh["shape_pt_lat"] = pd.to_numeric(sh["shape_pt_lat"], errors="coerce")
        sh["shape_pt_sequence"] = pd.to_numeric(sh["shape_pt_sequence"], errors="coerce")
        sh = sh.dropna(subset=["shape_pt_lon", "shape_pt_lat", "shape_pt_sequence"])
        sh.sort_values(by=["shape_id", "shape_pt_sequence"], inplace=True)

        contagem_pts = sh.groupby("shape_id").size()
        shapes_validos = set(contagem_pts[contagem_pts >= 2].index)
        sh = sh[sh["shape_id"].isin(shapes_validos)]

        if not sh.empty:
            line_geometries = (
                sh.groupby("shape_id")
                .apply(lambda g: LineString(list(zip(g["shape_pt_lon"], g["shape_pt_lat"]))))
                .reset_index(name="geometry")
            )
            gdf_shapes = gpd.GeoDataFrame(line_geometries, geometry="geometry", crs="EPSG:4326")
            gdf_shapes_proj = gdf_shapes.to_crs(epsg=31983)
            gdf_shapes_proj["extensao"] = gdf_shapes_proj.geometry.length.astype(int)

            df_trips_ext = df_trips_reg_base.merge(
                gdf_shapes_proj[["shape_id", "extensao"]], on="shape_id", how="left"
            )
            extensoes_df = (
                df_trips_ext.groupby(["trip_short_name", "sentido"], as_index=False)["extensao"]
                .max()
            )
            extensoes_df["extensao"] = extensoes_df["extensao"].fillna(0).astype(int)
        else:
            extensoes_df = pd.DataFrame(columns=["trip_short_name", "sentido", "extensao"])
    else:
        extensoes_df = pd.DataFrame(columns=["trip_short_name", "sentido", "extensao"])

    # Primeiro ponto de stop_times pré-filtrado para viagens regulares (sem frequencies)
    if not df_st.empty:
        df_st_first = df_st[df_st["stop_sequence"].astype(str).str.strip() == "0"][
            ["trip_id", "departure_time"]
        ].copy()
        df_st_first["trip_id"] = df_st_first["trip_id"].fillna("").astype(str).str.strip()
    else:
        df_st_first = pd.DataFrame(columns=["trip_id", "departure_time"])

    partidas_por_dia = []
    for tok in tokens_dia:
        pattern = PADRAO_SERVICE[tok]
        nome_tipo = NOME_TIPO_DIA[tok]

        mask_day = df_trips["service_id"].str.contains(pattern, na=False)
        mask_desat = df_trips["service_id"].str.contains("DESAT", na=False)
        mask_excep = df_trips["service_id"] == "EXCEP"
        mask_fant = df_trips["trip_id"].isin(trips_fantasma)

        trips_dia = df_trips[mask_day & ~mask_desat & ~mask_excep & ~mask_fant].copy()
        if trips_dia.empty:
            continue

        # 1) Viagens por frequência
        viagens_freq_exp = pd.DataFrame()
        if not df_freq.empty:
            df_freq_dia = df_freq[df_freq["trip_id"].astype(str).str.strip().isin(trips_dia["trip_id"])].copy()
            if not df_freq_dia.empty:
                df_freq_dia["trip_id"] = df_freq_dia["trip_id"].astype(str).str.strip()
                df_freq_dia = df_freq_dia.merge(
                    trips_dia[["trip_id", "trip_short_name", "trip_headsign", "sentido", "route_id"]],
                    on="trip_id",
                )
                df_freq_dia["start_td"] = df_freq_dia["start_time"].apply(horario_to_timedelta)
                df_freq_dia["end_td"] = df_freq_dia["end_time"].apply(horario_to_timedelta)
                df_freq_dia["headway_secs"] = (
                    pd.to_numeric(df_freq_dia["headway_secs"], errors="coerce").fillna(0).astype(int)
                )

                exploded_rows = []
                for _, row in df_freq_dia.iterrows():
                    st_td = row["start_td"]
                    ed_td = row["end_td"]
                    hw = pd.Timedelta(seconds=int(row["headway_secs"]))
                    if pd.isna(st_td) or pd.isna(ed_td) or hw.total_seconds() <= 0:
                        continue
                    current_time = st_td
                    while current_time < ed_td:
                        exploded_rows.append({
                            "trip_short_name": row["trip_short_name"],
                            "trip_headsign": row["trip_headsign"],
                            "sentido": row["sentido"],
                            "start_time": current_time,
                            "route_id": row["route_id"],
                        })
                        current_time += hw
                viagens_freq_exp = pd.DataFrame(exploded_rows)

        # 2) Viagens regulares (sem frequencies)
        linhas_freq = viagens_freq_exp["trip_short_name"].unique() if not viagens_freq_exp.empty else []
        df_trips_reg = trips_dia[~trips_dia["trip_short_name"].isin(linhas_freq)]
        if not df_st_first.empty and not df_trips_reg.empty:
            viagens_qh_regular = df_st_first.merge(df_trips_reg, on="trip_id", how="inner")
            viagens_qh_regular["start_time"] = viagens_qh_regular["departure_time"].apply(horario_to_timedelta)
            viagens_qh_regular = viagens_qh_regular[
                ["trip_short_name", "trip_headsign", "sentido", "start_time", "route_id"]
            ]
        else:
            viagens_qh_regular = pd.DataFrame(
                columns=["trip_short_name", "trip_headsign", "sentido", "start_time", "route_id"]
            )

        viagens_completo = pd.concat([viagens_freq_exp, viagens_qh_regular], ignore_index=True)
        if viagens_completo.empty:
            continue

        viagens_completo["faixa"] = viagens_completo["start_time"].apply(get_faixa)
        viagens_completo["tipo_dia"] = nome_tipo
        partidas_por_dia.append(viagens_completo)

    if partidas_por_dia:
        df_partidas = pd.concat(partidas_por_dia, ignore_index=True)
    else:
        df_partidas = pd.DataFrame(
            columns=["trip_short_name", "trip_headsign", "sentido", "start_time", "route_id", "faixa", "tipo_dia"]
        )

    total_partidas = len(df_partidas)

    # Metadados por (servico, sentido): Vista (route_long_name), Consórcio (agency_name), Extensão GIS
    base_meta_trips = df_trips_reg_base if not df_trips_reg_base.empty else df_trips
    base_meta = base_meta_trips[["trip_short_name", "sentido", "route_id", "trip_headsign"]].drop_duplicates(
        subset=["trip_short_name", "sentido"]
    ).copy()
    base_meta = base_meta.merge(
        df_routes[["route_id", "route_long_name", "agency_id"]].drop_duplicates(subset=["route_id"]),
        on="route_id",
        how="left",
    )
    if not df_agency.empty and "agency_id" in df_agency.columns and "agency_name" in df_agency.columns:
        ag = df_agency[["agency_id", "agency_name"]].copy()
        ag["agency_id"] = ag["agency_id"].fillna("").astype(str).str.strip()
        ag["agency_name"] = ag["agency_name"].fillna("").astype(str).str.strip()
        base_meta = base_meta.merge(ag.drop_duplicates(subset=["agency_id"]), on="agency_id", how="left")
    else:
        base_meta["agency_name"] = ""

    base_meta = base_meta.merge(extensoes_df, on=["trip_short_name", "sentido"], how="left")
    base_meta["vista"] = base_meta["route_long_name"].fillna("").astype(str).str.strip()
    mask_sem_vista = base_meta["vista"] == ""
    base_meta.loc[mask_sem_vista, "vista"] = (
        base_meta.loc[mask_sem_vista, "trip_headsign"].fillna("").astype(str).str.strip()
    )
    base_meta["consorcio"] = base_meta["agency_name"].fillna("").astype(str).str.strip()
    base_meta["extensao"] = pd.to_numeric(base_meta["extensao"], errors="coerce").fillna(0).astype(int)
    base_meta = base_meta.rename(columns={"trip_short_name": "servico"})[
        ["servico", "sentido", "vista", "consorcio", "extensao"]
    ]

    # Pares (servico, sentido) ativos nas partidas extraídas
    if not df_partidas.empty:
        pares_ativos = (
            df_partidas[["trip_short_name", "sentido"]]
            .drop_duplicates()
            .rename(columns={"trip_short_name": "servico"})
        )
    else:
        pares_ativos = pd.DataFrame(columns=["servico", "sentido"])

    meta_pares = pares_ativos.merge(base_meta, on=["servico", "sentido"], how="left")
    meta_pares["vista"] = meta_pares["vista"].fillna("")
    meta_pares["consorcio"] = meta_pares["consorcio"].fillna("")
    meta_pares["extensao"] = meta_pares["extensao"].fillna(0).astype(int)

    # Monta a grade completa: pares_ativos × tipos_dia × 14 faixas
    nomes_tipos = [NOME_TIPO_DIA[t] for t in tokens_dia]
    grade_idx = pd.MultiIndex.from_product(
        [
            list(zip(meta_pares["servico"], meta_pares["sentido"])),
            nomes_tipos,
            FAIXAS_ORDEM,
        ],
        names=["_par", "tipo_dia", "faixa"],
    ).to_frame().reset_index(drop=True)

    if not grade_idx.empty:
        grade_idx["servico"] = [p[0] for p in grade_idx["_par"]]
        grade_idx["sentido"] = [p[1] for p in grade_idx["_par"]]
        grade_idx.drop(columns=["_par"], inplace=True)
    else:
        grade_idx = pd.DataFrame(columns=["servico", "sentido", "tipo_dia", "faixa"])

    if not df_partidas.empty:
        contagens = (
            df_partidas.groupby(["trip_short_name", "sentido", "tipo_dia", "faixa"])
            .size()
            .reset_index(name="partidas")
            .rename(columns={"trip_short_name": "servico"})
        )
    else:
        contagens = pd.DataFrame(columns=["servico", "sentido", "tipo_dia", "faixa", "partidas"])

    longo = grade_idx.merge(contagens, on=["servico", "sentido", "tipo_dia", "faixa"], how="left")
    longo["partidas"] = longo["partidas"].fillna(0).astype(int)
    longo = longo.merge(meta_pares, on=["servico", "sentido"], how="left")

    cols_finais = ["servico", "vista", "consorcio", "sentido", "extensao", "tipo_dia", "faixa", "partidas"]
    longo = longo[cols_finais]

    log_msg(
        f"[{rotulo}] {len(meta_pares)} pares (Serviço, Sentido) | "
        f"{total_partidas:,} partidas expandidas | "
        f"{len(nomes_tipos)} tipos de dia × {len(FAIXAS_ORDEM)} faixas"
    )
    return longo, total_partidas


# ==============================================================================
# EXECUÇÃO PRINCIPAL
# ==============================================================================
if __name__ == "__main__":
    log_msg("Comparação de dois GTFS — partidas por linha, sentido, tipo de dia e faixa")
    log_msg(f"A: {end_gtfs_a}")
    log_msg(f"B: {end_gtfs_b}")

    tokens_usar = normalizar_tipos_dia(tipos_dia_cfg)
    tipos_usar = [NOME_TIPO_DIA[t] for t in tokens_usar]

    path_fantasmas = BASE_DADOS / "insumos/trip_id_fantasma.txt"
    if path_fantasmas.exists():
        trips_fantasma = pd.read_csv(path_fantasmas, header=None, dtype=str).iloc[:, 0].str.strip().tolist()
    else:
        trips_fantasma = []

    long_a, total_a_entrada = extrair_grade_gtfs(end_gtfs_a, "A", tokens_usar, trips_fantasma, linhas_excluir)
    long_b, total_b_entrada = extrair_grade_gtfs(end_gtfs_b, "B", tokens_usar, trips_fantasma, linhas_excluir)

    if int(long_a["partidas"].sum()) != total_a_entrada or int(long_b["partidas"].sum()) != total_b_entrada:
        raise SystemExit(
            f"Soma da grade diverge das partidas expandidas: "
            f"A {int(long_a['partidas'].sum()):,} vs {total_a_entrada:,} | "
            f"B {int(long_b['partidas'].sum()):,} vs {total_b_entrada:,}"
        )
    log_msg(
        f"1. Integridade da expansão: soma A = {total_a_entrada:,} | "
        f"soma B = {total_b_entrada:,} (batem com as viagens expandidas)"
    )
    log_msg(f"2. Tipos de dia comparados: {tipos_usar}")

    # Pares (Serviço, Sentido) e preenchimento da grade completa para pares exclusivos
    pares_a = set(zip(long_a["servico"], long_a["sentido"]))
    pares_b = set(zip(long_b["servico"], long_b["sentido"]))
    todos_pares = sorted(pares_a | pares_b)
    so_a = sorted(pares_a - pares_b)
    so_b = sorted(pares_b - pares_a)
    log_msg(
        f"3. Pares (Serviço, Sentido): A={len(pares_a)} | B={len(pares_b)} | "
        f"só A={len(so_a)} | só B={len(so_b)}"
    )

    a_meta = long_a.groupby(["servico", "sentido"], as_index=False).agg(
        vista_a=("vista", "first"),
        consorcio_a=("consorcio", "first"),
        extensao_a=("extensao", "first"),
    )
    b_meta = long_b.groupby(["servico", "sentido"], as_index=False).agg(
        vista_b=("vista", "first"),
        consorcio_b=("consorcio", "first"),
        extensao_b=("extensao", "first"),
    )

    # Grade completa da união dos pares × tipos_usar × FAIXAS_ORDEM
    chave = ["servico", "sentido", "tipo_dia", "faixa"]
    grade_uniao = pd.MultiIndex.from_product(
        [todos_pares, tipos_usar, FAIXAS_ORDEM],
        names=["_par", "tipo_dia", "faixa"],
    ).to_frame().reset_index(drop=True)
    grade_uniao["servico"] = [p[0] for p in grade_uniao["_par"]]
    grade_uniao["sentido"] = [p[1] for p in grade_uniao["_par"]]
    grade_uniao.drop(columns=["_par"], inplace=True)

    junto = grade_uniao.merge(
        long_a[chave + ["partidas"]].rename(columns={"partidas": "partidas_a"}),
        on=chave,
        how="left",
    ).merge(
        long_b[chave + ["partidas"]].rename(columns={"partidas": "partidas_b"}),
        on=chave,
        how="left",
    ).merge(
        a_meta, on=["servico", "sentido"], how="left"
    ).merge(
        b_meta, on=["servico", "sentido"], how="left"
    )

    junto["partidas_a"] = junto["partidas_a"].fillna(0).astype(int)
    junto["partidas_b"] = junto["partidas_b"].fillna(0).astype(int)
    junto["delta"] = junto["partidas_a"] - junto["partidas_b"]

    junto["_par"] = list(zip(junto["servico"], junto["sentido"]))
    junto["status"] = "IGUAL"
    junto.loc[junto["delta"] > 0, "status"] = "A_MAIOR"
    junto.loc[junto["delta"] < 0, "status"] = "B_MAIOR"
    junto.loc[junto["_par"].isin(pares_a - pares_b), "status"] = "SÓ_A"
    junto.loc[junto["_par"].isin(pares_b - pares_a), "status"] = "SÓ_B"

    ordem_faixa = {f: i for i, f in enumerate(FAIXAS_ORDEM)}
    junto["_ord_svc"] = junto["servico"]
    junto["_ord_sent"] = junto["sentido"].map(ORDEM_SENTIDO).fillna(9)
    junto["_ord_tipo"] = junto["tipo_dia"].map(ORDEM_TIPO).fillna(9)
    junto["_ord_faixa"] = junto["faixa"].map(ordem_faixa).fillna(99)
    junto = junto.sort_values(["_ord_svc", "_ord_sent", "_ord_tipo", "_ord_faixa"])

    celulas = pd.DataFrame({
        "Serviço": junto["servico"],
        "Vista_A": junto["vista_a"].fillna(""),
        "Vista_B": junto["vista_b"].fillna(""),
        "Consórcio_A": junto["consorcio_a"].fillna(""),
        "Consórcio_B": junto["consorcio_b"].fillna(""),
        "Sentido": junto["sentido"],
        "TipoDia": junto["tipo_dia"],
        "Faixa": junto["faixa"],
        "Partidas_A": junto["partidas_a"],
        "Partidas_B": junto["partidas_b"],
        "Delta": junto["delta"],
        "Status": junto["status"],
    })

    # Relatório por serviço/sentido/tipo de dia
    div_por_par = (
        celulas[celulas["Status"] != "IGUAL"]
        .groupby(["Serviço", "Sentido", "TipoDia"])
        .size()
        .rename("Celulas_Divergentes")
        .reset_index()
    )
    servicos = (
        celulas.groupby(["Serviço", "Sentido", "TipoDia"], as_index=False)
        .agg(Total_A=("Partidas_A", "sum"), Total_B=("Partidas_B", "sum"), Delta=("Delta", "sum"))
    )
    servicos = servicos.merge(
        a_meta.rename(columns={
            "servico": "Serviço",
            "sentido": "Sentido",
            "vista_a": "Vista_A",
            "consorcio_a": "Consórcio_A",
            "extensao_a": "Extensão_A",
        }),
        on=["Serviço", "Sentido"],
        how="left",
    )
    servicos = servicos.merge(
        b_meta.rename(columns={
            "servico": "Serviço",
            "sentido": "Sentido",
            "vista_b": "Vista_B",
            "consorcio_b": "Consórcio_B",
            "extensao_b": "Extensão_B",
        }),
        on=["Serviço", "Sentido"],
        how="left",
    )
    servicos = servicos.merge(div_por_par, on=["Serviço", "Sentido", "TipoDia"], how="left")
    servicos["Vista_A"] = servicos["Vista_A"].fillna("")
    servicos["Vista_B"] = servicos["Vista_B"].fillna("")
    servicos["Consórcio_A"] = servicos["Consórcio_A"].fillna("")
    servicos["Consórcio_B"] = servicos["Consórcio_B"].fillna("")
    servicos["Celulas_Divergentes"] = servicos["Celulas_Divergentes"].fillna(0).astype(int)
    servicos["Delta_Extensão"] = servicos["Extensão_A"].fillna(0) - servicos["Extensão_B"].fillna(0)
    servicos["Vista_Divergente"] = (servicos["Vista_A"] != servicos["Vista_B"]).map({True: "SIM", False: "NAO"})
    servicos["_ord_sent"] = servicos["Sentido"].map(ORDEM_SENTIDO).fillna(9)
    servicos["_ord_tipo"] = servicos["TipoDia"].map(ORDEM_TIPO).fillna(9)
    servicos = servicos.sort_values(["Serviço", "_ord_sent", "_ord_tipo"])
    servicos = servicos[[
        "Serviço", "Sentido", "TipoDia", "Vista_A", "Vista_B", "Consórcio_A", "Consórcio_B",
        "Extensão_A", "Extensão_B", "Delta_Extensão", "Total_A", "Total_B", "Delta",
        "Celulas_Divergentes", "Vista_Divergente",
    ]]

    # Gravação
    pasta_saida.mkdir(parents=True, exist_ok=True)
    arq_celulas = pasta_saida / f"relatorio_{prefixo}_celulas.csv"
    arq_servicos = pasta_saida / f"relatorio_{prefixo}_servicos.csv"
    arq_resumo = pasta_saida / f"resumo_{prefixo}.txt"

    celulas.to_csv(arq_celulas, index=False, encoding="utf-8-sig")
    servicos.to_csv(arq_servicos, index=False, encoding="utf-8-sig")
    log_msg(
        f"4. Relatórios gravados: {arq_celulas.name} ({len(celulas):,} células) | "
        f"{arq_servicos.name} ({len(servicos):,} linhas)"
    )

    # Resumo TXT
    linhas_resumo = []
    linhas_resumo.append("RESUMO — Comparação de dois GTFS (partidas por linha, sentido, tipo de dia e faixa)")
    linhas_resumo.append(f"Gerado em      : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    linhas_resumo.append(f"A (referência) : {end_gtfs_a.name}")
    linhas_resumo.append(f"B (comparação) : {end_gtfs_b.name}")
    linhas_resumo.append("Delta          : A − B (positivo = mais partidas em A)")
    linhas_resumo.append("")
    linhas_resumo.append("Totais gerais:")
    linhas_resumo.append(
        f"  A: {total_a_entrada:,} partidas | B: {total_b_entrada:,} partidas | "
        f"delta {total_a_entrada - total_b_entrada:+,}"
    )
    linhas_resumo.append(
        f"  Pares (Serviço, Sentido): A={len(pares_a)} | B={len(pares_b)} | "
        f"só A={len(so_a)} | só B={len(so_b)}"
    )
    linhas_resumo.append(
        f"  Células comparadas: {len(celulas):,} | exatas: {int((celulas['Status'] == 'IGUAL').sum()):,} | "
        f"divergentes: {int((celulas['Status'] != 'IGUAL').sum()):,}"
    )
    linhas_resumo.append("")
    linhas_resumo.append("Por tipo de dia:")
    linhas_resumo.append(
        f"  {'TipoDia':<20} {'células':>9} {'exatas':>9} {'A_MAIOR':>9} {'B_MAIOR':>9} "
        f"{'SÓ_A':>7} {'SÓ_B':>7} {'part_A':>9} {'part_B':>9} {'delta':>9}"
    )
    for tipo in tipos_usar:
        sub = celulas[celulas["TipoDia"] == tipo]
        linhas_resumo.append(
            f"  {tipo:<20} {len(sub):>9,} {int((sub['Status'] == 'IGUAL').sum()):>9,} "
            f"{int((sub['Status'] == 'A_MAIOR').sum()):>9,} {int((sub['Status'] == 'B_MAIOR').sum()):>9,} "
            f"{int((sub['Status'] == 'SÓ_A').sum()):>7,} {int((sub['Status'] == 'SÓ_B').sum()):>7,} "
            f"{int(sub['Partidas_A'].sum()):>9,} {int(sub['Partidas_B'].sum()):>9,} {int(sub['Delta'].sum()):>+9,}"
        )
    linhas_resumo.append("")
    linhas_resumo.append(f"Serviços só em A ({len(so_a)} pares):")
    meta_a_idx = a_meta.set_index(["servico", "sentido"]) if not a_meta.empty else pd.DataFrame()
    for svc, sent in so_a:
        vista = meta_a_idx.loc[(svc, sent), "vista_a"] if not meta_a_idx.empty else ""
        linhas_resumo.append(f"  {svc} {sent} — {vista}")
    linhas_resumo.append(f"Serviços só em B ({len(so_b)} pares):")
    meta_b_idx = b_meta.set_index(["servico", "sentido"]) if not b_meta.empty else pd.DataFrame()
    for svc, sent in so_b:
        vista = meta_b_idx.loc[(svc, sent), "vista_b"] if not meta_b_idx.empty else ""
        linhas_resumo.append(f"  {svc} {sent} — {vista}")
    linhas_resumo.append("")
    linhas_resumo.append("Top 15 células por |delta|:")
    top = celulas.assign(_abs=celulas["Delta"].abs()).sort_values("_abs", ascending=False).head(15)
    for _, r in top.iterrows():
        linhas_resumo.append(
            f"  {r['Serviço']} {r['Sentido']} {r['TipoDia']} {r['Faixa']}: "
            f"A={r['Partidas_A']} B={r['Partidas_B']} delta={r['Delta']:+d} ({r['Status']})"
        )
    linhas_resumo.append("")
    linhas_resumo.append("Integridade:")
    linhas_resumo.append(f"  soma da grade A == partidas expandidas do GTFS A: OK ({total_a_entrada:,})")
    linhas_resumo.append(f"  soma da grade B == partidas expandidas do GTFS B: OK ({total_b_entrada:,})")
    n_celulas_esperado = len(todos_pares) * len(FAIXAS_ORDEM) * len(tipos_usar)
    linhas_resumo.append(
        f"  células == pares unidos × faixas × tipos: OK ({len(celulas):,} == {n_celulas_esperado:,})"
    )

    arq_resumo.write_text("\n".join(linhas_resumo) + "\n", encoding="utf-8-sig")
    log_msg(f"5. Resumo: {arq_resumo.name}")

    print("\n" + "=" * 60)
    print("COMPARAÇÃO CONCLUÍDA")
    print(f"  Células : {len(celulas):,} ({int((celulas['Status'] != 'IGUAL').sum()):,} divergentes)")
    print(f"  Delta   : {total_a_entrada - total_b_entrada:+,} partidas (A − B)")
    print(f"  Saídas  : {arq_celulas.name}, {arq_servicos.name}, {arq_resumo.name}")
    print("=" * 60)

