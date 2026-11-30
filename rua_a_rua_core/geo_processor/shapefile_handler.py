"""
Handler para leitura e validação de shapefiles em ZIP.
"""
import io
import zipfile
import tempfile
from pathlib import Path
from typing import Optional, List
import geopandas as gpd
from rua_a_rua_core.utils.logger import get_logger
from rua_a_rua_core.models.data_models import ShapefileData
from rua_a_rua_core.config import SHAPEFILE_REQUIRED_EXTENSIONS, DEFAULT_CRS

logger = get_logger(__name__)


class ShapefileHandler:
    """Handler para carregar e validar shapefiles de dentro de um ZIP."""
    
    REQUIRED_EXTENSIONS = SHAPEFILE_REQUIRED_EXTENSIONS
    
    @staticmethod
    def list_shapefiles(file_bytes: bytes) -> List[str]:
        """
        Lista todos os shapefiles (.shp) encontrados no ZIP.
        
        Args:
            file_bytes: Conteúdo do arquivo ZIP em bytes
            
        Returns:
            Lista com nomes dos shapefiles encontrados (sem extensão)
            
        Raises:
            zipfile.BadZipFile: Se o arquivo não for um ZIP válido
        """
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                files = zf.namelist()
                shapefiles = set()
                
                for file in files:
                    if file.lower().endswith('.shp'):
                        # Extrair o nome base do arquivo
                        basename = Path(file).stem
                        shapefiles.add(basename)
                
                logger.info(f"Encontrados {len(shapefiles)} shapefiles no ZIP: {shapefiles}")
                return sorted(list(shapefiles))
                
        except zipfile.BadZipFile:
            logger.error("Arquivo não é um ZIP válido")
            raise ValueError("Arquivo não é um ZIP válido")
        except Exception as e:
            logger.error(f"Erro ao listar shapefiles: {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def validate_shapefile(file_bytes: bytes, shapefile_name: str) -> tuple[bool, str]:
        """
        Valida se um shapefile tem todos os arquivos necessários.
        
        Args:
            file_bytes: Conteúdo do arquivo ZIP em bytes
            shapefile_name: Nome do shapefile (sem extensão)
            
        Returns:
            Tupla (é_válido, mensagem_de_erro)
        """
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
                files_in_zip = [Path(f).name for f in zf.namelist()]
                
                # Procurar arquivos do shapefile (case-insensitive)
                found_extensions = set()
                for file in files_in_zip:
                    lower_file = file.lower()
                    for ext in ['.shp', '.shx', '.dbf', '.prj', '.cpg']:
                        if lower_file.startswith(shapefile_name.lower()) and lower_file.endswith(ext):
                            found_extensions.add(ext)
                
                # Verificar arquivos obrigatórios
                required = {'.shp', '.shx', '.dbf'}
                missing = required - found_extensions
                
                if missing:
                    missing_str = ", ".join(sorted(missing))
                    return False, f"Arquivos faltando para '{shapefile_name}': {missing_str}"
                
                logger.info(f"Shapefile '{shapefile_name}' validado com sucesso")
                return True, ""
                
        except zipfile.BadZipFile:
            return False, "Arquivo não é um ZIP válido"
        except Exception as e:
            return False, f"Erro na validação: {str(e)}"
    
    @staticmethod
    def load_shapefile(
        file_bytes: bytes,
        shapefile_name: str,
        file_path: Optional[Path] = None,
        street_column: Optional[str] = None
    ) -> ShapefileData:
        """
        Carrega um shapefile específico de dentro de um ZIP e retorna ShapefileData.
        
        Args:
            file_bytes: Conteúdo do arquivo ZIP em bytes
            shapefile_name: Nome do shapefile a carregar (sem extensão)
            file_path: Caminho do arquivo ZIP original (opcional)
            street_column: Nome da coluna que contém nomes de ruas (opcional)
            
        Returns:
            ShapefileData com GeoDataFrame carregado
            
        Raises:
            ValueError: Se o shapefile não for válido ou não puder ser lido
            Exception: Qualquer erro durante o carregamento
        """
        logger.info(f"Iniciando carregamento do shapefile '{shapefile_name}'...")
        
        # Validar antes de carregar
        is_valid, error_msg = ShapefileHandler.validate_shapefile(file_bytes, shapefile_name)
        if not is_valid:
            raise ValueError(f"Shapefile inválido: {error_msg}")
        
        try:
            # Extrair shapefile para pasta temporária
            with tempfile.TemporaryDirectory() as temp_dir:
                file_buffer = io.BytesIO(file_bytes)
                
                with zipfile.ZipFile(file_buffer) as zf:
                    # Encontrar o caminho exato do arquivo .shp
                    shp_path = None
                    file_stem = None
                    
                    for file in zf.namelist():
                        if file.lower().endswith('.shp') and \
                           Path(file).stem.lower() == shapefile_name.lower():
                            shp_path = file
                            file_stem = Path(file).stem
                            break
                    
                    if not shp_path:
                        raise ValueError(f"Arquivo .shp para '{shapefile_name}' não encontrado no ZIP")
                    
                    # Extrair todos os arquivos do shapefile para pasta temporária
                    for file in zf.namelist():
                        if Path(file).stem == file_stem:
                            zf.extract(file, temp_dir)
                    
                    # Ler shapefile da pasta temporária
                    shp_full_path = Path(temp_dir) / shp_path
                    gdf = gpd.read_file(shp_full_path)
                
                logger.info(f"Shapefile carregado: {len(gdf)} features")
                logger.info(f"CRS: {gdf.crs}, Colunas: {list(gdf.columns)}")
                
                # Garantir que CRS está definido
                if gdf.crs is None:
                    logger.warning(f"CRS não definido no shapefile, assumindo {DEFAULT_CRS}")
                    gdf = gdf.set_crs(DEFAULT_CRS)
                
                # Detectar coluna de nomes de ruas se não foi especificada
                if street_column is None:
                    street_column = ShapefileHandler._find_street_column(gdf)
                
                return ShapefileData(
                    geodataframe=gdf,
                    name=shapefile_name,
                    file_path=file_path,
                    crs=str(gdf.crs) if gdf.crs else DEFAULT_CRS,
                    street_column=street_column
                )
            
        except Exception as e:
            logger.error(f"Erro ao carregar shapefile '{shapefile_name}': {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def _find_street_column(gdf: gpd.GeoDataFrame) -> Optional[str]:
        """
        Tenta encontrar a coluna com nomes de ruas procurando por padrões de nomes.
        
        Args:
            gdf: GeoDataFrame para procurar
            
        Returns:
            Nome da coluna encontrada ou None
        """
        from rua_a_rua_core.config import SHAPEFILE_COLUMN_NAMES
        
        columns_lower = {c.lower(): c for c in gdf.columns}
        
        for pattern in SHAPEFILE_COLUMN_NAMES:
            if pattern.lower() in columns_lower:
                col = columns_lower[pattern.lower()]
                logger.info(f"Coluna de ruas detectada: '{col}'")
                return col
        
        logger.warning(f"Nenhuma coluna de ruas detectada. Colunas disponíveis: {list(gdf.columns)}")
        return None
