"""Módulo 1 — Central do Estudo: Radar de artefatos, Perfis de estudo e Histórico de execuções."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.config_store import (
    REPO_ROOT,
    StudyContext,
    delete_profile,
    inspect_study_artifacts,
    list_profiles,
    save_profile,
)
from core.job_runner import get_job_history
from ui.components_ccv2 import render_studio_console
from ui.viewers import render_kpi_row, section_header

ctx: StudyContext = st.session_state.study_ctx
artefatos = inspect_study_artifacts(ctx)
historico = get_job_history()

prontos = sum(1 for a in artefatos if a.existe)
mb_total = sum(a.tamanho_mb for a in artefatos if a.existe)
n_jobs = len(historico)
n_ok = sum(1 for j in historico if j.sucesso)

render_kpi_row([
    ("Artefatos prontos no estudo", f"{prontos} / {len(artefatos)}", f"Sufixo {ctx.sufixo}"),
    ("Volume mapeado em disco", f"{mb_total:,.1f} MB".replace(",", "X").replace(".", ",").replace("X", "."), ctx.gtfs_processar.upper()),
    ("Execuções nesta sessão", str(n_jobs), f"{n_ok} concluída(s) com êxito" if n_jobs else "Nenhum job rodado"),
    ("Módulos integrados", "36 scripts + 7 apps", "7 repositórios unificados"),
])

aba_sel = st.segmented_control(
    "Visão da central",
    [
        ":material/radar: Radar de artefatos",
        ":material/bookmarks: Perfis de estudo",
        ":material/history: Histórico de execuções",
        ":material/inventory_2: Catálogo consolidado",
    ],
    default=":material/radar: Radar de artefatos",
    key="home_tab_sel",
    label_visibility="collapsed",
)

if not aba_sel or "Radar" in aba_sel:
    section_header(
        "Radar de saúde dos artefatos do estudo",
        f"Verificação em tempo real dos insumos e saídas esperados para o estudo {ctx.sufixo} ({ctx.gtfs_processar.upper()}).",
        badge=ctx.sufixo,
        icon=":material/radar:",
    )

    cols = st.columns(2)
    for idx, art in enumerate(artefatos):
        with cols[idx % 2]:
            with st.container(border=True):
                c_top1, c_top2 = st.columns([3, 1], vertical_alignment="center")
                with c_top1:
                    st.markdown(f"**{art.rotulo}**")
                    st.caption(f"Etapa: {art.etapa}")
                with c_top2:
                    if art.existe:
                        st.badge("Pronto", icon=":material/check:", color="green")
                    else:
                        st.badge("Pendente", icon=":material/schedule:", color="gray")

                st.code(art.caminho, language="text")
                if art.existe:
                    st.caption(f":material/hard_drive: Tamanho: **{art.tamanho_fmt}** · Atualizado em `{art.modificado_em}`")
                else:
                    st.caption(":material/info: Arquivo ainda não gerado neste caminho para o estudo atual.")

elif "Perfis" in aba_sel:
    section_header(
        "Gestão de perfis de estudo",
        "Salve combinações de diretórios, ano, mês, quinzena e modal para alternar rapidamente entre estudos na barra lateral.",
        icon=":material/bookmarks:",
    )

    col_form, col_list = st.columns([2, 3])
    with col_form:
        with st.form("form_novo_perfil", border=True):
            st.markdown("**:material/add_circle: Salvar novo perfil (ou atualizar)**")
            novo_nome = st.text_input("Nome do perfil", value=f"Estudo {ctx.sufixo} ({ctx.gtfs_processar.upper()})")
            nova_desc = st.text_input("Descrição operacional", value=ctx.descricao)
            b_dados = st.text_input("BASE_DADOS", value=ctx.BASE_DADOS)
            b_res = st.text_input("BASE_RESULTADOS", value=ctx.BASE_RESULTADOS)
            c1, c2, c3 = st.columns(3)
            with c1:
                p_ano = st.text_input("Ano", value=ctx.ano_gtfs)
            with c2:
                p_mes = st.text_input("Mês", value=ctx.mes_gtfs)
            with c3:
                p_est = st.text_input("Quinzena/Estudo", value=ctx.estudo_gtfs)
            p_mod = st.selectbox("Modal padrão", ["sppo", "brt", "rio"], index=["sppo", "brt", "rio"].index(ctx.gtfs_processar))

            if st.form_submit_button("Salvar e ativar perfil", type="primary", icon=":material/save:", width="stretch"):
                novo_ctx = StudyContext(
                    nome_perfil=novo_nome.strip() or "Perfil sem nome",
                    BASE_DADOS=b_dados.strip(),
                    BASE_RESULTADOS=b_res.strip(),
                    ano_gtfs=p_ano.strip(),
                    mes_gtfs=p_mes.strip(),
                    estudo_gtfs=p_est.strip(),
                    gtfs_processar=p_mod,
                    descricao=nova_desc.strip(),
                )
                arq = save_profile(novo_ctx)
                st.session_state.study_ctx = novo_ctx
                st.success(f"Perfil salvo em `{arq.name}` e ativado!", icon=":material/check_circle:")
                st.rerun()

    with col_list:
        perfis = list_profiles()
        for p in perfis:
            with st.container(border=True):
                c1, c2, c3 = st.columns([3, 1, 1], vertical_alignment="center")
                with c1:
                    nome_p = p.get("nome_perfil", p["_arquivo"])
                    ativo_tag = " :green-badge[Ativo]" if nome_p == ctx.nome_perfil else ""
                    st.markdown(f"**{nome_p}**{ativo_tag}")
                    st.caption(
                        f"`{p.get('ano_gtfs')}-{p.get('mes_gtfs')}-{p.get('estudo_gtfs')}Q` · "
                        f"Modal `{str(p.get('gtfs_processar', 'sppo')).upper()}` · {p.get('descricao', '')}"
                    )
                with c2:
                    if st.button("Carregar", key=f"load_p_{p['_arquivo']}", icon=":material/upload:", width="stretch"):
                        st.session_state.study_ctx = StudyContext.from_dict(p)
                        st.rerun()
                with c3:
                    desab = p["_arquivo"] == "default_example.json"
                    if st.button("Excluir", key=f"del_p_{p['_arquivo']}", icon=":material/delete:", disabled=desab, width="stretch"):
                        delete_profile(p["_arquivo"])
                        st.rerun()

elif "Histórico" in aba_sel:
    section_header(
        "Histórico de execuções da sessão",
        "Inspecione os logs completos de qualquer processamento executado no GTFS Studio.",
        icon=":material/history:",
    )
    if not historico:
        st.caption(":material/info: Nenhuma tarefa foi executada ainda nesta sessão.")
    else:
        opcoes_jobs = [
            f"[{j.iniciado_em}] {j.modulo} — {j.titulo_job} ({'OK' if j.sucesso else f'ERRO {j.return_code}'} · {j.duracao_seg}s)"
            for j in historico
        ]
        escolhido_idx = st.selectbox(
            "Selecione uma execução para inspecionar o console",
            range(len(opcoes_jobs)),
            format_func=lambda i: opcoes_jobs[i],
            key="hist_job_sel",
        )
        job = historico[escolhido_idx]
        render_studio_console(
            script_label=f"{job.titulo_job} ({job.script_nome})",
            status="OK" if job.sucesso else "ERR",
            elapsed_str=f"{job.duracao_seg:.1f}s",
            lines=job.linhas_log,
            key=f"hist_console_{job.id_execucao}",
        )
        if job.arquivo_log:
            st.caption(f":material/description: Log persistido em disco: `{job.arquivo_log}`")

else:
    section_header(
        "Catálogo consolidado de ferramentas (36 scripts + 7 apps)",
        "Mapeamento integral dos 7 projetos unificados no GTFS Studio (excluindo apenas o antigo script 3 descontinuado).",
        icon=":material/inventory_2:",
    )
    catalogo = []
    for pasta, bancada in [
        ("pipelines/qh", "2. Estúdio de quadros horários"),
        ("pipelines/gtfs", "3. Engenharia e fusão GTFS"),
        ("pipelines/gis", "4. Laboratório geoespacial"),
        ("pipelines/os", "5. Partidas e fábrica de OS"),
        ("pipelines/validacao", "6. Validação e retificação"),
        ("pipelines/dados", "7. Frota, GPS e BigQuery (baixar_dados)"),
        ("pipelines/frota", "7. Frota, GPS e BigQuery (gerar_frota)"),
    ]:
        for arq in sorted((REPO_ROOT / pasta).glob("*.py")):
            if arq.name == "__init__.py":
                continue
            catalogo.append({
                "Bancada no Studio": bancada,
                "Pacote": pasta,
                "Script": arq.name,
                "Tamanho (KB)": f"{arq.stat().st_size / 1024:.1f}",
            })
    df_cat = pd.DataFrame(catalogo)
    st.dataframe(df_cat, width="stretch", hide_index=True)
