"""
5_retificar_gtfs_com_os.py — Retifica GTFS com base nas partidas da OS
======================================================================
Atualiza as frequências e viagens do GTFS base para refletir fielmente a grade
de partidas especificada na Ordem de Serviço (OS), assumindo a OS como verdade
operacional:

1. Acrescenta a linha SN805 (O0805AAN0A), clonando rota, paradas e shapes da 805
   regular (O0805AAA0A) com as 14 partidas de domingo (D_REG) da OS.
2. Sincroniza as partidas de todas as linhas da OS para os tipos de dia
   selecionados (padrão: Domingo / D_REG; configurável para todos os tipos de dia).
3. Preserva o invariante 1:1 entre frequencies.txt e trips.txt (cada faixa
   horária possui um trip_id exclusivo em trips.txt e stop_times.txt).
4. Equaliza os headways por faixa com calcular_bandas_faixa, garantindo que
   a reexpansão (ceil) resulte no número exato de partidas da OS sem concentrar
   saídas no início da janela.
5. Preserva viagens de desvios e exceções (headsign contendo '[' ou EXCEP) e
   rotas fora do escopo da OS (MOBI-Rio, vans/STPC, executivos).

Uso:
    python 5_retificar_gtfs_com_os.py
    python 5_retificar_gtfs_com_os.py --os OS.csv --gtfs GTFS.zip --saida GTFS_retificado.zip
    python 5_retificar_gtfs_com_os.py --config '{"tipos_dia": ["domingo"]}'
"""

import argparse
import glob
import io
import json
import os
import re
import sys
import unicodedata
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent

# Entradas e saídas padrão
OS_PATH_PADRAO = str(SCRIPT_DIR / "OS.csv")
GTFS_PATH_PADRAO = str(SCRIPT_DIR / "GTFS.zip")
SAIDA_GTFS_PADRAO = str(SCRIPT_DIR / "GTFS_retificado.zip")

# Tipos de dia a processar por padrão
# Altere ou configure via CLI/config para estender a todos os dias
TIPOS_DIA_PADRAO = [
    "domingo",  # Padrão: apenas domingo
    # Descomente para incluir todos os tipos de dia:
    # "dia util",
    # "sabado",
    # "ponto facultativo",
]

# Mapeamento tipo de dia (normalizado) -> service_id do GTFS
MAPA_DIA_SERVICO_PADRAO = {
    "dia util": "U_REG",
    "sabado": "S_REG",
    "domingo": "D_REG",
    "ponto facultativo": "F_REG",
}

SENTIDO_PAR_DIR = {"ida": "0", "volta": "1", "circular": "0", "0": "0", "1": "1"}
DIR_PAR_SENTIDO = {"0": "Ida", "1": "Volta"}

# Regex para colunas de partidas com faixas horárias na OS
RE_FAIXA = re.compile(
    r"(?i)^partidas\s+(\d{1,2})(?::\d{2}|h)?\s*(?:à|-|–)?\s*(\d{1,2})(?::\d{2}|h)?\s*-\s*(.+)$"
)


def log_msg(msg: str):
    print(f"[{pd.Timestamp.now().strftime('%H:%M:%S')}] {msg}")


def normalizar_texto(texto: Any) -> str:
    if texto is None or pd.isna(texto):
        return ""
    s = str(texto).strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower()


def seconds_to_horario(total_seconds: int) -> str:
    if total_seconds < 0:
        total_seconds = 0
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    s = total_seconds % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def horario_to_seconds(hk_str: Any) -> int:
    if hk_str is None or pd.isna(hk_str):
        return -1
    parts = str(hk_str).strip().split(":")
    if len(parts) == 3:
        try:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
        except ValueError:
            return -1
    elif len(parts) == 2:
        try:
            return int(parts[0]) * 3600 + int(parts[1]) * 60
        except ValueError:
            return -1
    return -1


