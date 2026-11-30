"""generate_os.py (gerar_os) — Geração de Tabelas de Programação OS e Planos Gerais (PF estimado = 62% DU)."""

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TIPO_DIA_MAP = {
    "du": "Dia Útil",
    "sab": "Sábado",
    "dom": "Domingo",
    "pf": "Ponto Facultativo",
}

FAIXAS = [
    "00:00-01:00", "01:00-02:00", "02:00-03:00", "03:00-04:00",
    "04:00-05:00", "05:00-06:00", "06:00-09:00", "09:00-12:00",
    "12:00-15:00", "15:00-18:00", "18:00-21:00", "21:00-22:00",
    "22:00-23:00", "23:00-24:00",
]

FAIXAS_FMT = [
    "00h à 01h", "01h à 02h", "02h à 03h", "03h à 04h",
    "04h à 05h", "05h à 06h", "06h à 09h", "09h à 12h",
    "12h à 15h", "15h à 18h", "18h à 21h", "21h à 22h",
    "22h à 23h", "23h à 24h",
]

FAIXA_MAP = dict(zip(FAIXAS, FAIXAS_FMT))
TIPOS_DIA = ["Dia Útil", "Sábado", "Domingo", "Ponto Facultativo"]


def _load_cli_config() -> dict:
    parser = argparse.ArgumentParser(description="Gera tabela_programacao_OS.csv e Planos Gerais (PF sintético).")
    parser.add_argument("--config", type=str, default="", help="Caminho ou JSON inline de configuração")
    args, _ = parser.parse_known_args()
    if not args.config:
        return {}
    if os.path.isfile(args.config):
        with open(args.config, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    return json.loads(args.config)


def export_csv_br(df: pd.DataFrame, path: str):
    df.to_csv(path, sep=";", decimal=",", index=False, encoding="utf-8-sig")


def _carregar_partidas(caminho: str) -> pd.DataFrame:
    if caminho.lower().endswith(".parquet"):
        return pd.read_parquet(caminho)
    with open(caminho, "rb") as fh:
        primeira = fh.readline().decode("latin-1", errors="ignore")
    sep = ";" if primeira.count(";") >= primeira.count(",") else ","
    df = pd.read_csv(caminho, sep=sep, encoding="utf-8-sig")
    if "extensao" in df.columns:
        df["extensao"] = pd.to_numeric(df["extensao"].astype(str).str.replace(",", "."), errors="coerce").fillna(0)
    return df


def executar_geracao_os(cfg: dict, usar_pf_do_input: bool = False):
    ano_gtfs = str(cfg.get("ano_gtfs", "2026"))
    mes_gtfs = str(cfg.get("mes_gtfs", "11"))
    estudo_gtfs = str(cfg.get("estudo_gtfs", "05"))
    sufixo = f"{ano_gtfs}-{mes_gtfs}-{estudo_gtfs}Q"

    base_res = str(cfg.get("BASE_RESULTADOS", r"C:\R_SMTR\resultados"))
    default_out = os.path.join(base_res, "arquivos_os_pf" if usar_pf_do_input else "arquivos_os")

    input_path = str(cfg.get("INPUT_PATH") or os.path.join(base_res, "partidas", f"partidas_{sufixo}.parquet"))
    output_dir = str(cfg.get("OUTPUT_DIR") or default_out)
    fator_pf = float(cfg.get("fator_pf", 0.62))
    route_types = [str(x).strip() for x in cfg.get("route_types_permitidos", ["700"])]
    agencias_excluir = [str(x).strip() for x in cfg.get("agencias_excluir", ["MOBI-Rio"])]

    os.makedirs(output_dir, exist_ok=True)
    print(f"Lendo dados de partidas: {input_path}")
    if not os.path.exists(input_path):
        print(f"[ERRO] Arquivo {input_path} não encontrado.")
        sys.exit(1)

    df = _carregar_partidas(input_path)

    df["route_type"] = df["route_type"].astype(str).str.strip()
    df["agency_name"] = df["agency_name"].astype(str).str.strip()

    if route_types:
        df = df[df["route_type"].isin(route_types)].copy()
    if agencias_excluir:
        df = df[~df["agency_name"].isin(agencias_excluir)].copy()

    df["tipo_dia_completo"] = df["tipo_dia"].map(TIPO_DIA_MAP).fillna(df["tipo_dia"])

    resumo = df.groupby([
        "trip_short_name", "trip_headsign", "route_long_name",
        "agency_name", "direction_id", "tipo_dia_completo", "faixa", "extensao",
    ]).size().reset_index(name="partidas")

    resumo["quilometragem"] = resumo["partidas"] * (resumo["extensao"] / 1000.0)

    if not usar_pf_do_input:
        resumo = resumo[resumo["tipo_dia_completo"] != "Ponto Facultativo"].copy()
        pf = resumo[resumo["tipo_dia_completo"] == "Dia Útil"].copy()
        pf["eh_noturno"] = pf["trip_short_name"].astype(str).str.startswith("SN")
        pf["partidas"] = np.where(pf["eh_noturno"], pf["partidas"], (pf["partidas"] * fator_pf).round())
        pf["quilometragem"] = pf["partidas"] * (pf["extensao"] / 1000.0)
        pf["tipo_dia_completo"] = "Ponto Facultativo"
        pf = pf.drop(columns=["eh_noturno"])
        resumo_completo = pd.concat([resumo, pf], ignore_index=True)
        print(f"[OK] Ponto Facultativo estimado a {fator_pf*100:.0f}% do Dia Útil (noturnos SN preservados).")
    else:
        resumo_completo = resumo
        print("[OK] Ponto Facultativo lido diretamente do arquivo de entrada (sem estimativa sintética).")

    resumo_completo["col_partidas"] = "partidas " + resumo_completo["faixa"] + " - " + resumo_completo["tipo_dia_completo"]
    resumo_completo["col_km"] = "quilometragem " + resumo_completo["faixa"] + " - " + resumo_completo["tipo_dia_completo"]

    id_cols = ["trip_short_name", "trip_headsign", "route_long_name", "agency_name", "direction_id", "extensao"]

    partidas_pivot = resumo_completo.pivot_table(
        index=id_cols, columns="col_partidas", values="partidas", fill_value=0, aggfunc="sum"
    ).reset_index()

    km_pivot = resumo_completo.pivot_table(
        index=id_cols, columns="col_km", values="quilometragem", fill_value=0, aggfunc="sum"
    ).reset_index()

    tabela_final = pd.merge(partidas_pivot, km_pivot, on=id_cols)

    def get_sentido(row):
        headsign = str(row["trip_headsign"]).lower()
        if "circular" in headsign:
            return "Circular"
        dir_id = str(row["direction_id"])
        if dir_id == "0":
            return "Ida"
        if dir_id == "1":
            return "Volta"
        return dir_id

    tabela_final["Sentido"] = tabela_final.apply(get_sentido, axis=1)

    colunas_ordenadas = ["trip_short_name", "route_long_name", "agency_name", "Sentido", "extensao"]
    for tipo in TIPOS_DIA:
        for faixa in FAIXAS:
            col_part = f"partidas {faixa} - {tipo}"
            col_km = f"quilometragem {faixa} - {tipo}"
            if col_part in tabela_final.columns:
                colunas_ordenadas.extend([col_part, col_km])

    tabela_os = tabela_final[colunas_ordenadas].copy()
    tabela_os = tabela_os.rename(columns={
        "trip_short_name": "Serviço",
        "route_long_name": "Vista",
        "agency_name": "Consórcio",
        "extensao": "Extensão",
    }).sort_values(["Serviço", "Sentido"])

    part_int_cols = [c for c in tabela_os.columns if "partidas" in c.lower()]
    tabela_os[part_int_cols] = tabela_os[part_int_cols].round().astype(int)

    float_cols = tabela_os.select_dtypes(include=[np.float64, np.float32]).columns
    tabela_os[float_cols] = tabela_os[float_cols].round(3)

    os_csv_path = os.path.join(output_dir, "tabela_programacao_OS.csv")
    export_csv_br(tabela_os, os_csv_path)
    print(f"[OK] Exportado: {os_csv_path} ({len(tabela_os)} linhas)")

    for tipo in TIPOS_DIA:
        print(f"Processando Plano Geral: {tipo}...")
        cols_base = ["Serviço", "Vista", "Consórcio", "Sentido", "Extensão"]
        cols_dia = [c for c in tabela_os.columns if tipo in c]

        if not cols_dia:
            print(f"[AVISO] Nenhuma coluna encontrada para o dia '{tipo}'. Pulando.")
            continue

        df_tipo = tabela_os[cols_base + cols_dia].copy()
        if df_tipo.empty:
            print(f"[AVISO] Dados vazios para o dia '{tipo}'. Pulando.")
            continue

        extensoes = df_tipo.pivot_table(
            index=["Serviço", "Vista", "Consórcio"],
            columns="Sentido",
            values="Extensão",
            aggfunc="max",
            fill_value=0,
        ).reset_index()

        for s in ["Ida", "Volta", "Circular"]:
            col_name = f"Extensão de {s}" if s != "Circular" else "Extensão Circular"
            extensoes[col_name] = extensoes[s] if s in extensoes.columns else 0
            if s in extensoes.columns and s not in ["Serviço", "Vista", "Consórcio"]:
                extensoes = extensoes.drop(columns=[s])

        ext_cols = ["Serviço", "Vista", "Consórcio", "Extensão de Ida", "Extensão de Volta", "Extensão Circular"]
        extensoes = extensoes[[c for c in ext_cols if c in extensoes.columns]]

        part_cols = [c for c in cols_dia if "partidas" in c]
        km_cols = [c for c in cols_dia if "quilometragem" in c]

        df_tipo[f"Partidas - {tipo}"] = df_tipo[part_cols].sum(axis=1)
        df_tipo[f"Quilometragem - {tipo}"] = df_tipo[km_cols].sum(axis=1)

        pivoted_rows = []
        for (serv, vista, cons), group in df_tipo.groupby(["Serviço", "Vista", "Consórcio"], dropna=False):
            row_data = {"Serviço": serv, "Vista": vista, "Consórcio": cons}
            for s in ["Ida", "Volta", "Circular"]:
                s_group = group[group["Sentido"] == s]
                row_data[f"Partidas {s} - {tipo}"] = s_group[f"Partidas - {tipo}"].sum()

            row_data[f"Quilometragem - {tipo}"] = group[f"Quilometragem - {tipo}"].sum()
            p_ida = row_data.get(f"Partidas Ida - {tipo}", 0)
            p_volta = row_data.get(f"Partidas Volta - {tipo}", 0)
            p_circ = row_data.get(f"Partidas Circular - {tipo}", 0)
            row_data[f"Viagens - {tipo}"] = (p_ida + p_volta) / 2 + p_circ

            for f_orig, f_fmt in FAIXA_MAP.items():
                for s in ["Ida", "Volta", "Circular"]:
                    s_group = group[group["Sentido"] == s]
                    p_col = f"partidas {f_orig} - {tipo}"
                    k_col = f"quilometragem {f_orig} - {tipo}"
                    row_data[f"Partidas {s} {f_fmt} - {tipo}"] = s_group[p_col].sum() if p_col in s_group.columns else 0
                    row_data[f"Quilometragem {s} {f_fmt} - {tipo}"] = s_group[k_col].sum() if k_col in s_group.columns else 0

            pivoted_rows.append(row_data)

        if not pivoted_rows:
            continue

        df_final_tipo = pd.DataFrame(pivoted_rows)
        for col in ["Serviço", "Vista", "Consórcio"]:
            extensoes[col] = extensoes[col].astype(str)
            df_final_tipo[col] = df_final_tipo[col].astype(str)

        df_final_tipo = pd.merge(extensoes, df_final_tipo, on=["Serviço", "Vista", "Consórcio"])

        col_ordem = ["Serviço", "Vista", "Consórcio", "Extensão de Ida", "Extensão de Volta", "Extensão Circular"]
        col_ordem += [
            f"Partidas Ida - {tipo}", f"Partidas Volta - {tipo}", f"Partidas Circular - {tipo}",
            f"Viagens - {tipo}", f"Quilometragem - {tipo}",
        ]
        for f_fmt in FAIXAS_FMT:
            for s in ["Ida", "Volta", "Circular"]:
                col_ordem.append(f"Partidas {s} {f_fmt} - {tipo}")
                col_ordem.append(f"Quilometragem {s} {f_fmt} - {tipo}")

        available_cols = [c for c in col_ordem if c in df_final_tipo.columns]
        df_final_tipo = df_final_tipo[available_cols]

        p_ints = [c for c in df_final_tipo.columns if "partidas" in c.lower()]
        df_final_tipo[p_ints] = df_final_tipo[p_ints].round().astype(int)
        f_cols = df_final_tipo.select_dtypes(include=[np.float64, np.float32]).columns
        df_final_tipo[f_cols] = df_final_tipo[f_cols].round(3)

        nome_arquivo = f"tabela_{tipo.lower().replace(' ', '_')}.csv"
        path_arquivo = os.path.join(output_dir, nome_arquivo)
        export_csv_br(df_final_tipo, path_arquivo)
        print(f"[OK] Exportado: {path_arquivo} ({len(df_final_tipo)} serviços)")

    print("\n[OK] Geração de tabelas OS concluída com sucesso!")


def main():
    cfg = _load_cli_config()
    executar_geracao_os(cfg, usar_pf_do_input=bool(cfg.get("usar_pf_do_input", False)))


if __name__ == "__main__":
    main()
