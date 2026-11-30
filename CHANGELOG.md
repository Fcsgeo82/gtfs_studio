# Changelog — GTFS Studio

Todas as alterações relevantes deste projeto são documentadas neste arquivo, seguindo [Keep a Changelog](https://keepachangelog.com/pt-BR/1.0.0/).

---

## [1.1.0] - 2026-11-30

### Adicionado
- **Incorporação de 3 novos projetos ao GTFS Studio (totalizando 7 repositórios e 36 scripts CLI)**:
  - **`rua-a-rua`** → Nova bancada [`app_pages/p7_rua_a_rua.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p7_rua_a_rua.py) + pacote [`rua_a_rua_core/`](file:///c:/github_repositories/gtfs_studio/rua_a_rua_core) com OSM Downloader (`osmnx`), carregador GTFS+Shapefile, cruzamento espacial RTree ordenado por logradouro, mapa de depuração Folium adaptativo ao tema e exportação CSV/GeoJSON/TXT.
  - **`baixar_dados`** → [`pipelines/dados/1_baixar_viagens_apuradas_subsidio.py`](file:///c:/github_repositories/gtfs_studio/pipelines/dados/1_baixar_viagens_apuradas_subsidio.py) parametrizado com `--config` para download diário de viagens apuradas do BigQuery (`basedosdados`).
  - **`gerar_frota`** → [`pipelines/frota/1_calcular_ciclos_gps.py`](file:///c:/github_repositories/gtfs_studio/pipelines/frota/1_calcular_ciclos_gps.py) e [`2_consolidar_frota.py`](file:///c:/github_repositories/gtfs_studio/pipelines/frota/2_consolidar_frota.py) parametrizados com `--config` e integrados à nova bancada [`app_pages/p8_frota_bigquery.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p8_frota_bigquery.py) com KPIs e gráfico de frota por faixa.
- **Identidade e Compartilhamento em Rede**: barra superior exibe o nome completo **`GTFS Studio`**; `.streamlit/config.toml` e `Iniciar_GTFS_Studio.bat` configurados para porta `8502` com `address = "0.0.0.0"`.

---

## [1.0.0] - 2026-11-30

### Adicionado
- **Fundação do GTFS Studio (`C:\github_repositories\gtfs_studio`)**: consolidação integral dos 4 projetos operacionais do workspace (`processar_gtfs`, `validacao_gtfs`, `gerar_os` e `separar_GTFS`), unificando **33 scripts CLI** (excluindo `3_desvios_nao-utilizar.py`) e **6 aplicações interativas**.
- **Design System Autoral Dual (`.streamlit/config.toml`)**:
  - Tipografia técnica `IBM Plex Sans` + `JetBrains Mono` e ícones vetoriais Material Symbols.
  - Tema padrão **Dark *"Control Room"*** (`#0B0F17` / `#131A26` / `#3B82F6`) + tema alternativo **Light *"Editorial Técnico"*** selecionável nativamente.
- **Componentes Interativos Custom Components v2 (`ui/components_ccv2.py`)**:
  - `gtfs_studio_context_strip`: barra superior fixa exibindo o Perfil de Estudo ativo, caminhos base e *pills* de prontidão dos artefatos em disco.
  - `gtfs_studio_console`: console de execução interativo com classificação semântica (`[OK]`, `[AVISO]`, `[ERRO]`), filtros por severidade, busca em tempo real e cópia rápida.
- **Seletor Inteligente de Arquivos (`ui/file_selector.py`)**: descoberta automática de arquivos recentes nas pastas do estudo + entrada de caminho + upload avulso.
- **6 Bancadas Operacionais (`app_pages/p1` a `p6`)**:
  1. *Central do estudo*: radar de artefatos, perfis persistentes (`profiles/*.json`), histórico de execuções e catálogo.
  2. *Estúdio de quadros horários*: scripts `1` a `1.5`, Formatador interativo QH, Contador de partidas XLSX/TSV e Injetor 1:1 com aprovação de clonagem.
  3. *Engenharia e fusão GTFS*: Gate `0`, Ajuste GPS (`2`), Alternativos (`4`), Fusões (`5`–`5.5`, `10`) e Recorte em Cascata unificando `separar_GTFS` (`1_extract` e `2_remove` com presets e leitura dinâmica de `routes.txt`) + `9_filtrar_gtfs_por_lista`.
  4. *Laboratório geoespacial*: Auditoria visual de traçados por distância de Hausdorff em mapa `pydeck` adaptativo ao tema + Shapes (`6`) + Extensões `EPSG:31983` (`8`, `8.1`).
  5. *Partidas e fábrica de OS*: Lista de partidas (`7`), Resumos (`7.1`, `7.2`) e Geradores parametrizados `generate_os` (PF 62% DU) e `generate_os_pf_input` (PF direto do input).
  6. *Validação e retificação*: Validador de 41 checks + PDF (`1`), Comparador OS×GTFS (`2`) integrado ao Retificador Automático (`5`), Comparador OS×OS + Painel IVK (`3` + `auditoria_app`) e Comparador GTFS×GTFS (`4`).
- **Suíte Unificada de Testes (`tests/`)**: testes unitários de formatação/injeção QH, junção unificada, lista de partidas, recorte em memória, geração de OS e renderização *headless* das 6 bancadas via `Streamlit AppTest`.
