# GTFS Studio

Plataforma unificada de **engenharia, validação, geoprocessamento e geração de Ordem de Serviço (OS)** da rede de transporte público do Rio de Janeiro (SMTR).

O **GTFS Studio** consolida em um único ambiente de trabalho os **4 repositórios operacionais** do ecossistema (`processar_gtfs`, `validacao_gtfs`, `gerar_os` e `separar_GTFS`), reunindo **33 scripts de pipeline** padronizados com `--config` e **6 aplicações interativas** sob uma interface técnica autoral com suporte a temas *Dark Control Room* (padrão) e *Light Editorial Técnico*.

---

## Como Iniciar

### Atalho Windows (1 clique)
Execute o arquivo [`Iniciar_GTFS_Studio.bat`](file:///c:/github_repositories/gtfs_studio/Iniciar_GTFS_Studio.bat).

### Linha de comando
```powershell
cd C:\github_repositories\gtfs_studio
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

---

## Arquitetura das 6 Bancadas (*Workbenches*)

| Bancada | Arquivo | Escopo Consolidado |
| :--- | :--- | :--- |
| **1. Central do estudo** | [`app_pages/p1_central_estudo.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p1_central_estudo.py) | Radar em tempo real dos 7 artefatos-chave no disco, gestão de Perfis de Estudo (`profiles/*.json`), histórico de execuções da sessão (Console CCv2) e catálogo completo. |
| **2. Estúdio de quadros horários** | [`app_pages/p2_estudio_qh.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p2_estudio_qh.py) | Scripts `1`, `1.1`, `1.2`, `1.3` + Gate `1.3.1`, `1.4` (PF do GTFS), `1.5`, Formatador interativo de QH (`app_format_qh`), Contador de partidas XLSX/TSV (`contar_partidas_app`) e Injetor cirúrgico 1:1 (`app_carregar_qh`). |
| **3. Engenharia e fusão GTFS** | [`app_pages/p3_engenharia_gtfs.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p3_engenharia_gtfs.py) | Gate de Entrada (`0`), Ajuste de `stop_times` por GPS (`2`), Trajetos Alternativos (`4`), Central de Fusão e Deduplicação (`5`, `5.1`–`5.5`, `10`) e Recorte em Cascata (`separar_1_extract_gtfs`, `separar_2_remove_gtfs` e `9_filtrar_gtfs_por_lista`). |
| **4. Laboratório geoespacial** | [`app_pages/p4_lab_geoespacial.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p4_lab_geoespacial.py) | Auditoria visual comparativa de traçados por distância de Hausdorff em mapa interativo `pydeck` (`auditoria_gtfs_app`), Geração de Shapes (`6`) e Extensões Oficiais `EPSG:31983` (`8` e `8.1`). |
| **5. Partidas e fábrica de OS** | [`app_pages/p5_fabrica_os.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p5_fabrica_os.py) | Extração de Lista de Partidas (`7`), Resumo Dom+DU (`7.1`), Combinador (`7.2`) e Geração Oficial de Tabelas de OS e Planos Gerais (`generate_os` com PF 62% DU e `generate_os_pf_input` com PF vindo do input). |
| **6. Validação e retificação** | [`app_pages/p6_validacao_retificacao.py`](file:///c:/github_repositories/gtfs_studio/app_pages/p6_validacao_retificacao.py) | Validador Estrutural de **41 checks** + Relatório PDF (`1_validar_gtfs`), Auditoria de Conteúdo OS×GTFS (`2`) conectada ao Retificador Automático (`5_retificar_gtfs_com_os`), Comparador OS×OS + Painel IVK (`3` + `auditoria_app`) e Comparador GTFS×GTFS (`4`). |

---

## Estrutura de Diretórios

```text
gtfs_studio/
├── .streamlit/config.toml      # Design System dual (Dark Control Room + Light Editorial)
├── app_pages/                  # As 6 bancadas operacionais (st.navigation)
├── core/                       # Gestão de perfis, radar de artefatos e executor de jobs
├── ui/                         # Componentes CCv2 (Context Strip, Execution Console), seletores e viewers
├── pipelines/                  # Os 33 scripts CLI autônomos (--config <json>)
│   ├── qh/                     # Scripts 1 a 1.5
│   ├── gtfs/                   # Scripts 2, 4, 5..5.5, 9, 10 + separar_1 / separar_2
│   ├── gis/                    # Scripts 6, 8, 8.1
│   ├── os/                     # Scripts 7, 7.1, 7.2 + generate_os / generate_os_pf_input
│   └── validacao/              # Scripts 0 a 5
├── src/                        # Motores compartilhados puros (qh_format, gtfs_carregar_qh)
├── profiles/                   # Perfis de estudo salvos localmente (.json)
├── tests/                      # Suíte automatizada (unittest + Streamlit AppTest)
├── streamlit_app.py            # Entry point principal
└── Iniciar_GTFS_Studio.bat     # Launcher Windows
```

---

## Testes Automatizados

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```
