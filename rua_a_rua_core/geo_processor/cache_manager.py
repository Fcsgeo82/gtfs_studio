"""
Gerenciador de cache para Streamlit usando session state.
"""
from typing import Any, Optional, Callable
import streamlit as st
from functools import wraps
from rua_a_rua_core.utils.logger import get_logger

logger = get_logger(__name__)


class CacheManager:
    """Gerencia cache usando Streamlit session_state."""
    
    # Chaves de cache constantes
    GTFS_DATA_KEY = "gtfs_data"
    SHAPEFILE_DATA_KEY = "shapefile_data"
    INTERSECTION_RESULT_KEY = "intersection_result"
    UPLOAD_GTFS_KEY = "uploaded_gtfs_file"
    UPLOAD_SHAPEFILE_KEY = "uploaded_shapefile_file"
    SELECTED_SHAPEFILE_KEY = "selected_shapefile_name"
    
    @staticmethod
    def init_session_state() -> None:
        """Inicializa as chaves do session_state se não existirem."""
        keys = [
            CacheManager.GTFS_DATA_KEY,
            CacheManager.SHAPEFILE_DATA_KEY,
            CacheManager.INTERSECTION_RESULT_KEY,
            CacheManager.UPLOAD_GTFS_KEY,
            CacheManager.UPLOAD_SHAPEFILE_KEY,
            CacheManager.SELECTED_SHAPEFILE_KEY,
        ]
        
        for key in keys:
            if key not in st.session_state:
                st.session_state[key] = None
                logger.debug(f"Chave {key} inicializada em session_state")
    
    @staticmethod
    def get(key: str) -> Any:
        """
        Obtém um valor do cache.
        
        Args:
            key: Chave do cache
            
        Returns:
            Valor armazenado ou None
        """
        if key not in st.session_state:
            return None
        return st.session_state[key]
    
    @staticmethod
    def set(key: str, value: Any) -> None:
        """
        Armazena um valor no cache.
        
        Args:
            key: Chave do cache
            value: Valor a armazenar
        """
        st.session_state[key] = value
        logger.debug(f"Valor armazenado em {key}: {type(value).__name__}")
    
    @staticmethod
    def clear(key: str) -> None:
        """
        Limpa uma chave do cache.
        
        Args:
            key: Chave a limpar
        """
        if key in st.session_state:
            del st.session_state[key]
            logger.debug(f"Chave {key} removida do cache")
    
    @staticmethod
    def clear_all() -> None:
        """Limpa todo o session_state."""
        st.session_state.clear()
        logger.info("Session state completamente limpo")
    
    @staticmethod
    def clear_analysis_results() -> None:
        """Limpa apenas os resultados de análise (mantém uploads)."""
        keys_to_clear = [
            CacheManager.INTERSECTION_RESULT_KEY,
        ]
        for key in keys_to_clear:
            CacheManager.clear(key)
        logger.info("Resultados de análise foram limpos")
    
    @staticmethod
    def clear_on_new_input() -> None:
        """Limpa resultados anteriores quando novo input é fornecido."""
        CacheManager.clear_analysis_results()
    
    @staticmethod
    def has_gtfs_data() -> bool:
        """Verifica se há dados GTFS em cache."""
        return CacheManager.get(CacheManager.GTFS_DATA_KEY) is not None
    
    @staticmethod
    def has_shapefile_data() -> bool:
        """Verifica se há dados Shapefile em cache."""
        return CacheManager.get(CacheManager.SHAPEFILE_DATA_KEY) is not None
    
    @staticmethod
    def has_intersection_result() -> bool:
        """Verifica se há resultado de intersecção em cache."""
        return CacheManager.get(CacheManager.INTERSECTION_RESULT_KEY) is not None
    
    @staticmethod
    def get_cache_summary() -> dict:
        """
        Retorna um resumo do cache.
        
        Returns:
            Dicionário com informações das chaves armazenadas
        """
        summary = {
            "gtfs_loaded": CacheManager.has_gtfs_data(),
            "shapefile_loaded": CacheManager.has_shapefile_data(),
            "analysis_done": CacheManager.has_intersection_result(),
        }
        
        gtfs_data = CacheManager.get(CacheManager.GTFS_DATA_KEY)
        if gtfs_data:
            summary["gtfs_shapes_count"] = len(gtfs_data.shapes)
        
        shapefile_data = CacheManager.get(CacheManager.SHAPEFILE_DATA_KEY)
        if shapefile_data:
            summary["shapefile_features_count"] = len(shapefile_data.geodataframe)
        
        return summary


def cached_operation(
    cache_key: str,
    invalidate_on: Optional[list] = None
) -> Callable:
    """
    Decorator para cachear resultados de operações.
    
    Args:
        cache_key: Chave onde armazenar o resultado
        invalidate_on: Lista de chaves que, se mudarem, invalidam este cache
        
    Exemplo:
        @cached_operation("my_result", invalidate_on=["gtfs_data", "shapefile_data"])
        def expensive_operation(gtfs, shapefile):
            return result
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Verificar se deve invalidar
            if invalidate_on:
                for key in invalidate_on:
                    if key not in st.session_state:
                        # Se uma chave de invalidação não existe, reseta o cache
                        CacheManager.clear(cache_key)
                        break
            
            # Retornar do cache se existir
            cached_result = CacheManager.get(cache_key)
            if cached_result is not None:
                logger.debug(f"Usando resultado em cache para {cache_key}")
                return cached_result
            
            # Executar função
            logger.debug(f"Executando operação (cache miss): {func.__name__}")
            result = func(*args, **kwargs)
            
            # Armazenar em cache
            CacheManager.set(cache_key, result)
            return result
        
        return wrapper
    return decorator
