"""Shell global do GTFS Studio: estado da sessão, dock lateral e barra superior CCv2."""

from __future__ import annotations

import streamlit as st

from core.config_store import (
    StudyContext,
    inspect_study_artifacts,
    list_profiles,
    save_profile,
)
from ui.components_ccv2 import render_context_strip

_SCOPED_STUDIO_STYLE = """
<style>
/* Ajustes estruturais sutis de densidade estilo IDE (sem sobrescrever paleta de config.toml) */
.block-container {
    padding-top: 1.4rem !important;
    padding-bottom: 2.5rem !important;
    max-width: 100% !important;
}
[data-testid="stMetricValue"] {
    font-family: 'JetBrains Mono', monospace !important;
    letter-spacing: -0.02em;
}
</style>
"""


def init_studio_state() -> StudyContext:
    """Inicializa e sincroniza o StudyContext ativo em st.session_state."""
    if "study_ctx" not in st.session_state:
        perfis = list_profiles()
        if perfis:
            st.session_state.study_ctx = StudyContext.from_dict(perfis[0])
        else:
            st.session_state.study_ctx = StudyContext()
    return st.session_state.study_ctx


def render_sidebar_context() -> StudyContext:
    """Renderiza o controle compacto de Contexto do Estudo na barra lateral."""
    ctx = init_studio_state()

    with st.sidebar:
        st.markdown("### :material/hub: GTFS Studio")
        st.caption("Engenharia de Rede, Validação & OS")

        perfis = list_profiles()
        nomes_perfis = [p.get("nome_perfil", p["_arquivo"]) for p in perfis]

        with st.expander("Contexto do estudo ativo", expanded=True, icon=":material/tune:"):
            if nomes_perfis:
                idx_atual = nomes_perfis.index(ctx.nome_perfil) if ctx.nome_perfil in nomes_perfis else 0
                escolhido = st.selectbox(
                    "Perfil carregado",
                    nomes_perfis,
                    index=idx_atual,
                    key="sb_perfil_sel",
                )
                if escolhido != ctx.nome_perfil:
                    dados_p = next((p for p in perfis if p.get("nome_perfil") == escolhido), None)
                    if dados_p:
                        ctx = StudyContext.from_dict(dados_p)
                        st.session_state.study_ctx = ctx
                        st.rerun()

            c_ano, c_mes, c_est = st.columns(3)
            with c_ano:
                ctx.ano_gtfs = st.text_input("Ano", value=ctx.ano_gtfs, key="sb_ano")
            with c_mes:
                ctx.mes_gtfs = st.text_input("Mês", value=ctx.mes_gtfs, key="sb_mes")
            with c_est:
                ctx.estudo_gtfs = st.text_input("Estudo", value=ctx.estudo_gtfs, key="sb_estudo")

            opcoes_modal = ["sppo", "brt", "rio"]
            idx_m = opcoes_modal.index(ctx.gtfs_processar) if ctx.gtfs_processar in opcoes_modal else 0
            ctx.gtfs_processar = st.segmented_control(
                "Modal base",
                opcoes_modal,
                default=opcoes_modal[idx_m],
                key="sb_modal",
            ) or ctx.gtfs_processar

            ctx.BASE_DADOS = st.text_input(
                "Pasta de dados (BASE_DADOS)",
                value=ctx.BASE_DADOS,
                key="sb_base_dados",
            )
            ctx.BASE_RESULTADOS = st.text_input(
                "Pasta de resultados",
                value=ctx.BASE_RESULTADOS,
                key="sb_base_resultados",
            )

            if st.button("Salvar no perfil ativo", icon=":material/save:", width="stretch", key="sb_save_prof"):
                save_profile(ctx)
                st.toast(f"Perfil '{ctx.nome_perfil}' atualizado!", icon=":material/check_circle:")

        st.session_state.study_ctx = ctx
    return ctx


def render_top_shell(ctx: StudyContext, page_title: str, page_icon: str):
    """Renderiza estilos estruturais, barra superior CCv2 de contexto e título da bancada."""
    st.html(_SCOPED_STUDIO_STYLE)

    artefatos = inspect_study_artifacts(ctx)
    mapa_curto = {
        "gtfs_bruto": "GTFS Bruto",
        "gtfs_proc": "GTFS _PROC",
        "os_excep": "OS Excep",
        "gtfs_combi": "GTFS Combi",
        "gtfs_pub": "GTFS Pub",
        "partidas": "Partidas",
        "os_tabela": "Tabela OS",
    }
    payload_arts = [
        {
            "rotulo": a.rotulo,
            "rotulo_curto": mapa_curto.get(a.chave, a.rotulo),
            "existe": a.existe,
            "tamanho_fmt": a.tamanho_fmt if a.existe else "",
            "caminho": a.caminho,
            "modificado_em": a.modificado_em,
        }
        for a in artefatos
    ]

    render_context_strip(
        nome_perfil=ctx.nome_perfil,
        sufixo=ctx.sufixo,
        modal=ctx.gtfs_processar.upper(),
        base_dados=ctx.BASE_DADOS,
        base_resultados=ctx.BASE_RESULTADOS,
        artifacts=payload_arts,
    )

    st.markdown(f"## {page_icon} {page_title}")
