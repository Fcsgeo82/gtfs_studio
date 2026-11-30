# AGENTS.md — Memória de Sessão (GTFS Studio)

Arquivo auto-carregado em toda sessão neste repositório. Mantenha conciso e atualizado.
Histórico detalhado em [`memory.md`](file:///c:/github_repositories/gtfs_studio/memory.md) e [`CHANGELOG.md`](file:///c:/github_repositories/gtfs_studio/CHANGELOG.md).

## Visão Geral
O **GTFS Studio** unifica os **7 repositórios operacionais** da SMTR (`processar_gtfs`, `validacao_gtfs`, `gerar_os`, `separar_GTFS`, `baixar_dados`, `rua-a-rua` e `gerar_frota`) em uma única plataforma Streamlit (`>=1.61`) com Design System próprio (`.streamlit/config.toml` dual Dark/Light) e Custom Components v2 (`st.components.v2`).

## Arquitetura e Convenções Críticas
- **Entry point**: [`streamlit_app.py`](file:///c:/github_repositories/gtfs_studio/streamlit_app.py) com `st.navigation` apontando para [`app_pages/`](file:///c:/github_repositories/gtfs_studio/app_pages) (8 bancadas: `p1`..`p8`). Nunca criar pasta `pages/` legada nem usar `use_container_width` (usar `width="stretch"`).
- **Componentes CCv2**: [`ui/components_ccv2.py`](file:///c:/github_repositories/gtfs_studio/ui/components_ccv2.py) declara `st.components.v2.component` uma única vez em nível de módulo (nunca usar `st.components.v1` depreciado).
- **36 Scripts CLI preservados**: localizados em `pipelines/{qh,gtfs,gis,os,validacao,dados,frota}/`, todos aceitando `--config <json>`. O antigo `3_desvios_nao-utilizar.py` foi intencionalmente excluído. Motor espacial `rua-a-rua` isolado em `rua_a_rua_core/`.
- **Invariantes de Domínio Obrigatórios**:
  1. Leitura de tabelas GTFS/CSVs com `dtype=str` para preservar zeros à esquerda.
  2. **Invariante 1:1 `trips`/`frequencies` (dbt/Sigmob)**: cada faixa em `frequencies.txt` possui seu próprio `trip_id` exclusivo em `trips.txt` e `stop_times.txt`, com `departure_time` da 1ª parada alinhado ao `start_time`.
  3. **Extensão GIS Oficial (`EPSG:31983`)**: máximo por itinerário regular, **excluindo `EXCEP` e desvios (`[` no `trip_headsign`)**.
  4. CSVs de QH gerados para upload no Sigmob mantêm `trip_id` vazio por design.

## Comandos Rápidos
```powershell
# Executar aplicação
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py

# Rodar suíte completa de testes (inclui Streamlit AppTest nas 6 páginas)
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

## Regra de Documentação
Após qualquer alteração de código validada, atualizar `AGENTS.md`, `memory.md`, `CHANGELOG.md` e `README.md` (e `.gitignore` se necessário). Nunca registrar credenciais ou segredos.
