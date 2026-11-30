"""
Configurações globais da aplicação.
"""
import os
from pathlib import Path

# Diretórios
PROJECT_ROOT = Path(__file__).parent.absolute()
DATA_DIR = PROJECT_ROOT / "data"
SAMPLE_DATA_DIR = DATA_DIR / "samples"
CACHE_DIR = PROJECT_ROOT / ".cache"

# Criar diretórios se não existirem
CACHE_DIR.mkdir(exist_ok=True)
DATA_DIR.mkdir(exist_ok=True)
SAMPLE_DATA_DIR.mkdir(exist_ok=True)

# Configurações de Coordenadas (CRS)
DEFAULT_CRS = "EPSG:4326"  # WGS84 - padrão para Brasil
UTM_ZONE = "EPSG:31983"    # UTM Zona 23S - Abrange SP e Rio
STANDARD_CRS_FOR_OPS = "EPSG:31983"  # CRS métrico para cálculos de distância e buffer

# Configurações de GTFS
GTFS_REQUIRED_FILES = {
    "shapes.txt",
    "routes.txt",
    "trips.txt",
}

# Configurações de Shapefile
SHAPEFILE_REQUIRED_EXTENSIONS = {".shp", ".shx", ".dbf"}
SHAPEFILE_COLUMN_NAMES = [
    # IPP / GeoRio / SMTR (Rio de Janeiro)
    "nomelog", "nomelogr", "logradouro", "logr", "nom_log", "nm_logr",
    "nm_logradouro", "des_logradouro", "tx_logradouro",
    # IBGE
    "nm_via", "nome_via", "tipo_logr", "descricao",
    # Outros padrões brasileiros
    "nomenclatura", "rua", "via", "endereco", "end", "completo",
    # Internacionais extras
    "strada", "street", "streetname", "street_name",
]

# Configurações de Performance
SPATIAL_INDEX_BUFFER = 0.01  # Buffer em graus para indexação espacial rápida
CHUNK_SIZE = 1000  # Tamanho de chunks para processamento de dados grandes
MAX_MEMORY_MB = 2048  # Limite de memória recomendado em MB

# Configurações de Logging
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
LOG_FILE = PROJECT_ROOT / "app.log"

# Configurações Streamlit
STREAMLIT_CONFIG = {
    "page_title": "Rua a Rua - GTFS + Shapefile Analyzer",
    "page_icon": "🗺️",
    "layout": "wide",
}

# Limites de Upload
MAX_UPLOAD_SIZE_MB = 500  # Corresponde ao streamlit maxUploadSize
