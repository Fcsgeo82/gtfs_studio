"""generate_os_pf_input.py (gerar_os) — Geração de Tabelas OS usando Ponto Facultativo direto do input."""

import os
import sys
from pathlib import Path

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

from generate_os import _load_cli_config, executar_geracao_os


def main():
    cfg = _load_cli_config()
    executar_geracao_os(cfg, usar_pf_do_input=True)


if __name__ == "__main__":
    main()
