"""1_calcular_ciclos_gps.py (gerar_frota) — Extrai tempos de ciclo reais do BigQuery (GPS SPPO) com --config."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _load_cli_config() -> dict:
    parser = argparse.ArgumentParser(description="Calcula ciclos reais (médio e P85) via BigQuery GPS SPPO.")
    parser.add_argument("--config", type=str, default="", help="Caminho ou JSON inline de configuração")
    args, _ = parser.parse_known_args()
    if not args.config:
        return {}
    if os.path.isfile(args.config):
        with open(args.config, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    return json.loads(args.config)


def processar_ciclos(cfg: dict | None = None):
    if cfg is None:
        cfg = _load_cli_config()

    data_inicio = str(cfg.get("DATA_INICIO", "2026-06-01"))
    data_fim = str(cfg.get("DATA_FIM", "2026-06-30"))
    tipo_dia = str(cfg.get("TIPO_DIA", "DU")).upper()
    gcp_project = str(cfg.get("GCP_PROJECT", "rj-smtr"))
    bq_table_gps = str(cfg.get("BQ_TABLE_GPS", "rj-smtr.monitoramento.view_gps_sppo_completo"))
    base_res = Path(cfg.get("BASE_RESULTADOS", r"C:\R_SMTR\resultados"))
    ciclos_out = Path(cfg.get("CICLOS_GPS_OUT") or (base_res / "frota_estimada" / "ciclos_medios.parquet"))
    ciclos_out.parent.mkdir(parents=True, exist_ok=True)

    print(f"Iniciando cálculo de ciclos entre {data_inicio} e {data_fim} (TIPO_DIA={tipo_dia})...")
    start_time = time.time()

    from google.cloud import bigquery

    client = bigquery.Client(project=gcp_project)

    if tipo_dia == "DU":
        filtro_dia = "AND EXTRACT(DAYOFWEEK FROM timestamp_gps) IN (2, 3, 4, 5, 6)"
    elif tipo_dia == "SAB":
        filtro_dia = "AND EXTRACT(DAYOFWEEK FROM timestamp_gps) = 7"
    elif tipo_dia == "DOM":
        filtro_dia = "AND EXTRACT(DAYOFWEEK FROM timestamp_gps) = 1"
    else:
        filtro_dia = ""

    query = f"""
    WITH Eventos AS (
        SELECT
            id_veiculo,
            servico as linha,
            timestamp_gps,
            status,
            LAG(status) OVER (PARTITION BY id_veiculo, servico ORDER BY timestamp_gps) as status_anterior
        FROM `{bq_table_gps}`
        WHERE data BETWEEN '{data_inicio}' AND '{data_fim}'
    ),
    Partidas AS (
        SELECT
            id_veiculo,
            linha,
            timestamp_gps as hora_partida,
            CASE
                WHEN EXTRACT(HOUR FROM timestamp_gps) BETWEEN 6 AND 8 THEN '06:00-09:00'
                WHEN EXTRACT(HOUR FROM timestamp_gps) BETWEEN 9 AND 11 THEN '09:00-12:00'
                WHEN EXTRACT(HOUR FROM timestamp_gps) BETWEEN 12 AND 14 THEN '12:00-15:00'
                WHEN EXTRACT(HOUR FROM timestamp_gps) BETWEEN 15 AND 17 THEN '15:00-18:00'
                WHEN EXTRACT(HOUR FROM timestamp_gps) BETWEEN 18 AND 20 THEN '18:00-21:00'
                WHEN EXTRACT(HOUR FROM timestamp_gps) = 23 THEN '23:00-24:00'
                ELSE FORMAT('%02d:00-%02d:00', EXTRACT(HOUR FROM timestamp_gps), EXTRACT(HOUR FROM timestamp_gps)+1)
            END as faixa
        FROM Eventos
        WHERE status_anterior = 'Parado terminal' AND status = 'Em operação'
          {filtro_dia}
    ),
    Ciclos AS (
        SELECT
            id_veiculo,
            linha,
            faixa,
            hora_partida,
            LEAD(hora_partida) OVER (PARTITION BY id_veiculo, linha ORDER BY hora_partida) as proxima_partida
        FROM Partidas
    ),
    CiclosCalculados AS (
        SELECT
            linha,
            faixa,
            TIMESTAMP_DIFF(proxima_partida, hora_partida, MINUTE) as ciclo_min
        FROM Ciclos
        WHERE proxima_partida IS NOT NULL
          AND TIMESTAMP_DIFF(proxima_partida, hora_partida, MINUTE) BETWEEN 30 AND 300
    )
    SELECT
        linha,
        faixa,
        CAST(PERCENTILE_CONT(ciclo_min, 0.85) OVER (PARTITION BY linha, faixa) AS INT64) as ciclo_p85_min,
        CAST(AVG(ciclo_min) OVER (PARTITION BY linha, faixa) AS INT64) as ciclo_medio_min,
        COUNT(ciclo_min) OVER (PARTITION BY linha, faixa) as total_observacoes
    FROM CiclosCalculados
    GROUP BY linha, faixa, ciclo_min
    """

    print("Executando query no BigQuery...")
    try:
        df_ciclos = client.query(query).to_dataframe(create_bqstorage_client=False)
    except Exception as e:
        print(f"[ERRO] Falha ao consultar BigQuery: {e}")
        print("Certifique-se de autenticar via: gcloud auth application-default login")
        sys.exit(1)

    df_ciclos = df_ciclos.drop_duplicates(subset=["linha", "faixa"])
    df_ciclos_0 = df_ciclos.copy()
    df_ciclos_0["sentido"] = "0"
    df_ciclos_1 = df_ciclos.copy()
    df_ciclos_1["sentido"] = "1"
    df_ciclos = pd.concat([df_ciclos_0, df_ciclos_1], ignore_index=True)

    df_ciclos.to_parquet(ciclos_out, index=False)
    print(f"[OK] Consulta concluída ({len(df_ciclos):,} linhas sumarizadas) em {time.time() - start_time:.1f}s")
    print(f"[OK] Ciclos salvos em: {ciclos_out}")


if __name__ == "__main__":
    processar_ciclos()
