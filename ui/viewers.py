"""Visualizadores padronizados de dados, métricas e cabeçalhos de seção do GTFS Studio."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, List, Optional, Sequence

import pandas as pd
import streamlit as st


def fmt_br(val: Any, decimais: int = 1, sinal: bool = False, unidade: str = "") -> str:
    """Formata valores numéricos no padrão brasileiro (milhar '.' e decimal ',')."""
    if pd.isna(val) or val is None or val == "":
        return "—"
    try:
        vf = float(val)
        texto = f"{vf:+,.{decimais}f}" if sinal else f"{vf:,.{decimais}f}"
        texto_br = texto.replace(",", "X").replace(".", ",").replace("X", ".")
        return f"{texto_br} {unidade}".strip() if unidade else texto_br
    except Exception:
        return str(val)


def section_header(titulo: str, subtitulo: str = "", badge: str = "", icon: str = ":material/layers:"):
    """Cabeçalho técnico padronizado para bancadas de trabalho do GTFS Studio."""
    badge_md = f"  :blue-badge[{badge}]" if badge else ""
    st.markdown(f"### {icon} {titulo}{badge_md}")
    if subtitulo:
        st.caption(subtitulo)


def render_kpi_row(items: Sequence[tuple[str, str, Optional[str]]]):
    """Renderiza uma faixa responsiva de métricas com borda técnica.

    Cada item: `(label, value, delta_or_none)`.
    """
    cols = st.columns(len(items))
    for col, (lbl, val, delta) in zip(cols, items):
        with col:
            st.metric(label=lbl, value=val, delta=delta, border=True)


def render_csv_inspector(
    csv_path: str | Path,
    *,
    titulo: str = "Resultado gerado",
    key_prefix: str = "insp",
    max_rows_preview: int = 1000,
):
    """Carrega e exibe um arquivo CSV recém-gerado com busca rápida e botão de download."""
    p = Path(csv_path)
    if not p.is_file():
        return

    try:
        primeira = p.open("rb").readline().decode("latin-1", errors="ignore")
        sep = ";" if primeira.count(";") >= primeira.count(",") else ","
        df = pd.read_csv(p, sep=sep, dtype=str, encoding="utf-8-sig")
    except Exception:
        try:
            df = pd.read_csv(p, sep=sep, dtype=str, encoding="latin-1")
        except Exception as exc:
            st.warning(f"Não foi possível pré-visualizar `{p.name}`: {exc}")
            return

    with st.container(border=True):
        c1, c2, c3 = st.columns([3, 2, 1], vertical_alignment="center")
        with c1:
            st.markdown(f"**:material/table_chart: {titulo}** · `{p.name}` ({len(df):,} linhas)".replace(",", "."))
        with c2:
            filtro = st.text_input(
                f"Filtrar {p.name}",
                value="",
                placeholder="Filtrar texto na tabela...",
                key=f"{key_prefix}_q_{p.name}",
                label_visibility="collapsed",
            )
        with c3:
            st.download_button(
                "Baixar CSV",
                data=p.read_bytes(),
                file_name=p.name,
                mime="text/csv",
                icon=":material/download:",
                key=f"{key_prefix}_dl_{p.name}",
                width="stretch",
            )

        vis = df
        if filtro.strip():
            termo = filtro.strip().lower()
            mask = vis.apply(lambda col: col.astype(str).str.lower().str.contains(termo, na=False)).any(axis=1)
            vis = vis[mask]

        st.dataframe(vis.head(max_rows_preview), width="stretch", hide_index=True)
