"""1_extract_gtfs.py (separar_GTFS) — Filtragem cascata por inclusão em memória com suporte a --config."""

import argparse
import io
import json
import os
import sys
import zipfile
from pathlib import Path

import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PRESETS_ROTAS = {
    "GTU": [
        "804", "807", "809", "825", "840", "842", "849", "868", "870", "892", "898",
        "SN825", "SN840", "SN898",
    ],
    "TUSE": [
        "808", "821", "822", "833", "841", "869", "893", "SN821", "SN893",
    ],
    "Etapa 01": [
        "808", "821", "822", "833", "841", "869", "893", "SN821", "SN893",
        "804", "807", "809", "825", "840", "SN840", "842", "849", "868", "870", "892", "898", "SN825", "SN898",
    ],
    "Etapa 01 Rede Plena": [
        "808", "821", "822", "833", "841", "869", "893", "SN821", "SN893",
        "804", "807", "809", "825", "840", "SN840", "842", "849", "868", "870", "892", "898", "SN825", "SN898",
        "811", "813", "SN813", "814", "824", "828", "SN828", "858", "860", "873", "874", "882", "891", "SN892",
    ],
    "Etapa 02": [
        "719", "750", "753", "754", "756", "758", "759", "SN759", "731", "765", "770", "771", "790", "796", "798",
        "SN731", "SN790", "SV790", "815", "838", "839", "866", "871", "876", "877", "884", "897", "SN884", "SN897",
        "820", "827", "852", "854", "856", "857", "867", "872", "885", "SN857", "SN867", "SN885", "SV820", "369",
        "393", "718", "737", "745", "746", "764", "768", "800", "803", "918", "926", "SN393", "SN746", "SN768",
        "SN803", "SN918", "741", "743", "791", "802", "812", "819", "864", "SD812", "SD864", "SN812", "SN819",
        "SV819", "322", "323", "328", "485", "634", "635", "930", "SN328", "SN634", "SV634", "616", "696", "901",
        "902", "910", "915", "916", "922", "924", "925", "929", "934", "935", "938", "979", "SN696", "SV922",
        "217", "222", "422", "432", "433", "435", "439", "SN422", "SN433",
    ],
}


