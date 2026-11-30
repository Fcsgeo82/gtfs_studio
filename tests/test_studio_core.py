"""Testes de integridade arquitetural, motores E2E e renderização headless (AppTest) do GTFS Studio."""

from __future__ import annotations

import ast
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestGTFSStudioArchitecture(unittest.TestCase):
    """Garante inventário completo dos 33 scripts, exclusão do script 3 e sintaxe limpa."""

    EXPECTED_SCRIPTS = {
        "pipelines/qh": {
            "1_extrair_qh_especificado_no_gtfs.py",
            "1.1_extrair_qh_partidas.py",
            "1.2_combinar_quadros_horarios.py",
            "1.3_qh_a_partir_de_partidas.py",
            "1.3.1_conferir_partidas_geradas.py",
            "1.4_qh_pf_a_partir_do_gtfs.py",
            "1.5_carregar_qh_no_gtfs.py",
        },
        "pipelines/gtfs": {
            "2_ajustar_stop_times.py",
            "4_trajetos_alternativos.py",
            "5_juntar_gtfs.py",
            "5.1_juntar_gtfs_sppo.py",
            "5.2_juntar_gtfs_simples.py",
            "5.3_juntar_gtfs_substituicao.py",
            "5.4_eliminar_duplicatas_gtfs.py",
            "5.5_juntar_gtfs_unificado.py",
            "9_filtrar_gtfs_por_lista.py",
            "10_juntar_dois_gtfs.py",
            "separar_1_extract_gtfs.py",
            "separar_2_remove_gtfs.py",
        },
        "pipelines/gis": {
            "6_gerar_shapes.py",
            "8_gerar_extensoes.py",
            "8.1_gerar_extensoes_rio.py",
        },
        "pipelines/os": {
            "7_lista_partidas.py",
            "7.1_resumo_os_domingo_du.py",
            "7.2_combinador_partidas.py",
            "generate_os.py",
            "generate_os_pf_input.py",
        },
        "pipelines/validacao": {
            "0_validar_gtfs_entrada.py",
            "1_validar_gtfs.py",
            "2_comparar_os_gtfs.py",
            "3_comparar_duas_os.py",
            "4_comparar_dois_gtfs.py",
            "5_retificar_gtfs_com_os.py",
        },
        "pipelines/dados": {
            "1_baixar_viagens_apuradas_subsidio.py",
        },
        "pipelines/frota": {
            "1_calcular_ciclos_gps.py",
            "2_consolidar_frota.py",
        },
    }

    def test_all_36_scripts_present_and_script_3_excluded(self):
        total = 0
        for rel_dir, expected_names in self.EXPECTED_SCRIPTS.items():
            pasta = REPO_ROOT / rel_dir
            self.assertTrue(pasta.is_dir(), f"Pasta ausente: {rel_dir}")
            present = {p.name for p in pasta.glob("*.py") if p.name != "__init__.py"}
            self.assertEqual(present, expected_names, f"Divergência em {rel_dir}")
            self.assertNotIn("3_desvios_nao-utilizar.py", present)
            total += len(present)
        self.assertEqual(total, 36)

    def test_all_python_files_parse_cleanly(self):
        py_files = [
            p for p in REPO_ROOT.rglob("*.py")
            if ".venv" not in p.parts and "__pycache__" not in p.parts
        ]
        self.assertGreaterEqual(len(py_files), 45)
        for p in py_files:
            with self.subTest(file=str(p.relative_to(REPO_ROOT))):
                source = p.read_text(encoding="utf-8")
                ast.parse(source, filename=str(p))


