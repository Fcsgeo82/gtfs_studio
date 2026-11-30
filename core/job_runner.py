"""Executor de Processos e Pipeline Jobs com streaming em tempo real e histórico."""

from __future__ import annotations

import json
import math
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import streamlit as st

from core.config_store import LOGS_DIR
from ui.components_ccv2 import render_studio_console

_PROGRESS_CAP = 0.95
_PROGRESS_TAU = 75.0
_POLL_TIMEOUT = 0.25
_EOF = object()


@dataclass
class JobRecord:
    """Registro persistido de uma execução realizada no GTFS Studio."""

    id_execucao: str
    modulo: str
    titulo_job: str
    script_nome: str
    iniciado_em: str
    duracao_seg: float
    return_code: int
    linhas_log: List[str] = field(default_factory=list)
    arquivo_log: str = ""

    @property
    def sucesso(self) -> bool:
        return self.return_code == 0


def get_job_history() -> List[JobRecord]:
    if "studio_job_history" not in st.session_state:
        st.session_state.studio_job_history = []
    return st.session_state.studio_job_history


def run_pipeline_job(
    script_path: str | Path,
    config: Optional[Dict[str, Any]] = None,
    *,
    extra_cli_args: Optional[List[str]] = None,
    modulo: str = "Pipeline",
    titulo_job: str = "",
    cwd: Optional[str] = None,
    salvar_log_disco: bool = True,
) -> JobRecord:
    """Executa um script Python como subprocesso com streaming ao vivo e Console CCv2 final."""
    caminho_script = Path(script_path).resolve()
    nome_script = caminho_script.name
    rotulo = titulo_job or nome_script

    config_file: Optional[str] = None
    cmd = [sys.executable, str(caminho_script)]

    if extra_cli_args:
        cmd.extend(extra_cli_args)

    if config is not None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
            config_file = f.name
        cmd.extend(["--config", config_file])

    progress_bar = st.progress(0.0, text=f"Inicializando {rotulo}…")
    live_box = st.empty()
    logs: List[str] = []

    sub_env = os.environ.copy()
    sub_env["PYTHONIOENCODING"] = "utf-8"

    ts_inicio = datetime.now()
    start = time.monotonic()
    return_code = 1

    try:
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            cwd=cwd or str(caminho_script.parent),
            env=sub_env,
            encoding="utf-8",
            errors="replace",
        )

        out_q: queue.Queue = queue.Queue()

        def _reader():
            try:
                assert process.stdout is not None
                for line in iter(process.stdout.readline, ""):
                    out_q.put(line.rstrip("\r\n"))
            finally:
                if process.stdout is not None:
                    process.stdout.close()
                out_q.put(_EOF)

        reader = threading.Thread(target=_reader, daemon=True)
        reader.start()

        def _bar_fraction(elapsed: float) -> float:
            return _PROGRESS_CAP * (1.0 - math.exp(-elapsed / _PROGRESS_TAU))

        saw_eof = False
        while not saw_eof:
            try:
                item = out_q.get(timeout=_POLL_TIMEOUT)
            except queue.Empty:
                elapsed = time.monotonic() - start
                frac = min(_bar_fraction(elapsed), 0.99)
                progress_bar.progress(frac, text=f"Executando {rotulo}… {int(frac * 100)}% · {elapsed:.1f}s")
                continue

            if item is _EOF:
                saw_eof = True
                break

            elapsed = time.monotonic() - start
            logs.append(str(item))
            ultimas = logs[-180:] if len(logs) > 180 else logs
            live_box.code("\n".join(ultimas), language="text")
            frac = min(_bar_fraction(elapsed), 0.99)
            progress_bar.progress(frac, text=f"Executando {rotulo}… {int(frac * 100)}% · {elapsed:.1f}s")

        reader.join(timeout=2.0)
        return_code = process.wait()
    except Exception as exc:
        logs.append(f"[ERRO] Exceção ao executar subprocesso: {exc}")
        return_code = 1
    finally:
        if config_file and os.path.exists(config_file):
            try:
                os.remove(config_file)
            except OSError:
                pass

    elapsed_total = time.monotonic() - start
    live_box.empty()

    if return_code == 0:
        progress_bar.progress(1.0, text=f"Concluído com sucesso em {elapsed_total:.1f}s")
    else:
        progress_bar.empty()
        st.error(f"Execução de `{rotulo}` finalizada com código de saída {return_code} ({elapsed_total:.1f}s).", icon=":material/error:")

    caminho_log_salvo = ""
    if salvar_log_disco and logs:
        try:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            stamp = ts_inicio.strftime("%Y%m%d_%H%M%S")
            arq_log = LOGS_DIR / f"{stamp}_{caminho_script.stem}.log"
            arq_log.write_text("\n".join(logs), encoding="utf-8")
            caminho_log_salvo = str(arq_log)
        except OSError:
            pass

    job_id = f"job_{ts_inicio.strftime('%H%M%S')}_{len(get_job_history()) + 1}"
    registro = JobRecord(
        id_execucao=job_id,
        modulo=modulo,
        titulo_job=rotulo,
        script_nome=nome_script,
        iniciado_em=ts_inicio.strftime("%d/%m/%Y %H:%M:%S"),
        duracao_seg=round(elapsed_total, 2),
        return_code=return_code,
        linhas_log=logs,
        arquivo_log=caminho_log_salvo,
    )
    get_job_history().insert(0, registro)

    render_studio_console(
        script_label=f"{rotulo} ({nome_script})",
        status="OK" if return_code == 0 else "ERR",
        elapsed_str=f"{elapsed_total:.1f}s",
        lines=logs,
        key=f"console_{job_id}",
    )

    return registro
