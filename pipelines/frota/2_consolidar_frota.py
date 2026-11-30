"""2_consolidar_frota.py (gerar_frota) — Simulação cronológica de despacho para dimensionamento de frota com --config."""

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _load_cli_config() -> dict:
    parser = argparse.ArgumentParser(description="Consolida frota necessária cruzando partidas GTFS e ciclos GPS.")
    parser.add_argument("--config", type=str, default="", help="Caminho ou JSON inline de configuração")
    args, _ = parser.parse_known_args()
    if not args.config:
        return {}
    if os.path.isfile(args.config):
        with open(args.config, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    return json.loads(args.config)


def converter_horario_para_minutos(hora_str: str) -> int:
    try:
        partes = str(hora_str).split(":")
        h = int(partes[0])
        m = int(partes[1])
        t = h * 60 + m
        if t < 210:
            t += 1440
        return t
    except Exception:
        return 0


def obter_minutos_faixa(faixa: str):
    try:
        inicio, fim = str(faixa).split("-")
        t_start = converter_horario_para_minutos(inicio)
        t_end = converter_horario_para_minutos(fim)
        if t_end <= t_start:
            t_end += 1440
        return t_start, t_end
    except Exception:
        return 0, 1440


def consolidar_frota(cfg: dict | None = None):
    if cfg is None:
        cfg = _load_cli_config()

    base_res = Path(cfg.get("BASE_RESULTADOS", r"C:\R_SMTR\resultados"))
    res_dir = base_res / "frota_estimada"
    partidas_gtfs = Path(cfg.get("PARTIDAS_GTFS") or (base_res / "partidas" / "partidas.parquet"))
    ciclos_in = Path(cfg.get("CICLOS_GPS_OUT") or (res_dir / "ciclos_medios.parquet"))
    frota_csv = Path(cfg.get("FROTA_FINAL_CSV") or (res_dir / "frota_necessaria.csv"))
    frota_parquet = Path(cfg.get("FROTA_FINAL_PARQUET") or (res_dir / "frota_necessaria.parquet"))
    tipo_dia = str(cfg.get("TIPO_DIA", "DU")).lower()

    frota_csv.parent.mkdir(parents=True, exist_ok=True)
    frota_parquet.parent.mkdir(parents=True, exist_ok=True)

    print(f"Lendo partidas do GTFS em: {partidas_gtfs}")
    if not partidas_gtfs.exists():
        print(f"[ERRO] Arquivo de partidas não encontrado: {partidas_gtfs}")
        sys.exit(1)

    df_partidas = pd.read_parquet(partidas_gtfs) if str(partidas_gtfs).lower().endswith(".parquet") else pd.read_csv(partidas_gtfs, sep=";", dtype=str)

    df_partidas = df_partidas[
        (df_partidas["tipo_dia"].astype(str).str.lower() == tipo_dia)
        & (df_partidas["agency_name"].astype(str).str.lower() != "mobi-rio")
    ].copy()

    if df_partidas.empty:
        print(f"[ERRO] Nenhuma partida encontrada para tipo_dia='{tipo_dia}' (excluindo MOBI-Rio).")
        sys.exit(1)

    df_partidas["linha"] = df_partidas["trip_short_name"].astype(str).str.lstrip("0")
    df_partidas["sentido"] = df_partidas["direction_id"].astype(str)

    oferta = df_partidas.groupby(["linha", "sentido", "faixa"]).size().reset_index(name="qtd_partidas")

    print(f"Lendo ciclos reais em: {ciclos_in}")
    if not ciclos_in.exists():
        print(f"[ERRO] Arquivo de ciclos não encontrado: {ciclos_in}. Execute o passo 1 primeiro.")
        sys.exit(1)

    df_ciclos = pd.read_parquet(ciclos_in)
    df_ciclos["linha"] = df_ciclos["linha"].astype(str).str.lstrip("0")
    df_ciclos["sentido"] = df_ciclos["sentido"].astype(str)

    linhas = df_partidas["linha"].unique()

    def rodar_simulacao(coluna_ciclo: str):
        mapa_ciclos = df_ciclos.set_index(["linha", "faixa"])[coluna_ciclo].to_dict()
        mapa_mediana_linha = df_ciclos.groupby("linha")[coluna_ciclo].median().to_dict()
        media_global = df_ciclos[coluna_ciclo].mean()
        if pd.isna(media_global) or media_global == 0:
            media_global = 90.0

        def get_ciclo(linha, faixa):
            c = mapa_ciclos.get((linha, faixa))
            if pd.notna(c) and c > 0:
                return int(round(c))
            c = mapa_mediana_linha.get(linha)
            if pd.notna(c) and c > 0:
                return int(round(c))
            return int(round(media_global))

        frotas_calculadas = {}
        for linha in linhas:
            df_linha = df_partidas[df_partidas["linha"] == linha].copy()
            df_linha["partida_minutos"] = df_linha["departure_time"].apply(converter_horario_para_minutos)
            df_linha = df_linha.sort_values("partida_minutos")

            carros = []
            active_intervals = []

            for _, dep in df_linha.iterrows():
                sentido = dep["sentido"]
                faixa = dep["faixa"]
                partida_min = dep["partida_minutos"]
                ciclo = get_ciclo(linha, faixa)

                meio_ciclo = int(round(ciclo / 2))
                chegada_min = partida_min + meio_ciclo

                carro_encontrado = None
                for car in carros:
                    if car["terminal"] == sentido and car["disponivel_em"] <= partida_min:
                        if carro_encontrado is None or car["disponivel_em"] < carro_encontrado["disponivel_em"]:
                            carro_encontrado = car

                if carro_encontrado is not None:
                    carro_encontrado["terminal"] = "1" if sentido == "0" else "0"
                    carro_encontrado["disponivel_em"] = chegada_min
                    car_id = carro_encontrado["id"]
                else:
                    car_id = len(carros) + 1
                    carros.append({
                        "id": car_id,
                        "disponivel_em": chegada_min,
                        "terminal": "1" if sentido == "0" else "0",
                    })

                active_intervals.append({
                    "car_id": car_id,
                    "sentido": sentido,
                    "start": partida_min,
                    "end": chegada_min,
                })

            comb = df_linha[["sentido", "faixa"]].drop_duplicates()
            for _, row in comb.iterrows():
                sent = row["sentido"]
                faix = row["faixa"]
                t_start, t_end = obter_minutos_faixa(faix)

                intervals = [
                    i for i in active_intervals
                    if i["sentido"] == sent and not (i["end"] <= t_start or i["start"] >= t_end)
                ]

                max_ativos = 0
                if intervals:
                    for t in range(t_start, t_end):
                        ativos = sum(1 for i in intervals if i["start"] <= t < i["end"])
                        if ativos > max_ativos:
                            max_ativos = ativos

                frotas_calculadas[(linha, sent, faix)] = max_ativos
        return frotas_calculadas

    print("Simulando despacho cronológico (Ciclo Médio e Ciclo P85)...")
    frotas_medio = rodar_simulacao("ciclo_medio_min")
    frotas_p85 = rodar_simulacao("ciclo_p85_min")

    resultado = pd.merge(oferta, df_ciclos, on=["linha", "sentido", "faixa"], how="left")
    resultado["ciclo_p85_min"] = resultado["ciclo_p85_min"].astype(float)
    resultado["ciclo_medio_min"] = resultado["ciclo_medio_min"].astype(float)

    mapa_linha_p85 = df_ciclos.groupby(["linha", "sentido"])["ciclo_p85_min"].median().reset_index().rename(columns={"ciclo_p85_min": "ciclo_p85_linha"})
    resultado = pd.merge(resultado, mapa_linha_p85, on=["linha", "sentido"], how="left")
    resultado["ciclo_p85_min"] = resultado["ciclo_p85_min"].fillna(resultado["ciclo_p85_linha"])

    mapa_linha_medio = df_ciclos.groupby(["linha", "sentido"])["ciclo_medio_min"].mean().reset_index().rename(columns={"ciclo_medio_min": "ciclo_medio_linha"})
    resultado = pd.merge(resultado, mapa_linha_medio, on=["linha", "sentido"], how="left")
    resultado["ciclo_medio_min"] = resultado["ciclo_medio_min"].fillna(resultado["ciclo_medio_linha"])

    resultado["ciclo_p85_min"] = resultado["ciclo_p85_min"].fillna(df_ciclos["ciclo_p85_min"].median())
    media_glob = df_ciclos["ciclo_medio_min"].mean()
    resultado["ciclo_medio_min"] = resultado["ciclo_medio_min"].fillna(media_glob if pd.notna(media_glob) and media_glob > 0 else 90.0)

    resultado = resultado.drop(columns=[c for c in ["ciclo_p85_linha", "ciclo_medio_linha"] if c in resultado.columns])

    resultado["frota_necessaria"] = resultado.apply(lambda r: frotas_medio.get((r["linha"], r["sentido"], r["faixa"]), 0), axis=1)
    resultado["frota_necessaria_p85"] = resultado.apply(lambda r: frotas_p85.get((r["linha"], r["sentido"], r["faixa"]), 0), axis=1)

    def obter_duracao_faixa_horas(faixa: str) -> float:
        try:
            t_s, t_e = obter_minutos_faixa(faixa)
            return max(0.5, (t_e - t_s) / 60.0)
        except Exception:
            return 1.0

    resultado["duracao_horas"] = resultado["faixa"].apply(obter_duracao_faixa_horas)
    resultado["headway_min"] = ((resultado["duracao_horas"] * 60) / resultado["qtd_partidas"]).round(2)
    resultado = resultado.drop(columns=["duracao_horas"])

    resultado["ciclo_p85_min"] = resultado["ciclo_p85_min"].round().astype(int)
    resultado["ciclo_medio_min"] = resultado["ciclo_medio_min"].round().astype(int)
    resultado = resultado.sort_values(["linha", "sentido", "faixa"])

    resultado.to_csv(frota_csv, index=False, sep=";", decimal=",", encoding="utf-8-sig")
    resultado.to_parquet(frota_parquet, index=False)

    print(f"[OK] Consolidação finalizada ({len(resultado):,} registros).")
    print(f"[OK] Salvo CSV: {frota_csv}")
    print(f"[OK] Salvo Parquet: {frota_parquet}")


if __name__ == "__main__":
    consolidar_frota()
