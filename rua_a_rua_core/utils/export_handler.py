"""
Handler para exportar resultados em CSV e GeoJSON.
"""
import io
from pathlib import Path
from typing import Optional, Dict, List
import geopandas as gpd
import pandas as pd
from shapely.geometry.base import BaseGeometry
from rua_a_rua_core.models.data_models import SpatialJoinResult
from rua_a_rua_core.utils.logger import get_logger

logger = get_logger(__name__)


class ExportHandler:
    """Handler para exportação de resultados."""
    
    @staticmethod
    def export_streets_csv(
        streets_by_route: Dict[str, List[str]],
        separator: str = ";",
        include_line_count: bool = True
    ) -> bytes:
        """
        Exporta lista de ruas por rota em CSV.
        
        Formato:
        route_id;streets;street_count (opcional)
        route_1;rua1;rua2;rua3;3
        
        Args:
            streets_by_route: Dicionário {route_id: "rua1;rua2;..."}
            separator: Separador de ruas (default: ";")
            include_line_count: Se deve incluir contagem de ruas
            
        Returns:
            Conteúdo CSV em bytes
        """
        logger.info(f"Exportando CSV: {len(streets_by_route)} rotas")
        
        try:
            rows = []
            
            for route_id, streets_str in sorted(streets_by_route.items()):
                if streets_str:
                    streets_list = streets_str.split(separator)
                    street_count = len(streets_list)
                    
                    row = {
                        'route_id': route_id,
                        'streets': streets_str,
                    }
                    
                    if include_line_count:
                        row['street_count'] = street_count
                    
                    rows.append(row)
            
            # Criar DataFrame
            df = pd.DataFrame(rows)
            
            # Converter para CSV
            csv_buffer = io.StringIO()
            df.to_csv(csv_buffer, index=False, sep=',', encoding='utf-8')
            csv_bytes = csv_buffer.getvalue().encode('utf-8')
            
            logger.info(f"CSV exportado: {len(rows)} rotas")
            return csv_bytes
            
        except Exception as e:
            logger.error(f"Erro ao exportar CSV: {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def export_result_csv(
        result: SpatialJoinResult
    ) -> bytes:
        """
        Exporta resultado completo da análise em CSV.
        
        Args:
            result: SpatialJoinResult da análise
            
        Returns:
            Conteúdo CSV em bytes
        """
        logger.info("Exportando resultado completo em CSV")
        
        try:
            # Usar streets_by_route como base
            csv_bytes = ExportHandler.export_streets_csv(
                result.streets_by_route,
                include_line_count=True
            )
            
            return csv_bytes
            
        except Exception as e:
            logger.error(f"Erro ao exportar resultado CSV: {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def export_geojson(
        intersection_gdf: gpd.GeoDataFrame,
        include_streets: bool = True,
        streets_by_route: Optional[Dict[str, str]] = None
    ) -> bytes:
        """
        Exporta intersecções em GeoJSON.
        
        Args:
            intersection_gdf: GeoDataFrame com intersecções
            include_streets: Se deve incluir coluna de ruas
            streets_by_route: Dicionário de ruas por rota (para adicionar propriedades)
            
        Returns:
            Conteúdo GeoJSON em bytes
        """
        logger.info(f"Exportando GeoJSON: {len(intersection_gdf)} features")
        
        try:
            if intersection_gdf.empty:
                logger.warning("GeoDataFrame vazio, criando GeoJSON vazio")
                empty_geojson = {
                    "type": "FeatureCollection",
                    "features": []
                }
                import json
                return json.dumps(empty_geojson, ensure_ascii=False).encode('utf-8')
            
            # Copiar GeoDataFrame para não modificar original
            gdf = intersection_gdf.copy()
            
            # Adicionar ruas como propriedade se fornecido
            if include_streets and streets_by_route:
                # Priorizar coluna 'label' se existir (conterá metadados de rota/sentido)
                if 'label' in gdf.columns:
                    gdf['streets'] = gdf['label'].map(streets_by_route).fillna('')
                elif 'shape_id' in gdf.columns:
                    gdf['streets'] = gdf['shape_id'].map(streets_by_route).fillna('')
                elif 'id' in gdf.columns:
                    gdf['streets'] = gdf['id'].map(streets_by_route).fillna('')
            
            # Garantir que todas as propriedades sejam serializáveis em JSON
            # Colunas de geometria extras (como 'shapefile_geometry') causam erro no to_json()
            # pois ele as trata como propriedades comuns
            active_geom_name = gdf.geometry.name
            
            # Identificar colunas que são do tipo 'geometry' (ou que contêm objetos shapely)
            to_drop = []
            for col in gdf.columns:
                if col == active_geom_name:
                    continue
                
                try:
                    # Verificar se é uma coluna de geometria (dtype ou conteúdo)
                    if isinstance(gdf[col].dtype, gpd.array.GeometryDtype):
                        to_drop.append(col)
                    elif gdf[col].dtype == 'object':
                        # Verificar se há objetos shapely na coluna
                        # Usamos uma abordagem mais agressiva para evitar erros de serialização
                        # (Aplicado também a colunas que podem conter LineStrings remanescentes)
                        any_geom = gdf[col].apply(lambda x: isinstance(x, BaseGeometry)).any()
                        if any_geom:
                            to_drop.append(col)
                except:
                    pass
            
            if to_drop:
                logger.info(f"Removendo colunas de geometria extras para GeoJSON: {to_drop}")
                gdf = gdf.drop(columns=to_drop)

            # Converter para GeoJSON
            geojson = gdf.to_json()
            geojson_bytes = geojson.encode('utf-8')
            
            logger.info(f"GeoJSON exportado com {len(gdf)} features")
            return geojson_bytes
            
        except Exception as e:
            logger.error(f"Erro ao exportar GeoJSON: {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def export_summary_txt(
        result: SpatialJoinResult,
        gtfs_filename: Optional[str] = None,
        shapefile_name: Optional[str] = None
    ) -> bytes:
        """
        Exporta resumo da análise em TXT simples.
        
        Args:
            result: SpatialJoinResult da análise
            gtfs_filename: Nome do arquivo GTFS original
            shapefile_name: Nome do shapefile analisado
            
        Returns:
            Conteúdo TXT em bytes
        """
        logger.info("Exportando resumo em TXT")
        
        try:
            lines = [
                "=" * 60,
                "RESUMO DA ANÁLISE - CRUZAMENTO GTFS + SHAPEFILE",
                "=" * 60,
                "",
            ]
            
            if gtfs_filename:
                lines.append(f"Arquivo GTFS: {gtfs_filename}")
            if shapefile_name:
                lines.append(f"Shapefile: {shapefile_name}")
            
            lines.extend([
                "",
                "ESTATÍSTICAS:",
                f"  Total de ruas encontradas: {result.total_streets}",
                f"  Total de rotas analisadas: {result.routes_count}",
                f"  Total de intersecções: {result.total_intersections}",
                f"  Tempo de processamento: {result.processing_time_seconds:.2f}s",
                "",
                "RUAS POR ROTA:",
                "-" * 60,
            ])
            
            for route_id, streets in sorted(result.streets_by_route.items()):
                if streets:
                    lines.append(f"{route_id}: {streets}")
            
            lines.extend([
                "",
                "=" * 60,
                "Gerado automaticamente por Rua a Rua",
                "=" * 60,
            ])
            
            txt_content = "\n".join(lines)
            txt_bytes = txt_content.encode('utf-8')
            
            logger.info("Resumo TXT exportado")
            return txt_bytes
            
        except Exception as e:
            logger.error(f"Erro ao exportar resumo TXT: {str(e)}", exc_info=True)
            raise