class TestEnginesEndToEnd(unittest.TestCase):
    """Testa motores padronizados de recorte (separar_GTFS) e geração de OS (gerar_os)."""

    def _criar_gtfs_sintetico(self, path_zip: Path):
        with zipfile.ZipFile(path_zip, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("agency.txt", "agency_id,agency_name,agency_url,agency_timezone\n22004,Transcarioca,http://x,America/Sao_Paulo\n")
            z.writestr("routes.txt", "route_id,agency_id,route_short_name,route_long_name,route_type\nR1,22004,805,Alvorada - Jd Oceanico,700\nR2,22004,SP324,Ribeira - Castelo,700\n")
            z.writestr(
                "trips.txt",
                "route_id,service_id,trip_id,trip_headsign,trip_short_name,direction_id,shape_id\n"
                "R1,U_REG,T1,Jd Oceanico,805,0,SH1\n"
                "R1,U_REG,T_GAR,Recolhe Garagem,805,0,SH1\n"
                "R2,U_REG,T2,Castelo,SP324,0,SH2\n",
            )
            z.writestr(
                "stop_times.txt",
                "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                "T1,06:00:00,06:00:00,S1,1\n"
                "T_GAR,23:00:00,23:00:00,S1,1\n"
                "T2,07:00:00,07:00:00,S2,1\n",
            )
            z.writestr("stops.txt", "stop_id,stop_name,stop_lat,stop_lon\nS1,Ponto 1,-22.9,-43.2\nS2,Ponto 2,-22.8,-43.1\n")
            z.writestr("shapes.txt", "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\nSH1,-22.9,-43.2,1\nSH2,-22.8,-43.1,1\n")
            z.writestr("calendar.txt", "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\nU_REG,1,1,1,1,1,0,0,20260101,20271231\n")

    def test_separar_extract_and_remove_gtfs(self):
        from pipelines.gtfs.separar_1_extract_gtfs import filter_gtfs
        from pipelines.gtfs.separar_2_remove_gtfs import remove_gtfs

        with tempfile.TemporaryDirectory() as tmp:
            p_in = Path(tmp) / "in.zip"
            p_ext = Path(tmp) / "ext.zip"
            p_rem = Path(tmp) / "rem.zip"
            self._criar_gtfs_sintetico(p_in)

            filter_gtfs({
                "INPUT_ZIP": str(p_in),
                "OUTPUT_ZIP": str(p_ext),
                "TARGET_ROUTES": ["805"],
                "REMOVER_GARAGEM": True,
            })
            with zipfile.ZipFile(p_ext) as z:
                trips_ext = pd.read_csv(z.open("trips.txt"), dtype=str)
                self.assertEqual(trips_ext["trip_id"].tolist(), ["T1"])

            remove_gtfs({
                "INPUT_ZIP": str(p_in),
                "OUTPUT_ZIP": str(p_rem),
                "REMOVED_ROUTES": ["SP324"],
            })
            with zipfile.ZipFile(p_rem) as z:
                routes_rem = pd.read_csv(z.open("routes.txt"), dtype=str)
                self.assertEqual(routes_rem["route_short_name"].tolist(), ["805"])

    def test_generate_os_synthetic_and_pf_input(self):
        from pipelines.os.generate_os import executar_geracao_os

        with tempfile.TemporaryDirectory() as tmp:
            p_parquet = Path(tmp) / "partidas_teste.parquet"
            out_sint = Path(tmp) / "os_sint"
            out_pfin = Path(tmp) / "os_pfin"

            df_part = pd.DataFrame([
                {"trip_short_name": "805", "trip_headsign": "Jd Oceanico", "route_long_name": "Alvorada - Jd Oceanico", "agency_name": "Transcarioca", "route_type": "700", "direction_id": "0", "tipo_dia": "du", "faixa": "06:00-09:00", "extensao": 10000},
                {"trip_short_name": "805", "trip_headsign": "Jd Oceanico", "route_long_name": "Alvorada - Jd Oceanico", "agency_name": "Transcarioca", "route_type": "700", "direction_id": "0", "tipo_dia": "du", "faixa": "06:00-09:00", "extensao": 10000},
                {"trip_short_name": "805", "trip_headsign": "Jd Oceanico", "route_long_name": "Alvorada - Jd Oceanico", "agency_name": "Transcarioca", "route_type": "700", "direction_id": "0", "tipo_dia": "pf", "faixa": "06:00-09:00", "extensao": 10000},
            ])
            df_part.to_parquet(p_parquet, index=False)

            executar_geracao_os({"INPUT_PATH": str(p_parquet), "OUTPUT_DIR": str(out_sint)}, usar_pf_do_input=False)
            self.assertTrue((out_sint / "tabela_programacao_OS.csv").is_file())
            self.assertTrue((out_sint / "tabela_dia_útil.csv").is_file())

            executar_geracao_os({"INPUT_PATH": str(p_parquet), "OUTPUT_DIR": str(out_pfin)}, usar_pf_do_input=True)
            self.assertTrue((out_pfin / "tabela_ponto_facultativo.csv").is_file())

    def test_gerar_frota_dispatch_simulation(self):
        import importlib
        mod_frota = importlib.import_module("pipelines.frota.2_consolidar_frota")
        consolidar_frota = mod_frota.consolidar_frota

        with tempfile.TemporaryDirectory() as tmp:
            p_part = Path(tmp) / "partidas.parquet"
            p_cic = Path(tmp) / "ciclos.parquet"
            p_csv = Path(tmp) / "frota.csv"
            p_pq = Path(tmp) / "frota.parquet"

            pd.DataFrame([
                {"trip_short_name": "805", "direction_id": "0", "tipo_dia": "du", "agency_name": "Transcarioca", "faixa": "06:00-09:00", "departure_time": "06:00:00"},
                {"trip_short_name": "805", "direction_id": "0", "tipo_dia": "du", "agency_name": "Transcarioca", "faixa": "06:00-09:00", "departure_time": "06:30:00"},
                {"trip_short_name": "805", "direction_id": "1", "tipo_dia": "du", "agency_name": "Transcarioca", "faixa": "06:00-09:00", "departure_time": "06:20:00"},
            ]).to_parquet(p_part, index=False)

            pd.DataFrame([
                {"linha": "805", "sentido": "0", "faixa": "06:00-09:00", "ciclo_p85_min": 80, "ciclo_medio_min": 60, "total_observacoes": 50},
                {"linha": "805", "sentido": "1", "faixa": "06:00-09:00", "ciclo_p85_min": 80, "ciclo_medio_min": 60, "total_observacoes": 50},
            ]).to_parquet(p_cic, index=False)

            consolidar_frota({
                "TIPO_DIA": "DU",
                "PARTIDAS_GTFS": str(p_part),
                "CICLOS_GPS_OUT": str(p_cic),
                "FROTA_FINAL_CSV": str(p_csv),
                "FROTA_FINAL_PARQUET": str(p_pq),
            })
            self.assertTrue(p_csv.is_file())
            self.assertTrue(p_pq.is_file())
            df_res = pd.read_parquet(p_pq)
            self.assertGreater(int(df_res["frota_necessaria_p85"].max()), 0)


class TestStreamlitAppHeadless(unittest.TestCase):
    """Renderiza o GTFS Studio e navega pelas 8 bancadas via AppTest sem exceções."""

    def test_boot_and_render_all_eight_workbenches(self):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(REPO_ROOT / "streamlit_app.py"), default_timeout=25)
        at.run()
        self.assertEqual(len(at.exception), 0, f"Exceção na página inicial: {at.exception}")

        for page_file in [
            "app_pages/p2_estudio_qh.py",
            "app_pages/p3_engenharia_gtfs.py",
            "app_pages/p4_lab_geoespacial.py",
            "app_pages/p7_rua_a_rua.py",
            "app_pages/p5_fabrica_os.py",
            "app_pages/p8_frota_bigquery.py",
            "app_pages/p6_validacao_retificacao.py",
        ]:
            with self.subTest(page=page_file):
                at.switch_page(page_file)
                at.run()
                self.assertEqual(len(at.exception), 0, f"Exceção em {page_file}: {at.exception}")


if __name__ == "__main__":
    unittest.main()
