"""
Handler para leitura e validação de arquivos GTFS.
"""
import io
import os
import tempfile
import zipfile
from pathlib import Path
from typing import Optional
import geopandas as gpd
import partridge
from rua_a_rua_core.utils.logger import get_logger
from rua_a_rua_core.models.data_models import GTFSData
from rua_a_rua_core.config import GTFS_REQUIRED_FILES, DEFAULT_CRS

logger = get_logger(__name__)


class GTFSHandler:
    """Handler para carregar e validar GTFS.zip."""
    
    REQUIRED_FILES = GTFS_REQUIRED_FILES
    
    @staticmethod
    def validate_gtfs(file_bytes: bytes) -> tuple[bool, str]:
        """
        Valida se o arquivo GTFS contém os arquivos necessários.
        
        Args:
            file_bytes: Conteúdo do arquivo GTFS.zip em bytes
            
        Returns:
            Tupla (é_válido, mensagem_de_erro)
        """
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                files_in_zip = set(zf.namelist())
                
                missing_files = GTFSHandler.REQUIRED_FILES - files_in_zip
                
                if missing_files:
                    missing_str = ", ".join(sorted(missing_files))
                    return False, f"Arquivos GTFS faltando: {missing_str}"
                
                # Verificar se shapes.txt tem dados
                if "shapes.txt" in files_in_zip:
                    try:
                        with zf.open("shapes.txt") as f:
                            lines = f.readlines()
                            if len(lines) < 2:  # Header + pelo menos 1 linha
                                return False, "shapes.txt está vazio"
                    except Exception as e:
                        return False, f"Erro ao ler shapes.txt: {str(e)}"
                
                logger.info(f"GTFS validado com sucesso. Arquivos: {len(files_in_zip)}")
                return True, ""
                
        except zipfile.BadZipFile:
            return False, "Arquivo não é um ZIP válido"
        except Exception as e:
            return False, f"Erro na validação: {str(e)}"
    
    @staticmethod
    def load_gtfs(file_bytes: bytes, file_path: Optional[Path] = None) -> GTFSData:
        """
        Carrega os dados de GTFS.zip e retorna um GTFSData com shapes geoespacializados.
        
        Args:
            file_bytes: Conteúdo do arquivo GTFS.zip em bytes
            file_path: Caminho do arquivo original (opcional)
            
        Returns:
            GTFSData com shapes, routes e stops carregados
            
        Raises:
            ValueError: Se o arquivo não for válido ou não tiver shapes com geometria
            Exception: Qualquer erro durante o carregamento
        """
        logger.info("Iniciando carregamento de GTFS...")
        
        # Validar antes de carregar
        is_valid, error_msg = GTFSHandler.validate_gtfs(file_bytes)
        if not is_valid:
            raise ValueError(f"GTFS inválido: {error_msg}")
        
        tmp_path = None
        try:
            # Partridge requer um caminho de arquivo (não BytesIO), então salvamos
            # os bytes em um arquivo temporário antes de passar para a biblioteca
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
                tmp.write(file_bytes)
                tmp_path = tmp.name
            
            # Carregar feed GTFS com Partridge usando o caminho do arquivo temporário
            # Partridge carrega automaticamente as geometrias do shapes.txt
            feed = partridge.load_geo_feed(tmp_path)
            
            logger.info(f"Feed GTFS carregado. Shapes: {len(feed.shapes)}")
            
            # Extrair shapes para processamento (feed.shapes é read-only em algumas versões)
            shapes_gdf = feed.shapes.copy()
            
            # Garantir que CRS está definido (Partridge traz EPSG:4326)
            if shapes_gdf.crs is None:
                logger.warning("CRS não definido no shapes, assumindo EPSG:4326")
                shapes_gdf = shapes_gdf.set_crs(DEFAULT_CRS)
            else:
                # Normalizar CRS para evitar warnings de +init (comum no Partridge)
                current_crs = str(shapes_gdf.crs).lower()
                if "+init=epsg:4326" in current_crs or "epsg:4326" in current_crs:
                    shapes_gdf = shapes_gdf.set_crs("EPSG:4326", allow_override=True)
            
            # Garantir que a coluna de geometria é 'geometry'
            if shapes_gdf.geometry.name != 'geometry':
                logger.info(f"Renomeando coluna de geometria de '{shapes_gdf.geometry.name}' para 'geometry'")
                shapes_gdf = shapes_gdf.rename_geometry('geometry')
            
            logger.info(f"CRS do GTFS: {shapes_gdf.crs}")
            logger.info(f"Total de shapes: {len(shapes_gdf)}")
            
            return GTFSData(
                shapes=shapes_gdf,
                routes=feed.routes if hasattr(feed, 'routes') else None,
                trips=feed.trips if hasattr(feed, 'trips') else None,
                stops=feed.stops if hasattr(feed, 'stops') else None,
                file_path=file_path,
                crs=str(shapes_gdf.crs) if shapes_gdf.crs else DEFAULT_CRS
            )
            
        except Exception as e:
            logger.error(f"Erro ao carregar GTFS: {str(e)}", exc_info=True)
            raise
        finally:
            # Remover arquivo temporário
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)
