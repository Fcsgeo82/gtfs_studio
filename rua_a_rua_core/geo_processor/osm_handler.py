"""
Handler para baixar e processar dados do OpenStreetMap (OSM).
"""
import osmnx as ox
import geopandas as gpd
import pandas as pd
import zipfile
import io
import tempfile
from pathlib import Path
from typing import Optional, Tuple
from rua_a_rua_core.utils.logger import get_logger
from rua_a_rua_core.models.data_models import ShapefileData
from rua_a_rua_core.config import DEFAULT_CRS, STANDARD_CRS_FOR_OPS

logger = get_logger(__name__)

class OSMHandler:
    """Handler para interagir com a API do OpenStreetMap via OSMnx."""

    @staticmethod
    def download_streets(place_name: str) -> gpd.GeoDataFrame:
        """
        Baixa a rede de ruas de um local específico do OSM.
        
        Args:
            place_name: Nome do local (ex: "Ipanema, Rio de Janeiro")
            
        Returns:
            GeoDataFrame com as ruas e nomes
        """
        logger.info(f"Baixando dados OSM para: {place_name}...")
        try:
            # Configurações do OSMnx para filtrar apenas o que importa (vias)
            # 'drive' pega ruas trafegáveis
            graph = ox.graph_from_place(place_name, network_type='drive', simplify=True)
            
            # Converter grafo para GeoDataFrame de arestas (edges)
            gdf = ox.graph_to_gdfs(graph, nodes=False, edges=True)
            
            if gdf.empty:
                raise ValueError(f"Nenhum dado de logradouro encontrado para '{place_name}'")

            # Filtrar e Limpar o GDF
            # 1. Garantir que temos a coluna 'name'
            if 'name' not in gdf.columns:
                # Tentar encontrar colunas similares ou criar vazia
                logger.warning("Coluna 'name' não encontrada no OSM. Tentando colunas alternativas.")
                name_cols = [c for c in gdf.columns if 'name' in c.lower()]
                if name_cols:
                    gdf['name'] = gdf[name_cols[0]]
                else:
                    gdf['name'] = "Rua sem Nome"

            # 2. Remover geometrias vazias ou nulas
            gdf = gdf[gdf.geometry.notna()]
            
            # 3. Remover colunas complexas (listas) que quebram o Shapefile
            # OSMnx costuma retornar listas em 'osmid', 'name', 'highway', etc.
            for col in gdf.columns:
                if col != 'geometry':
                    gdf[col] = gdf[col].apply(lambda x: str(x[0]) if isinstance(x, list) else str(x) if pd.notna(x) else "")

            # 4. Resetar índice para evitar chaves duplas (u, v, key) do OSMnx
            gdf = gdf.reset_index(drop=True)
            
            # 5. Garantir CRS padrão
            if gdf.crs is None:
                gdf.set_crs(DEFAULT_CRS, inplace=True)
            
            logger.info(f"OSM: {len(gdf)} trechos de logradouros baixados.")
            return gdf

        except Exception as e:
            logger.error(f"Erro no download do OSM: {str(e)}")
            raise

    @staticmethod
    def create_shapefile_zip(gdf: gpd.GeoDataFrame, name: str) -> bytes:
        """
        Converte o GeoDataFrame em um arquivo Shapefile ZIP (em memória).
        """
        buf = io.BytesIO()
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            shp_name = f"{name}.shp"
            shp_path = tmp_path / shp_name
            
            # Shapefiles têm limite de 10 caracteres nas colunas, o Geopandas trata isso
            gdf.to_file(shp_path)
            
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for file in tmp_path.glob(f"{name}.*"):
                    zf.write(file, arcname=file.name)
        
        return buf.getvalue()

    @staticmethod
    def create_geojson_bytes(gdf: gpd.GeoDataFrame) -> bytes:
        """Converte o GeoDataFrame em GeoJSON (em memória)."""
        return gdf.to_json().encode("utf-8")

    @staticmethod
    def process_osm_to_data(
        place_name: str,
        output_format: str = "Shapefile (ZIP)"
    ) -> Tuple[ShapefileData, bytes]:
        """
        Fluxo completo: baixa, limpa e prepara o objeto ShapefileData.
        """
        # 1. Baixar
        gdf = OSMHandler.download_streets(place_name)
        
        # 2. Preparar metadados
        sanitized_name = place_name.replace(",", "").replace(" ", "_").lower()[:20]
        
        # 3. Gerar arquivo apenas no formato solicitado
        if output_format == "GeoJSON":
            export_bytes = OSMHandler.create_geojson_bytes(gdf)
            ext = "geojson"
        else:
            export_bytes = OSMHandler.create_shapefile_zip(gdf, sanitized_name)
            ext = "zip"
        
        # 4. Retornar dados para injeção direta na análise
        gdf_metric = gdf.to_crs(STANDARD_CRS_FOR_OPS)
        
        data = ShapefileData(
            geodataframe=gdf_metric,
            name=f"OSM_{place_name}",
            file_path=Path(f"{sanitized_name}.{ext}"),
            crs=str(gdf_metric.crs),
            street_column="name"
        )
        
        return data, export_bytes
