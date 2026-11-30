"""
Data models with type hints for core data structures.
"""
from dataclasses import dataclass
from typing import Optional
import pandas as pd
import geopandas as gpd
from pathlib import Path


@dataclass
class GTFSData:
    """Representa dados carregados de um arquivo GTFS.zip."""
    
    shapes: gpd.GeoDataFrame
    """GeoDataFrame com as linhas de transporte (shapes)."""
    
    routes: Optional[gpd.GeoDataFrame] = None
    """GeoDataFrame com informações das rotas (opcional)."""
    
    stops: Optional[gpd.GeoDataFrame] = None
    """GeoDataFrame com informações dos pontos de parada (opcional)."""
    
    file_path: Optional[Path] = None
    """Caminho do arquivo GTFS.zip original."""
    
    trips: Optional["pd.DataFrame"] = None
    """DataFrame com informações das viagens (trips.txt)."""
    
    crs: Optional[str] = None
    """Sistema de Coordenadas (EPSG code)."""
    
    def __post_init__(self):
        """Validação após inicialização."""
        if not isinstance(self.shapes, gpd.GeoDataFrame):
            raise TypeError("shapes deve ser um GeoDataFrame")
        if self.shapes.empty:
            raise ValueError("GeoDataFrame de shapes não pode estar vazio")


@dataclass
class ShapefileData:
    """Representa dados carregados de um shapefile."""
    
    geodataframe: gpd.GeoDataFrame
    """GeoDataFrame com os dados do shapefile."""
    
    name: str
    """Nome do shapefile (ex: 'ruas', 'logradouros')."""
    
    file_path: Optional[Path] = None
    """Caminho do arquivo .shp original."""
    
    crs: Optional[str] = None
    """Sistema de Coordenadas (EPSG code)."""
    
    street_column: Optional[str] = None
    """Nome da coluna que contém nomes das ruas."""
    
    def __post_init__(self):
        """Validação após inicialização."""
        if not isinstance(self.geodataframe, gpd.GeoDataFrame):
            raise TypeError("geodataframe deve ser um GeoDataFrame")
        if self.geodataframe.empty:
            raise ValueError("GeoDataFrame não pode estar vazio")


@dataclass
class SpatialJoinResult:
    """Resultado do cruzamento espacial entre GTFS e Shapefile."""
    
    intersection_gdf: gpd.GeoDataFrame
    """GeoDataFrame com intersecções encontradas."""
    
    streets_by_route: dict
    """Dicionário: {route_id: [lista de nomes de ruas]}."""
    
    total_streets: int
    """Total de ruas únicas encontradas."""
    
    total_intersections: int
    """Total de intersecções encontradas."""
    
    routes_count: int
    """Total de rotas processadas."""
    
    processing_time_seconds: Optional[float] = None
    """Tempo de processamento em segundos."""
    
    def __post_init__(self):
        """Validação após inicialização."""
        if not isinstance(self.intersection_gdf, gpd.GeoDataFrame):
            raise TypeError("intersection_gdf deve ser um GeoDataFrame")
        if not isinstance(self.streets_by_route, dict):
            raise TypeError("streets_by_route deve ser um dicionário")