def calcular_bandas_faixa(ini: int, fim: int, n: int, granularidade: int = 300) -> List[Tuple[int, int, int, int]]:
    """Divide uma faixa [ini, fim) para acomodar exatamente `n` partidas de forma homogênea.

    Retorna lista de tuplas `(start, end, headway_secs, n_banda)`.
    Garante que sum(ceil((end - start) / headway)) == n.
    """
    dur = fim - ini
    if n <= 0 or dur <= 0:
        return []
    if n == 1:
        return [(ini, fim, dur, 1)]

    h0 = dur // n
    if h0 >= granularidade:
        passo = granularidade
    elif h0 >= 60:
        passo = 60
    else:
        passo = 1

    h_low = (h0 // passo) * passo
    if h_low < 1:
        h_low = 1

    k_high = (dur - n * h_low) // passo
    k_high = max(0, min(n, k_high))
    k_low = n - k_high
    h_high = h_low + passo

    resultado = []
    cursor = ini
    if k_low > 0:
        fim_low = cursor + k_low * h_low
        resultado.append((cursor, fim_low, h_low, k_low))
        cursor = fim_low
    if k_high > 0:
        fim_high = cursor + k_high * h_high
        resultado.append((cursor, fim_high, h_high, k_high))
    return resultado


def carregar_gtfs_zip(caminho_zip: str) -> Dict[str, pd.DataFrame]:
    """Lê todas as tabelas .txt do GTFS zip em DataFrames com dtype=str."""
    tabelas = {}
    with zipfile.ZipFile(caminho_zip, "r") as z:
        for info in z.infolist():
            if info.filename.endswith(".txt") and not info.filename.startswith("__MACOSX"):
                nome_base = Path(info.filename).name
                with z.open(info.filename) as f:
                    tabelas[nome_base] = pd.read_csv(f, dtype=str, keep_default_na=False)
    return tabelas


def salvar_gtfs_zip(tabelas: Dict[str, pd.DataFrame], caminho_zip: str):
    """Salva todas as tabelas em um arquivo GTFS .zip comprimido."""
    Path(caminho_zip).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(caminho_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for nome_base, df in tabelas.items():
            buffer = io.StringIO()
            df.to_csv(buffer, index=False, encoding="utf-8")
            z.writestr(nome_base, buffer.getvalue().encode("utf-8"))


def auto_detectar_csv_os(caminho: str) -> pd.DataFrame:
    """Carrega o CSV da OS detectando automaticamente separador e encoding."""
    encodings = ["utf-8-sig", "utf-8", "latin-1", "cp1252"]
    for enc in encodings:
        try:
            with open(caminho, "rb") as fh:
                primeira = fh.readline().decode(enc)
            sep = ";" if primeira.count(";") >= primeira.count(",") else ","
            df = pd.read_csv(caminho, sep=sep, encoding=enc, dtype=str, keep_default_na=False)
            if "Serviço" in df.columns or "servico" in [c.lower() for c in df.columns]:
                return df
        except Exception:
            continue
    raise ValueError(f"Não foi possível ler o arquivo OS: {caminho}")


def extrair_demandas_os(df_os: pd.DataFrame, tipos_dia_alvo: List[str]) -> Dict[Tuple[str, str, str], List[Tuple[int, int, int]]]:
    """Extrai da OS as faixas horárias com partidas > 0 por (tipo_dia, servico, direction_id).

    Retorna dict: {(tipo_dia, servico, direction_id): [(hora_ini, hora_fim, n_partidas), ...]}
    """
    col_servico = "Serviço" if "Serviço" in df_os.columns else next(c for c in df_os.columns if c.lower() == "servico")
    col_sentido = "Sentido" if "Sentido" in df_os.columns else next(c for c in df_os.columns if c.lower() == "sentido")

    demandas: Dict[Tuple[str, str, str], List[Tuple[int, int, int]]] = {}

    # Mapeia colunas de faixa por tipo de dia
    colunas_faixa_por_tipo: Dict[str, List[Tuple[int, int, str]]] = {}
    for c in df_os.columns:
        m = RE_FAIXA.match(c.strip())
        if m:
            h_ini = int(m.group(1))
            h_fim = int(m.group(2))
            tipo_bruto = m.group(3).strip()
            tipo_norm = normalizar_texto(tipo_bruto)
            colunas_faixa_por_tipo.setdefault(tipo_norm, []).append((h_ini, h_fim, c))

    # Ordena as faixas horárias
    for t in colunas_faixa_por_tipo:
        colunas_faixa_por_tipo[t].sort(key=lambda x: x[0])

    tipos_dia_norm = [normalizar_texto(t) for t in tipos_dia_alvo]

    for _, row in df_os.iterrows():
        svc = row[col_servico].strip()
        sentido_raw = normalizar_texto(row[col_sentido])
        dir_id = SENTIDO_PAR_DIR.get(sentido_raw, "")
        if not dir_id:
            continue

        for tipo in tipos_dia_norm:
            if tipo not in colunas_faixa_por_tipo:
                continue
            faixas_do_dia = colunas_faixa_por_tipo[tipo]
            lista_bandas = []
            for h_ini, h_fim, col_name in faixas_do_dia:
                val_str = str(row.get(col_name, "0")).strip().replace(",", ".")
                try:
                    n_part = int(float(val_str))
                except (ValueError, TypeError):
                    n_part = 0
                if n_part > 0:
                    lista_bandas.append((h_ini, h_fim, n_part))

            if lista_bandas:
                demandas[(tipo, svc, dir_id)] = lista_bandas

    return demandas


def garantir_rota_sn805(tabelas: Dict[str, pd.DataFrame]):
    """Garante a existência da rota SN805 (O0805AAN0A) clonada da 805 (O0805AAA0A)."""
    df_routes = tabelas.get("routes.txt")
    if df_routes is None:
        return

    if "O0805AAN0A" in df_routes["route_id"].values:
        log_msg("Rota SN805 (O0805AAN0A) já existe em routes.txt.")
        return

    # Busca a linha 805 regular
    rota_805 = df_routes[df_routes["route_id"] == "O0805AAA0A"]
    if rota_805.empty:
        rota_805 = df_routes[df_routes["route_short_name"] == "805"]

    if rota_805.empty:
        log_msg("⚠️ Rota molde 805 não encontrada em routes.txt para clonar SN805.")
        return

    nova_rota = rota_805.iloc[0].to_dict()
    nova_rota["route_id"] = "O0805AAN0A"
    nova_rota["route_short_name"] = "SN805"
    nova_rota["route_long_name"] = "Terminal Alvorada - Jardim Oceânico"

    tabelas["routes.txt"] = pd.concat([df_routes, pd.DataFrame([nova_rota])], ignore_index=True)
    log_msg("✓ Rota SN805 (O0805AAN0A) inserida com sucesso em routes.txt clonada da 805.")


def encontrar_molde_viagem(
    df_trips: pd.DataFrame,
    servico: str,
    dir_id: str,
    service_id_alvo: str,
) -> Optional[pd.Series]:
    """Localiza uma viagem regular adequada para servir de molde de paradas e shape.

    Ordem de busca:
    1. Trips regulares da linha (sem '[' no headsign e service_id != 'EXCEP')
    2. Preferência pela mesma direction_id
    3. Preferência pelo service_id alvo, depois U_REG, S_REG, F_REG, outros
    """
    # Para SN805, se não existirem trips próprias, busca na 805
    servico_busca = "805" if servico == "SN805" and not (df_trips["trip_short_name"] == "SN805").any() else servico

    candidatas = df_trips[df_trips["trip_short_name"] == servico_busca].copy()
    if candidatas.empty:
        return None

    # Filtra desvios e exceções
    if "trip_headsign" in candidatas.columns:
        candidatas = candidatas[~candidatas["trip_headsign"].astype(str).str.contains(r"\[", regex=True)]
    if "service_id" in candidatas.columns:
        candidatas = candidatas[candidatas["service_id"] != "EXCEP"]

    if candidatas.empty:
        # Fallback: qualquer trip do serviço
        candidatas = df_trips[df_trips["trip_short_name"] == servico_busca]

    # Filtro por direction_id
    cand_dir = candidatas[candidatas["direction_id"] == dir_id]
    if not cand_dir.empty:
        candidatas = cand_dir
    # Se não houver a direction_id especificada (ex.: linhas circulares 817, 831), usa as disponíveis

    # Ordem de preferência de service_id
    ordem_sid = [service_id_alvo, "U_REG", "S_REG", "F_REG", "U", "S", "D"]
    for sid in ordem_sid:
        m = candidatas[candidatas["service_id"] == sid]
        if not m.empty:
            return m.iloc[0]

    return candidatas.iloc[0]


def retificar_gtfs(
    tabelas: Dict[str, pd.DataFrame],
    demandas: Dict[Tuple[str, str, str], List[Tuple[int, int, int]]],
    mapa_dia_servico: Dict[str, str],
    granularidade: int = 300,
) -> Dict[str, Any]:
    """Aplica a equalização de partidas e frequências para todas as demandas informadas."""
    df_trips = tabelas["trips.txt"].copy()
    df_st = tabelas["stop_times.txt"].copy()
    df_freq = tabelas["frequencies.txt"].copy()
    df_routes = tabelas["routes.txt"].copy()

    # Garante colunas mínimas
    if "exact_times" not in df_freq.columns:
        df_freq["exact_times"] = "0"

    # Indexa stop_times por trip_id para acesso rápido
    st_por_trip = {}
    for tid, grupo in df_st.groupby("trip_id"):
        st_por_trip[tid] = grupo

    # Identifica viagens antigas a remover por (servico, dir_id, service_id)
    # Apenas viagens regulares (sem '[' e service_id != 'EXCEP')
    tids_remover = set()
    demandas_processadas = set()

    for (tipo_dia, servico, dir_id) in demandas.keys():
        service_id_alvo = mapa_dia_servico.get(tipo_dia)
        if not service_id_alvo:
            continue

        dem_key = (servico, dir_id, service_id_alvo)
        if dem_key in demandas_processadas:
            continue
        demandas_processadas.add(dem_key)

        # Viagens regulares existentes
        mask = (
            (df_trips["trip_short_name"] == servico)
            & (df_trips["direction_id"] == dir_id)
            & (df_trips["service_id"] == service_id_alvo)
        )
        if "trip_headsign" in df_trips.columns:
            mask = mask & (~df_trips["trip_headsign"].astype(str).str.contains(r"\[", regex=True))

        tids_antigos = df_trips.loc[mask, "trip_id"].tolist()
        tids_remover.update(tids_antigos)

    # Remove viagens antigas das tabelas
    if tids_remover:
        df_trips = df_trips[~df_trips["trip_id"].isin(tids_remover)]
        df_st = df_st[~df_st["trip_id"].isin(tids_remover)]
        df_freq = df_freq[~df_freq["trip_id"].isin(tids_remover)]
        log_msg(f"Removidas {len(tids_remover)} viagem(ns) regulares anteriores substituídas pela OS.")

    novas_trips = []
    novas_freqs = []
    novos_st = []

    total_partidas_inseridas = 0
    servicos_modificados = set()

    # Identifica route_id para cada servico
    route_map = {}
    for _, r in df_routes.iterrows():
        sn = str(r.get("route_short_name", "")).strip()
        rid = str(r.get("route_id", "")).strip()
        if sn and sn not in route_map:
            route_map[sn] = rid
    # Garante SN805
    route_map["SN805"] = "O0805AAN0A"

    for (tipo_dia, servico, dir_id), faixas in demandas.items():
        service_id_alvo = mapa_dia_servico.get(tipo_dia)
        if not service_id_alvo:
            continue

        molde_trip = encontrar_molde_viagem(tabelas["trips.txt"], servico, dir_id, service_id_alvo)
        if molde_trip is None:
            log_msg(f"⚠️ Molde não encontrado para {servico} dir={dir_id}. Ignorando.")
            continue

        molde_tid = molde_trip["trip_id"]
        molde_st = st_por_trip.get(molde_tid)
        if molde_st is None or molde_st.empty:
            log_msg(f"⚠️ Stop_times não encontrados para molde {molde_tid} ({servico}). Ignorando.")
            continue

        # Ordena paradas por stop_sequence
        molde_st = molde_st.copy()
        if "stop_sequence" in molde_st.columns:
            molde_st["_seq"] = pd.to_numeric(molde_st["stop_sequence"], errors="coerce")
            molde_st = molde_st.sort_values("_seq").drop(columns=["_seq"])

        t0_molde = horario_to_seconds(molde_st.iloc[0]["departure_time"])

        target_route_id = route_map.get(servico, molde_trip.get("route_id", ""))
        headsign = molde_trip.get("trip_headsign", "")
        shape_id = molde_trip.get("shape_id", "")

        for h_ini, h_fim, n_part in faixas:
            ini_sec = h_ini * 3600
            fim_sec = h_fim * 3600

            bandas = calcular_bandas_faixa(ini_sec, fim_sec, n_part, granularidade=granularidade)

            for b_ini, b_fim, hw_sec, _ in bandas:
                novo_tid = str(uuid.uuid4())

                # 1. trips.txt
                nova_trip_row = molde_trip.to_dict()
                nova_trip_row["trip_id"] = novo_tid
                nova_trip_row["route_id"] = target_route_id
                nova_trip_row["service_id"] = service_id_alvo
                nova_trip_row["trip_short_name"] = servico
                nova_trip_row["direction_id"] = dir_id
                nova_trip_row["trip_headsign"] = headsign
                nova_trip_row["shape_id"] = shape_id
                novas_trips.append(nova_trip_row)

                # 2. frequencies.txt (1:1 com trips.txt)
                novas_freqs.append({
                    "trip_id": novo_tid,
                    "start_time": seconds_to_horario(b_ini),
                    "end_time": seconds_to_horario(b_fim),
                    "headway_secs": str(hw_sec),
                    "exact_times": "0",
                })

                # 3. stop_times.txt
                st_banda = molde_st.copy()
                st_banda["trip_id"] = novo_tid
                delta_sec = b_ini - t0_molde
                if delta_sec != 0:
                    if "arrival_time" in st_banda.columns:
                        arr = st_banda["arrival_time"].apply(horario_to_seconds)
                        st_banda["arrival_time"] = (arr + delta_sec).apply(seconds_to_horario)
                    if "departure_time" in st_banda.columns:
                        dep = st_banda["departure_time"].apply(horario_to_seconds)
                        st_banda["departure_time"] = (dep + delta_sec).apply(seconds_to_horario)
                novos_st.append(st_banda)

                total_partidas_inseridas += n_part
                servicos_modificados.add(servico)

    # Concatena novos registros
    if novas_trips:
        df_trips = pd.concat([df_trips, pd.DataFrame(novas_trips)], ignore_index=True)
    if novas_freqs:
        df_freq = pd.concat([df_freq, pd.DataFrame(novas_freqs)], ignore_index=True)
    if novos_st:
        df_st = pd.concat([df_st] + novos_st, ignore_index=True)

    tabelas["trips.txt"] = df_trips
    tabelas["frequencies.txt"] = df_freq
    tabelas["stop_times.txt"] = df_st

    return {
        "total_partidas": total_partidas_inseridas,
        "total_viagens_geradas": len(novas_trips),
        "total_servicos_modificados": len(servicos_modificados),
    }


def main():
    parser = argparse.ArgumentParser(description="Retifica GTFS com base nas partidas da OS.")
    parser.add_argument("--os", default=OS_PATH_PADRAO, help="Caminho para o arquivo OS.csv")
    parser.add_argument("--gtfs", default=GTFS_PATH_PADRAO, help="Caminho para o GTFS.zip de entrada")
    parser.add_argument("--saida", default=SAIDA_GTFS_PADRAO, help="Caminho do GTFS retificado de saída")
    parser.add_argument("--config", default="", help="JSON de configuração sobrescrevendo parâmetros")
    args = parser.parse_args()

    caminho_os = args.os
    caminho_gtfs = args.gtfs
    caminho_saida = args.saida
    tipos_dia = list(TIPOS_DIA_PADRAO)
    mapa_dia_servico = dict(MAPA_DIA_SERVICO_PADRAO)

    if args.config:
        try:
            cfg = json.loads(args.config)
            if "os" in cfg:
                caminho_os = cfg["os"]
            if "gtfs" in cfg:
                caminho_gtfs = cfg["gtfs"]
            if "saida" in cfg:
                caminho_saida = cfg["saida"]
            if "tipos_dia" in cfg:
                tipos_dia = cfg["tipos_dia"]
            if "mapa_dia_servico" in cfg:
                mapa_dia_servico.update(cfg["mapa_dia_servico"])
        except Exception as e:
            log_msg(f"Aviso: falha ao interpretar --config: {e}")

    log_msg("Iniciando retificação do GTFS com base na OS...")
    log_msg(f"  OS de entrada: {caminho_os}")
    log_msg(f"  GTFS de entrada: {caminho_gtfs}")
    log_msg(f"  Saída pretendida: {caminho_saida}")
    log_msg(f"  Tipos de dia ativos: {tipos_dia}")

    if not Path(caminho_os).exists():
        log_msg(f"Erro: arquivo OS não encontrado: {caminho_os}")
        sys.exit(1)
    if not Path(caminho_gtfs).exists():
        log_msg(f"Erro: arquivo GTFS não encontrado: {caminho_gtfs}")
        sys.exit(1)

    log_msg("Lendo tabelas do GTFS...")
    tabelas = carregar_gtfs_zip(caminho_gtfs)
    log_msg(f"  Tabelas GTFS carregadas: {', '.join(tabelas.keys())}")

    log_msg("Garantindo rota SN805 em routes.txt...")
    garantir_rota_sn805(tabelas)

    log_msg("Lendo dados da OS e extraindo grade de partidas...")
    df_os = auto_detectar_csv_os(caminho_os)
    demandas = extrair_demandas_os(df_os, tipos_dia)
    log_msg(f"  Demandas identificadas: {len(demandas)} pares (tipo_dia, servico, sentido)")

    log_msg("Processando e equalizando frequências no GTFS...")
    resultado = retificar_gtfs(tabelas, demandas, mapa_dia_servico, granularidade=300)

    log_msg(f"  Serviços retificados: {resultado['total_servicos_modificados']}")
    log_msg(f"  Novas viagens/faixas geradas: {resultado['total_viagens_geradas']}")

    log_msg(f"Gravando GTFS retificado em: {caminho_saida}...")
    salvar_gtfs_zip(tabelas, caminho_saida)
    log_msg("✓ Retificação concluída com sucesso!")


if __name__ == "__main__":
    main()
