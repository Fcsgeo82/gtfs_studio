"""Seletor inteligente de arquivos do estudo (descoberta em disco + caminho manual + upload)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import List, Optional

import streamlit as st

from core.config_store import StudyContext, discover_files_in_study


def smart_file_input(
    label: str,
    default_path: str,
    *,
    key: str,
    ctx: StudyContext,
    extensions: tuple[str, ...] = (".zip",),
    help_text: str = "",
    allow_upload: bool = True,
    extra_dirs: Optional[List[str]] = None,
) -> str:
    """Widget composto para selecionar arquivo detectado no estudo, digitar caminho ou enviar upload."""
    descobertos = discover_files_in_study(ctx, extensions=extensions, extra_dirs=extra_dirs)

    opcoes_modo = ["Caminho / Estudo"]
    if descobertos:
        opcoes_modo.append(f"Recentes ({len(descobertos)})")
    if allow_upload:
        opcoes_modo.append("Upload avulso")

    with st.container(border=False):
        if len(opcoes_modo) > 1:
            col_lbl, col_mode = st.columns([3, 2], vertical_alignment="bottom")
            with col_lbl:
                st.markdown(f"**{label}**")
            with col_mode:
                modo = st.segmented_control(
                    f"Origem de {label}",
                    opcoes_modo,
                    default=opcoes_modo[0],
                    key=f"{key}__mode",
                    label_visibility="collapsed",
                )
        else:
            st.markdown(f"**{label}**")
            modo = "Caminho / Estudo"

        caminho_escolhido = default_path

        if modo and modo.startswith("Recentes") and descobertos:
            idx_default = descobertos.index(default_path) if default_path in descobertos else 0
            caminho_escolhido = st.selectbox(
                label,
                descobertos,
                index=idx_default,
                key=f"{key}__recent",
                help=help_text,
                label_visibility="collapsed",
            )
        elif modo == "Upload avulso" and allow_upload:
            tipos = [e.lstrip(".") for e in extensions]
            up = st.file_uploader(
                label,
                type=tipos,
                key=f"{key}__upload",
                help=help_text,
                label_visibility="collapsed",
            )
            if up is not None:
                pasta_tmp = Path(tempfile.gettempdir()) / "gtfs_studio_uploads"
                pasta_tmp.mkdir(parents=True, exist_ok=True)
                destino = pasta_tmp / up.name
                destino.write_bytes(up.getvalue())
                caminho_escolhido = str(destino).replace("\\", "/")
                st.caption(f":material/check_circle: Arquivo recebido em `{destino.name}` ({len(up.getvalue()) / (1024*1024):.1f} MB)")
            else:
                st.caption(":material/upload_file: Envie um arquivo acima ou alterne para Caminho / Estudo.")
                caminho_escolhido = ""
        else:
            caminho_escolhido = st.text_input(
                label,
                value=default_path,
                key=f"{key}__path",
                help=help_text,
                label_visibility="collapsed",
            )

        if caminho_escolhido:
            p = Path(caminho_escolhido)
            if p.is_file():
                mb = p.stat().st_size / (1024 * 1024)
                st.caption(f":green[:material/check_circle: Encontrado no disco ({mb:.1f} MB)] · `{p.name}`")
            elif modo != "Upload avulso":
                st.caption(f":orange[:material/schedule: Caminho ainda não existente no disco] · `{os.path.basename(caminho_escolhido)}`")

    return caminho_escolhido