def _load_cli_config() -> dict:
    parser = argparse.ArgumentParser(description="Extrai rotas específicas de um GTFS mantendo integridade referencial.")
    parser.add_argument("--config", type=str, default="", help="Caminho ou JSON inline de configuração")
    args, _ = parser.parse_known_args()
    if not args.config:
        return globals().get("_config", {})
    if os.path.isfile(args.config):
        with open(args.config, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    return json.loads(args.config)


def filter_gtfs(_config=None):
    if _config is None:
        _config = _load_cli_config()

    target_routes = _config.get("TARGET_ROUTES", PRESETS_ROTAS["Etapa 01 Rede Plena"])
    if isinstance(target_routes, str):
        target_routes = [r.strip() for r in target_routes.replace("\n", ",").split(",") if r.strip()]

    CALENDARIOS_ALVO = _config.get("CALENDARIOS_ALVO", [])
    if isinstance(CALENDARIOS_ALVO, str):
        CALENDARIOS_ALVO = [c.strip() for c in CALENDARIOS_ALVO.split(",") if c.strip()]

    remover_garagem = bool(_config.get("REMOVER_GARAGEM", True))
    input_zip = _config.get("INPUT_ZIP", "GTFS.zip")
    output_zip = _config.get("OUTPUT_ZIP", "GTFS_Filtrado.zip")

    if not os.path.isfile(input_zip):
        print(f"[ERRO] Arquivo de entrada não encontrado: {input_zip}")
        sys.exit(1)

    Path(output_zip).parent.mkdir(parents=True, exist_ok=True)
    print(f"Iniciando leitura de {input_zip} ({len(target_routes)} linhas alvo)...")

    valid_route_ids = set()
    valid_agency_ids = set()
    valid_trip_ids = set()
    valid_service_ids = set()
    valid_shape_ids = set()
    valid_stop_ids = set()
    valid_fare_ids = set()

    with zipfile.ZipFile(input_zip, "r") as zin:
        df_routes = pd.DataFrame()
        if "routes.txt" in zin.namelist():
            with zin.open("routes.txt") as f:
                df_routes = pd.read_csv(f, dtype=str)
            if "route_short_name" in df_routes.columns:
                filtered_routes = df_routes[df_routes["route_short_name"].isin(target_routes)]
            else:
                filtered_routes = df_routes[df_routes["route_id"].isin(target_routes)]
            valid_route_ids = set(filtered_routes["route_id"].dropna())
            print(f"[OK] Routes identificadas: {len(valid_route_ids)}")

        if "trips.txt" in zin.namelist() and valid_route_ids:
            with zin.open("trips.txt") as f:
                df_trips = pd.read_csv(f, dtype=str)
            filtered_trips = df_trips[df_trips["route_id"].isin(valid_route_ids)]

            if remover_garagem:
                if "trip_headsign" in filtered_trips.columns:
                    filtered_trips = filtered_trips[~filtered_trips["trip_headsign"].str.contains("garagem", case=False, na=False)]
                if "trip_short_name" in filtered_trips.columns:
                    filtered_trips = filtered_trips[~filtered_trips["trip_short_name"].str.contains("garagem", case=False, na=False)]

            if CALENDARIOS_ALVO and "service_id" in filtered_trips.columns:
                available_services = set(filtered_trips["service_id"].dropna().unique())
                matched_services = set()
                for cal in CALENDARIOS_ALVO:
                    cal_norm = str(cal).strip().upper()
                    for s in available_services:
                        s_norm = str(s).strip().upper()
                        if s_norm == cal_norm or s_norm.startswith(cal_norm + "_") or (cal_norm in ["REG", "REGULAR"] and "_REG" in s_norm):
                            matched_services.add(s)
                filtered_trips = filtered_trips[filtered_trips["service_id"].isin(matched_services)]

            valid_trip_ids = set(filtered_trips["trip_id"].dropna())
            valid_route_ids = set(filtered_trips["route_id"].dropna())
            if "service_id" in filtered_trips.columns:
                valid_service_ids = set(filtered_trips["service_id"].dropna())
            if "shape_id" in filtered_trips.columns:
                valid_shape_ids = set(filtered_trips["shape_id"].dropna())
            print(f"[OK] Trips identificadas: {len(valid_trip_ids)}")

        if not df_routes.empty and "agency_id" in df_routes.columns and valid_route_ids:
            valid_agency_ids = set(df_routes[df_routes["route_id"].isin(valid_route_ids)]["agency_id"].dropna())

        if "fare_rules.txt" in zin.namelist() and valid_route_ids:
            with zin.open("fare_rules.txt") as f:
                df_fare_rules = pd.read_csv(f, dtype=str)
            if "route_id" in df_fare_rules.columns and "fare_id" in df_fare_rules.columns:
                valid_fare_ids = set(df_fare_rules[df_fare_rules["route_id"].isin(valid_route_ids)]["fare_id"].dropna())

        if "stop_times.txt" in zin.namelist() and valid_trip_ids:
            with zin.open("stop_times.txt") as f:
                df_stop_times = pd.read_csv(f, dtype=str)
            filtered_stop_times = df_stop_times[df_stop_times["trip_id"].isin(valid_trip_ids)]
            if "stop_id" in filtered_stop_times.columns:
                valid_stop_ids = set(filtered_stop_times["stop_id"].dropna())
            print(f"[OK] Stops identificados: {len(valid_stop_ids)}")

    with zipfile.ZipFile(input_zip, "r") as zin, zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for filename in zin.namelist():
            if not filename.endswith(".txt"):
                zout.writestr(filename, zin.read(filename))
                continue

            raw_data = zin.read(filename)
            try:
                df = pd.read_csv(io.BytesIO(raw_data), dtype=str)
            except Exception as e:
                print(f"[AVISO] Erro ao analisar {filename}, copiando integralmente. Erro: {e}")
                zout.writestr(filename, raw_data)
                continue

            original_len = len(df)
            base_name = Path(filename).name

            if base_name == "agency.txt":
                if "agency_id" in df.columns:
                    df = df[df["agency_id"].isin(valid_agency_ids)]
            elif base_name == "routes.txt":
                if "route_short_name" in df.columns:
                    df = df[df["route_short_name"].isin(target_routes) & df["route_id"].isin(valid_route_ids)]
                else:
                    df = df[df["route_id"].isin(valid_route_ids)]
            elif base_name == "trips.txt":
                df = df[df["trip_id"].isin(valid_trip_ids)]
            elif base_name == "stop_times.txt":
                df = df[df["trip_id"].isin(valid_trip_ids)]
            elif base_name == "stops.txt":
                if "stop_id" in df.columns:
                    df = df[df["stop_id"].isin(valid_stop_ids)]
            elif base_name == "shapes.txt":
                if "shape_id" in df.columns:
                    df = df[df["shape_id"].isin(valid_shape_ids)]
            elif base_name in ["calendar.txt", "calendar_dates.txt"]:
                if "service_id" in df.columns:
                    df = df[df["service_id"].isin(valid_service_ids)]
            elif base_name in ["frequencies.txt", "transfers.txt"]:
                if "trip_id" in df.columns:
                    df = df[df["trip_id"].isin(valid_trip_ids)]
                elif "route_id" in df.columns:
                    df = df[df["route_id"].isin(valid_route_ids)]
                elif "from_stop_id" in df.columns and "to_stop_id" in df.columns:
                    df = df[df["from_stop_id"].isin(valid_stop_ids) & df["to_stop_id"].isin(valid_stop_ids)]
            elif base_name == "fare_rules.txt":
                if "route_id" in df.columns:
                    df = df[df["route_id"].isin(valid_route_ids)]
            elif base_name == "fare_attributes.txt":
                if "fare_id" in df.columns and valid_fare_ids:
                    df = df[df["fare_id"].isin(valid_fare_ids)]
                elif "route_id" in df.columns:
                    df = df[df["route_id"].isin(valid_route_ids)]

            buffer = io.StringIO()
            df.to_csv(buffer, index=False)
            zout.writestr(filename, buffer.getvalue())
            print(f"  {base_name}: reduzido de {original_len:,} para {len(df):,} linhas.")

    print(f"[OK] Sucesso! Arquivo '{output_zip}' gerado.")


if __name__ == "__main__":
    filter_gtfs()
