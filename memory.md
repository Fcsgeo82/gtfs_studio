# memory.md — Memória Técnica do GTFS Studio

> Atualizado em: **2026-11-30** (v1.0.0)

## 1. Origem e Motivação
Criado em 2026-11-30 para unificar a rotina operacional antes fragmentada entre 4 repositórios separados no workspace `processar_gtfs.code-workspace`:
1. `processar_gtfs` (23 scripts ativos + `app.py` + `app_format_qh.py` + `app_carregar_qh.py`)
2. `separar_GTFS` (`1_extract_gtfs.py` e `2_remove_gtfs.py` — agora padronizados com `--config` em `pipelines/gtfs/separar_1_extract_gtfs.py` e `separar_2_remove_gtfs.py`)
3. `gerar_os` (`generate_os.py` e `generate_os_pf_input.py` padronizados com `--config` em `pipelines/os/`, além das lógicas de `auditoria_app.py`, `auditoria_gtfs_app.py` e `contar_partidas_app.py` absorvidas nas bancadas 6, 4 e 2)
4. `validacao_gtfs` (scripts `0` a `5`, incluindo os 41 checks do `1_validar_gtfs.py` e o `5_retificar_gtfs_com_os.py`, em `pipelines/validacao/`)

Os 4 repositórios originais foram mantidos intactos no disco durante a transição.

## 2. Decisões de Engenharia Relevantes
- **Padronização CLI `--config`**: `separar_1_extract_gtfs.py`, `separar_2_remove_gtfs.py`, `generate_os.py` e `generate_os_pf_input.py` receberam suporte completo a `--config <arquivo_ou_json>` mantendo retrocompatibilidade com execução sem argumentos.
- **Compatibilidade de Imports**: Os módulos puros `qh_format.py` e `gtfs_carregar_qh.py` residem em `src/` para preservar compatibilidade direta com `1.5_carregar_qh_no_gtfs.py` e com os testes unitários migrados. Nos scripts `1.4` e `1.5` (alocados em `pipelines/qh/`), `_REPO_RAIZ` foi ajustado para `Path(__file__).resolve().parents[2]`.
- **UI & CCv2**: Uso exclusivo de APIs modernas do Streamlit `>=1.61` (`st.navigation`, `st.Page`, `st.segmented_control`, `st.pills`, `width="stretch"` e `st.components.v2.component` com variáveis CSS `--st-*`).
