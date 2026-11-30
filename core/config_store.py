"""Gestão de Perfis de Estudo, Contexto Global e Radar de Artefatos em Disco."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = REPO_ROOT / "profiles"
LOGS_DIR = REPO_ROOT / "logs"


@dataclass
class StudyContext:
    """Estado contextual do estudo ativo no GTFS Studio."""

    nome_perfil: str = "Estudo Padrão SMTR"
    BASE_DADOS: str = "C:/R_SMTR/dados"
    BASE_RESULTADOS: str = "C:/R_SMTR/resultados"
    ano_gtfs: str = "2026"
    mes_gtfs: str = "11"
    estudo_gtfs: str = "04"
    gtfs_processar: str = "sppo"
    descricao: str = "Configuração ativa da sessão"

    @property
    def sufixo(self) -> str:
        return f"{self.ano_gtfs}-{self.mes_gtfs}-{self.estudo_gtfs}Q"

    @property
    def pasta_gtfs_ano(self) -> str:
        return f"{self.BASE_DADOS}/gtfs/{self.ano_gtfs}"

    @property
    def gtfs_bruto_padrao(self) -> str:
        return f"{self.pasta_gtfs_ano}/{self.gtfs_processar}_{self.sufixo}.zip"

    @property
    def gtfs_proc_padrao(self) -> str:
        return f"{self.pasta_gtfs_ano}/{self.gtfs_processar}_{self.sufixo}_PROC.zip"

    @property
    def gtfs_combi_padrao(self) -> str:
        return f"{self.pasta_gtfs_ano}/gtfs_combi_{self.sufixo}.zip"

    @property
    def gtfs_pub_padrao(self) -> str:
        return f"{self.pasta_gtfs_ano}/gtfs_rio-de-janeiro_pub.zip"

    @property
    def partidas_parquet_padrao(self) -> str:
        return f"{self.BASE_RESULTADOS}/partidas/partidas_{self.sufixo}.parquet"

    @property
    def os_csv_padrao(self) -> str:
        return f"{self.BASE_RESULTADOS}/arquivos_os/tabela_programacao_OS.csv"

    @property
    def os_excep_padrao(self) -> str:
        return f"{self.BASE_DADOS}/os/os_{self.ano_gtfs}-{self.mes_gtfs}-{self.estudo_gtfs}_excep.csv"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StudyContext":
        campos = {f.name for f in cls.__dataclass_fields__.values()}
        filtrado = {k: str(v) for k, v in data.items() if k in campos and v is not None}
        return cls(**filtrado)


@dataclass
class ArtifactStatus:
    """Metadados de saúde de um artefato esperado do estudo no disco."""

    chave: str
    rotulo: str
    etapa: str
    caminho: str
    existe: bool
    tamanho_mb: float = 0.0
    modificado_em: str = ""

    @property
    def tamanho_fmt(self) -> str:
        if not self.existe:
            return "Ausente"
        if self.tamanho_mb >= 1.0:
            return f"{self.tamanho_mb:,.1f} MB".replace(",", "X").replace(".", ",").replace("X", ".")
        kb = self.tamanho_mb * 1024
        return f"{kb:,.0f} KB".replace(",", ".")


def _slugify(nome: str) -> str:
    limpo = re.sub(r"[^a-zA-Z0-9_-]+", "_", nome.strip().lower()).strip("_")
    return limpo or "perfil"


def list_profiles() -> List[Dict[str, Any]]:
    """Lista todos os perfis JSON disponíveis em profiles/."""
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    perfis: List[Dict[str, Any]] = []
    for arq in sorted(PROFILES_DIR.glob("*.json")):
        try:
            conteudo = json.loads(arq.read_text(encoding="utf-8"))
            conteudo["_arquivo"] = arq.name
            perfis.append(conteudo)
        except Exception:
            continue
    return perfis


def save_profile(ctx: StudyContext) -> Path:
    """Persiste um StudyContext em profiles/<slug>.json."""
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    slug = _slugify(ctx.nome_perfil)
    destino = PROFILES_DIR / f"{slug}.json"
    destino.write_text(json.dumps(ctx.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


def delete_profile(filename: str) -> bool:
    """Remove um perfil salvo, preservando default_example.json."""
    if filename == "default_example.json":
        return False
    alvo = PROFILES_DIR / filename
    if alvo.is_file():
        alvo.unlink()
        return True
    return False


def inspect_study_artifacts(ctx: StudyContext) -> List[ArtifactStatus]:
    """Inspeciona no disco os principais artefatos esperados do estudo ativo."""
    alvos = [
        ("gtfs_bruto", f"GTFS Bruto ({ctx.gtfs_processar.upper()})", "Entrada", ctx.gtfs_bruto_padrao),
        ("gtfs_proc", f"GTFS Ajustado (_PROC)", "Engenharia GTFS", ctx.gtfs_proc_padrao),
        ("os_excep", "OS Excepcionalidades", "Alternativos", ctx.os_excep_padrao),
        ("gtfs_combi", "GTFS Combinado", "Fusão GTFS", ctx.gtfs_combi_padrao),
        ("gtfs_pub", "GTFS Público RJ", "Publicação", ctx.gtfs_pub_padrao),
        ("partidas", "Lista de Partidas (.parquet)", "Partidas", ctx.partidas_parquet_padrao),
        ("os_tabela", "Tabela Programação OS", "Fábrica de OS", ctx.os_csv_padrao),
    ]

    status_list: List[ArtifactStatus] = []
    for chave, rotulo, etapa, caminho in alvos:
        p = Path(caminho)
        if p.is_file():
            stat = p.stat()
            mb = stat.st_size / (1024 * 1024)
            dt = datetime.fromtimestamp(stat.st_mtime).strftime("%d/%m/%Y %H:%M")
            status_list.append(
                ArtifactStatus(
                    chave=chave,
                    rotulo=rotulo,
                    etapa=etapa,
                    caminho=str(p),
                    existe=True,
                    tamanho_mb=mb,
                    modificado_em=dt,
                )
            )
        else:
            status_list.append(
                ArtifactStatus(
                    chave=chave,
                    rotulo=rotulo,
                    etapa=etapa,
                    caminho=caminho,
                    existe=False,
                )
            )
    return status_list


def discover_files_in_study(
    ctx: StudyContext,
    extensions: tuple[str, ...] = (".zip",),
    extra_dirs: Optional[List[str]] = None,
    max_results: int = 80,
) -> List[str]:
    """Descobre arquivos recentes nas pastas do estudo para popular seletores rápidos."""
    candidatos_dirs = [
        ctx.pasta_gtfs_ano,
        f"{ctx.BASE_DADOS}/gtfs",
        f"{ctx.BASE_DADOS}/os",
        f"{ctx.BASE_RESULTADOS}/partidas",
        f"{ctx.BASE_RESULTADOS}/arquivos_os",
        f"{ctx.BASE_RESULTADOS}/arquivos_os_pf",
        f"{ctx.BASE_RESULTADOS}/validacoes_snapshot",
        str(REPO_ROOT),
    ]
    if extra_dirs:
        candidatos_dirs.extend(extra_dirs)

    encontrados: Dict[str, float] = {}
    exts_low = tuple(e.lower() for e in extensions)

    for pasta_str in candidatos_dirs:
        if not pasta_str:
            continue
        p = Path(pasta_str)
        if not p.is_dir():
            continue
        try:
            for item in p.iterdir():
                if item.is_file() and item.suffix.lower() in exts_low:
                    norm = str(item.resolve()).replace("\\", "/")
                    if norm not in encontrados:
                        encontrados[norm] = item.stat().st_mtime
        except OSError:
            continue

    ordenados = sorted(encontrados.items(), key=lambda kv: kv[1], reverse=True)
    return [caminho for caminho, _ in ordenados[:max_results]]
