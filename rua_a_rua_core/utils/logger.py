"""
Logger customizado para a aplicação.
"""
import logging
import sys
from pathlib import Path
from rua_a_rua_core.config import LOG_LEVEL, LOG_FORMAT, LOG_FILE


def get_logger(name: str) -> logging.Logger:
    """
    Obtém um logger customizado com handlers para console e arquivo.
    
    Args:
        name: Nome do logger (tipicamente __name__)
        
    Returns:
        Logger configurado.
    """
    logger = logging.getLogger(name)
    
    # Evitar adicionar handlers múltiplas vezes
    if logger.handlers:
        return logger
    
    logger.setLevel(LOG_LEVEL)
    
    # Formatter
    formatter = logging.Formatter(LOG_FORMAT)
    
    # Handler para console
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(LOG_LEVEL)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    # Handler para arquivo
    try:
        file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        file_handler.setLevel(LOG_LEVEL)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except Exception as e:
        logger.warning(f"Não foi possível criar handler de arquivo: {e}")
    
    return logger
