"""
Validadores para entrada de dados (GTFS, Shapefile).
"""
from typing import Tuple
from rua_a_rua_core.geo_processor.gtfs_handler import GTFSHandler
from rua_a_rua_core.geo_processor.shapefile_handler import ShapefileHandler
from rua_a_rua_core.utils.logger import get_logger

logger = get_logger(__name__)


class Validators:
    """Classe com validadores para input do usuário."""
    
    @staticmethod
    def validate_gtfs_upload(
        file_bytes: bytes,
        filename: str
    ) -> Tuple[bool, str]:
        """
        Valida upload de GTFS completo.
        
        Args:
            file_bytes: Conteúdo do arquivo em bytes
            filename: Nome do arquivo
            
        Returns:
            Tupla (é_válido, mensagem)
        """
        logger.info(f"Validando GTFS: {filename}")
        
        # Verificar extensão
        if not filename.lower().endswith('.zip'):
            return False, "❌ Arquivo GTFS deve ser um .zip"
        
        # Verificar tamanho
        size_mb = len(file_bytes) / (1024 * 1024)
        if size_mb > 500:
            return False, f"❌ Arquivo muito grande ({size_mb:.1f}MB). Máximo: 500MB"
        
        if size_mb < 0.01:
            return False, "❌ Arquivo vazio ou muito pequeno"
        
        # Validar conteúdo
        is_valid, error_msg = GTFSHandler.validate_gtfs(file_bytes)
        if not is_valid:
            return False, f"❌ {error_msg}"
        
        logger.info(f"GTFS validado com sucesso")
        return True, "✅ GTFS válido"
    
    @staticmethod
    def validate_shapefile_upload(
        file_bytes: bytes,
        filename: str
    ) -> Tuple[bool, str]:
        """
        Valida upload de Shapefile ZIP.
        
        Args:
            file_bytes: Conteúdo do arquivo em bytes
            filename: Nome do arquivo
            
        Returns:
            Tupla (é_válido, mensagem)
        """
        logger.info(f"Validando Shapefile ZIP: {filename}")
        
        # Verificar extensão
        if not filename.lower().endswith('.zip'):
            return False, "❌ Arquivo Shapefile deve ser um .zip"
        
        # Verificar tamanho
        size_mb = len(file_bytes) / (1024 * 1024)
        if size_mb > 500:
            return False, f"❌ Arquivo muito grande ({size_mb:.1f}MB). Máximo: 500MB"
        
        if size_mb < 0.001:
            return False, "❌ Arquivo vazio ou muito pequeno"
        
        # Listar shapefiles
        try:
            shapefiles = ShapefileHandler.list_shapefiles(file_bytes)
            if not shapefiles:
                return False, "❌ Nenhum shapefile (.shp) encontrado no ZIP"
            
            logger.info(f"Shapefiles encontrados: {shapefiles}")
            return True, f"✅ {len(shapefiles)} shapefile(s) encontrado(s): {', '.join(shapefiles)}"
            
        except Exception as e:
            return False, f"❌ Erro ao validar: {str(e)}"
    
    @staticmethod
    def validate_shapefile_selection(
        file_bytes: bytes,
        shapefile_name: str
    ) -> Tuple[bool, str]:
        """
        Valida um shapefile específico dentro do ZIP.
        
        Args:
            file_bytes: Conteúdo do arquivo ZIP em bytes
            shapefile_name: Nome do shapefile selecionado
            
        Returns:
            Tupla (é_válido, mensagem)
        """
        logger.info(f"Validando shapefile selecionado: {shapefile_name}")
        
        is_valid, error_msg = ShapefileHandler.validate_shapefile(file_bytes, shapefile_name)
        if not is_valid:
            return False, f"❌ {error_msg}"
        
        logger.info(f"Shapefile '{shapefile_name}' validado")
        return True, f"✅ Shapefile '{shapefile_name}' pronto para análise"
    
    @staticmethod
    def validate_inputs_ready(
        gtfs_uploaded: bool,
        shapefile_uploaded: bool,
        shapefile_selected: bool
    ) -> Tuple[bool, str]:
        """
        Verifica se todos os inputs necessários estão prontos para análise.
        
        Args:
            gtfs_uploaded: Se GTFS foi uploadado
            shapefile_uploaded: Se Shapefile ZIP foi uploadado
            shapefile_selected: Se um shapefile específico foi selecionado
            
        Returns:
            Tupla (pronto, mensagem)
        """
        messages = []
        
        if not gtfs_uploaded:
            messages.append("❌ GTFS não foi uploadado")
        
        if not shapefile_uploaded:
            messages.append("❌ Shapefile não foi uploadado")
        elif not shapefile_selected:
            messages.append("❌ Nenhum shapefile foi selecionado")
        
        if messages:
            return False, "\n".join(messages)
        
        return True, "✅ Todos os dados estão prontos para análise"
