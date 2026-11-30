"""
Operações geoespaciais otimizadas para cruzamento de GTFS e shapefiles.
"""
import time
from typing import Dict, List, Optional, Tuple, Set
import numpy as np
import pandas as pd
import geopandas as gpd
import shapely
from shapely.geometry import base
from rtree import index
from rua_a_rua_core.utils.logger import get_logger
from rua_a_rua_core.models.data_models import GTFSData, ShapefileData, SpatialJoinResult
from rua_a_rua_core.config import STANDARD_CRS_FOR_OPS, CHUNK_SIZE, DEFAULT_CRS

logger = get_logger(__name__)


class SpatialOps:
    """Classe com operações geoespaciais otimizadas."""
    
    @staticmethod
    def normalize_crs(
        gtfs_data: GTFSData,
        shapefile_data: ShapefileData,
        target_crs: Optional[str] = None
    ) -> Tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
        """
        Normaliza o CRS de ambos os GeoDataFrames para o mesmo sistema.
        
        Args:
            gtfs_data: Dados GTFS carregados
            shapefile_data: Dados Shapefile carregados
            target_crs: CRS alvo (default: STANDARD_CRS_FOR_OPS)
            
        Returns:
            Tupla (shapes_gtfs_reproj, shapefile_reproj)
            
        Raises:
            ValueError: Se falhár na reprojeção
        """
        if target_crs is None:
            target_crs = STANDARD_CRS_FOR_OPS
        
        logger.info(f"Normalizando CRS para {target_crs}...")
        
        try:
            # Reprojetar shapes GTFS se necessário
            shapes_gdf = gtfs_data.shapes.copy()
            if shapes_gdf.crs != target_crs:
                logger.info(f"Reprojetando shapes GTFS de {shapes_gdf.crs} para {target_crs}")
                shapes_gdf = shapes_gdf.to_crs(target_crs)
            
            # Reprojetar shapefile se necessário
            shapefile_gdf = shapefile_data.geodataframe.copy()
            if shapefile_gdf.crs != target_crs:
                logger.info(f"Reprojetando shapefile de {shapefile_gdf.crs} para {target_crs}")
                shapefile_gdf = shapefile_gdf.to_crs(target_crs)
            
            logger.info(f"CRS normalizado com sucesso para {target_crs}")
            return shapes_gdf, shapefile_gdf
            
        except Exception as e:
            logger.error(f"Erro ao normalizar CRS: {str(e)}", exc_info=True)
            raise ValueError(f"Falha na normalização de CRS: {str(e)}")
    
    @staticmethod
    def build_spatial_index(gdf: gpd.GeoDataFrame) -> index.Index:
        """
        Constrói um índice espacial Rtree para o GeoDataFrame.
        
        Args:
            gdf: GeoDataFrame com geometrias válidas
            
        Returns:
            Índice Rtree construído
        """
        logger.info(f"Construindo índice espacial para {len(gdf)} features...")
        
        try:
            idx = index.Index()
            
            for i, geometry in enumerate(gdf.geometry):
                if geometry and not geometry.is_empty:
                    bounds = geometry.bounds
                    idx.insert(i, bounds)
                else:
                    logger.debug(f"Feature {i} com geometria inválida ou vazia, pulando")
            
            logger.info(f"Índice espacial construído com {i + 1} features")
            return idx
            
        except Exception as e:
            logger.error(f"Erro ao construir índice: {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def spatial_join_optimized(
        shapes_gdf: gpd.GeoDataFrame,
        shapefile_gdf: gpd.GeoDataFrame,
        chunk_size: Optional[int] = None,
        progress_callback: Optional[callable] = None,
        min_overlap_meters: float = 15.0,
        tolerance_meters: float = 5.0,
        search_radius_meters: float = 100.0
    ) -> gpd.GeoDataFrame:
        """
        Realiza spatial join otimizado usando Rtree para filtrar candidatos.
        
        Fluxo:
        1. Constrói índice Rtree dos shapefiles
        2. Para cada shape GTFS:
           - Encontra candidatos usando Rtree (bbox intersection)
           - Testa intersection real com Shapely
           - Agrega resultados
        
        Args:
            shapes_gdf: GeoDataFrame com shapes GTFS (com mesma projeção)
            shapefile_gdf: GeoDataFrame com shapefiles/ruas (com mesma projeção)
            chunk_size: Tamanho de chunk pa processamento (default via config)
            progress_callback: Função para reportar progresso (ex: st.progress)
            
        Returns:
            GeoDataFrame com as intersecções encontradas
        """
        if chunk_size is None:
            chunk_size = CHUNK_SIZE
        
        logger.info(f"Iniciando spatial join otimizado: {len(shapes_gdf)} shapes vs {len(shapefile_gdf)} features")
        
        try:
            start_time = time.time()
            
            # Validar geometrias
            shapes_gdf = shapes_gdf[~shapes_gdf.geometry.is_empty].copy()
            shapefile_gdf = shapefile_gdf[~shapefile_gdf.geometry.is_empty].copy()
            
            if shapes_gdf.empty or shapefile_gdf.empty:
                raise ValueError("GeoDataFrames com geometrias inválidas")
            
            # --- OTIMIZAÇÃO: Filtro Espacial Prévio ---
            # Filtrar o shapefile para conter apenas o que está no entorno do GTFS
            total_bounds = shapes_gdf.total_bounds
            buffer = float(search_radius_meters)
            bbox_filter = (
                total_bounds[0] - buffer, total_bounds[1] - buffer,
                total_bounds[2] + buffer, total_bounds[3] + buffer
            )
            
            logger.info(f"Aplicando filtro espacial no shapefile: {bbox_filter}")
            # Usar o índice espacial nativo do GeoPandas se disponível para o filtro inicial
            if shapefile_gdf.sindex:
                possible_matches_index = list(shapefile_gdf.sindex.intersection(bbox_filter))
                shapefile_gdf = shapefile_gdf.iloc[possible_matches_index].copy()
            else:
                shapefile_gdf = shapefile_gdf.cx[bbox_filter[0]:bbox_filter[2], bbox_filter[1]:bbox_filter[3]].copy()
            
            logger.info(f"Shapefile filtrado: {len(shapefile_gdf)} features próximas aos shapes")
            
            if shapefile_gdf.empty:
                logger.warning("Nenhum logradouro encontrado próximo aos shapes! Verifique o CRS.")
                return gpd.GeoDataFrame(
                    columns=list(shapes_gdf.columns) + ['shapefile_geometry', 'shapefile_index'],
                    geometry='geometry',
                    crs=shapes_gdf.crs
                )

            if progress_callback:
                progress_callback(0.2)

            # Preparar shapes com buffer vetorizado mantendo a geometria original para project()
            buffered_shapes = shapes_gdf.copy()
            buffered_shapes['_orig_shape_geom'] = shapes_gdf.geometry
            buffered_shapes['geometry'] = shapes_gdf.geometry.buffer(tolerance_meters)

            # Preparar shapefile com prefixo para evitar colisão de colunas no sjoin
            shapefile_prefixed = gpd.GeoDataFrame(
                {
                    'shapefile_index': shapefile_gdf.index,
                    'shapefile_geometry': shapefile_gdf.geometry,
                    **{
                        f'shapefile_{col}': shapefile_gdf[col]
                        for col in shapefile_gdf.columns
                        if col != shapefile_gdf.geometry.name
                    },
                },
                geometry=shapefile_gdf.geometry,
                crs=shapefile_gdf.crs,
            )

            # Spatial join vetorizado via STRtree nativo (C/GEOS)
            joined = gpd.sjoin(buffered_shapes, shapefile_prefixed, how="inner", predicate="intersects")

            if progress_callback:
                progress_callback(0.6)

            if joined.empty:
                if progress_callback:
                    progress_callback(1.0)
                return gpd.GeoDataFrame(
                    columns=list(shapes_gdf.columns) + ['shapefile_geometry', 'shapefile_index'],
                    geometry='geometry',
                    crs=shapes_gdf.crs
                )

            # Interseção e comprimento de sobreposição vetorizados (Shapely 2.x)
            intersections = shapely.intersection(
                joined.geometry.values,
                joined['shapefile_geometry'].values
            )
            overlap_lengths = shapely.length(intersections)

            valid_mask = (~shapely.is_empty(intersections)) & (overlap_lengths >= min_overlap_meters)

            if not np.any(valid_mask):
                if progress_callback:
                    progress_callback(1.0)
                return gpd.GeoDataFrame(
                    columns=list(shapes_gdf.columns) + ['shapefile_geometry', 'shapefile_index'],
                    geometry='geometry',
                    crs=shapes_gdf.crs
                )

            joined = joined.loc[valid_mask].copy()
            valid_intersections = intersections[valid_mask]
            valid_overlaps = overlap_lengths[valid_mask]

            # Distância linear vetorizada ao longo do shape original para ordenação
            proj_points = shapely.point_on_surface(valid_intersections)
            linear_dists = shapely.line_locate_point(
                joined['_orig_shape_geom'].values,
                proj_points
            )

            joined['geometry'] = joined['_orig_shape_geom']
            joined['linear_dist'] = linear_dists
            joined['overlap_length'] = valid_overlaps
            joined = joined.drop(columns=['_orig_shape_geom', 'index_right'], errors='ignore')

            if progress_callback:
                progress_callback(1.0)

            intersection_gdf = gpd.GeoDataFrame(
                joined,
                geometry='geometry',
                crs=shapes_gdf.crs
            )
            
            elapsed_time = time.time() - start_time
            logger.info(f"Spatial join concluído em {elapsed_time:.2f}s. "
                       f"{len(intersection_gdf)} intersecções encontradas")
            
            return intersection_gdf
            
        except Exception as e:
            logger.error(f"Erro no spatial join: {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def extract_streets_list(
        intersection_gdf: gpd.GeoDataFrame,
        street_column: Optional[str] = None,
        separator: str = ";"
    ) -> Dict[str, List[str]]:
        """
        Extrai lista de ruas por shape_id agrupando as intersecções.
        
        Args:
            intersection_gdf: GeoDataFrame com intersecções (resultado do spatial join)
            street_column: Nome da coluna com nomes de ruas no shapefile
            separator: Separador para múltiplas ruas (default: ";")
            
        Returns:
            Dicionário {shape_id: "rua1;rua2;..."}
        """
        if intersection_gdf.empty:
            logger.warning("GeoDataFrame de intersecções vazio")
            return {}
        
        logger.info(f"Extraindo lista de ruas...")
        
        try:
            # Lista de colunas para agrupamento
            group_cols = ['shape_id']
            # Tentar adicionar colunas de metadados se existirem (Ordem Fixa para o Key Tuple)
            for col in ['route_id', 'route_short_name', 'trip_headsign', 'direction_id']:
                if col in intersection_gdf.columns:
                    group_cols.append(col)
            
            # Detectar coluna de ruas se não fornecida
            if not street_column:
                # Procurar colunas com "name", "street", "rua", etc
                candidate_columns = [
                    col for col in intersection_gdf.columns
                    if any(pattern in col.lower() for pattern in ['street', 'rua', 'name', 'logr', 'nomenc', 'completo'])
                ]
                if not candidate_columns:
                    logger.warning("Nenhuma coluna de ruas detectada, usando index")
                    street_column = None
                else:
                    street_column = candidate_columns[0]
                    logger.info(f"Coluna detectada automaticamente: {street_column}")
            else:
                logger.info(f"Usando coluna de ruas definida pelo usuário: {street_column}")
            
            # Ordenar por distância linear (Crucial para "Início, Meio e Fim")
            sort_cols = ['shape_id', 'linear_dist'] if 'linear_dist' in intersection_gdf.columns else ['shape_id']
            sorted_gdf = intersection_gdf.sort_values(by=sort_cols)
            
            streets_by_group = {}
            
            # Mapeamento de índices para a chave (group_key)
            col_to_idx = {col: i for i, col in enumerate(group_cols)}

            # Pré-computar colunas candidatas de nome de rua fora do loop
            from rua_a_rua_core.config import SHAPEFILE_COLUMN_NAMES
            possible_cols = []
            if street_column:
                possible_cols.extend([street_column, f"shapefile_{street_column}"])
            possible_cols.extend(SHAPEFILE_COLUMN_NAMES)
            possible_cols.extend([f"shapefile_{c}" for c in SHAPEFILE_COLUMN_NAMES])
            # Manter apenas colunas existentes no DataFrame preservando a ordem
            existing_possible_cols = [c for c in dict.fromkeys(possible_cols) if c in sorted_gdf.columns]
            fallback_cols = [
                col for col in sorted_gdf.columns
                if any(p in col.lower() for p in ['street', 'rua', 'name', 'completo', 'logra'])
            ]
            
            for _, row in sorted_gdf.iterrows():
                # Criar chave de agrupamento
                group_key = tuple(str(row[c]) if c in row and pd.notna(row[c]) else "" for c in group_cols)
                
                # Extrair nome da rua
                street_name = None
                for col in existing_possible_cols:
                    val = row[col]
                    if pd.notna(val) and str(val).strip():
                        street_name = str(val).strip()
                        break
                
                if not street_name:
                    for col in fallback_cols:
                        val = row[col]
                        if pd.notna(val) and str(val).strip():
                            street_name = str(val).strip()
                            break
                
                if street_name:
                        if group_key not in streets_by_group:
                            streets_by_group[group_key] = []
                        
                        # Evitar duplicatas consecutivas
                        if not streets_by_group[group_key] or streets_by_group[group_key][-1] != street_name:
                            streets_by_group[group_key].append(street_name)
            
            # Converter para dicionário final formatado
            result = {}
            for key, streets_list in streets_by_group.items():
                def get_val(col_name):
                    idx = col_to_idx.get(col_name)
                    return key[idx] if idx is not None and idx < len(key) else ""

                # Gerar o mesmo rótulo consistente usado no processo principal
                shape_id = get_val('shape_id')
                route_id = get_val('route_id')
                route_short = get_val('route_short_name')
                headsign = get_val('trip_headsign')
                
                parts = []
                if route_id: parts.append(str(route_id))
                if route_short: parts.append(str(route_short))
                if headsign: parts.append(str(headsign))
                
                label = f"{' | '.join(parts)} (Shape: {shape_id})" if parts else str(shape_id)
                
                # Juntar as ruas mantendo a ordem da lista
                result[label] = separator.join(streets_list)
            
            logger.info(f"Extraído {len(result)} grupos com ruas únicas")
            return result
        except Exception as e:
            logger.error(f"Erro ao extrair lista de ruas: {str(e)}", exc_info=True)
            raise
    
    @staticmethod
    def perform_full_analysis(
        gtfs_data: GTFSData,
        shapefile_data: ShapefileData,
        progress_callback: Optional[callable] = None,
        selected_shape_ids: Optional[list] = None,
        min_overlap_meters: float = 15.0,
        tolerance_meters: float = 5.0,
        search_radius_meters: float = 100.0
    ) -> SpatialJoinResult:
        """
        Realiza análise completa: normalização CRS, spatial join e extração de ruas.
        
        Args:
            gtfs_data: Dados GTFS carregados
            shapefile_data: Dados Shapefile carregados
            progress_callback: Função para reportar progresso
            selected_shape_ids: Lista opcional de shape_ids para filtrar a análise
            
        Returns:
            SpatialJoinResult com todos os dados da análise
        """
        logger.info("Iniciando análise geoespacial completa...")
        start_time = time.time()
        
        try:
            # 1. Preparar e filtrar shapes GTFS
            shapes_gdf = gtfs_data.shapes.copy()
            
            # Se especificado, filtrar shapes
            if selected_shape_ids:
                logger.info(f"Filtrando análise para {len(selected_shape_ids)} shapes selecionados")
                shapes_gdf = shapes_gdf[shapes_gdf['shape_id'].isin(selected_shape_ids)]
            
            # Enriquecer shapes com metadados de trips (route_id, headsign, direction) e routes (route_short_name)
            if gtfs_data.trips is not None and not gtfs_data.trips.empty:
                logger.info("Enriquecendo shapes com metadados de trips e routes...")
                
                # Pegar Trips metadata
                trips_metadata = gtfs_data.trips.drop_duplicates(subset=['shape_id'])[
                    ['shape_id', 'route_id', 'trip_headsign', 'direction_id']
                ].copy()
                
                # Adicionar route_short_name se disponível
                if gtfs_data.routes is not None and not gtfs_data.routes.empty:
                    routes_metadata = gtfs_data.routes[['route_id', 'route_short_name']].copy()
                    trips_metadata = trips_metadata.merge(routes_metadata, on='route_id', how='left')
                
                # Garantir tipos compatíveis
                shapes_gdf['shape_id'] = shapes_gdf['shape_id'].astype(str)
                trips_metadata['shape_id'] = trips_metadata['shape_id'].astype(str)
                
                shapes_gdf = shapes_gdf.merge(trips_metadata, on='shape_id', how='left')
                logger.info(f"Metadados mesclados. Colunas agora: {list(shapes_gdf.columns)}")

            # 2. Normalizar CRS (estimar zona UTM adequada aos dados)
            if progress_callback:
                progress_callback("Normalizando coordenadas...")

            try:
                metric_crs = str(shapes_gdf.estimate_utm_crs())
            except Exception:
                metric_crs = STANDARD_CRS_FOR_OPS
            logger.info(f"CRS métrico selecionado: {metric_crs}")
            
            shapes_reproj, shapefile_reproj = SpatialOps.normalize_crs_internal(
                shapes_gdf,
                shapefile_data.geodataframe,
                metric_crs
            )
            
            # 3. Realizar spatial join
            if progress_callback:
                progress_callback("Cruzando dados espaciais...")
            intersection_gdf = SpatialOps.spatial_join_optimized(
                shapes_reproj,
                shapefile_reproj,
                progress_callback=progress_callback,
                min_overlap_meters=min_overlap_meters,
                tolerance_meters=tolerance_meters,
                search_radius_meters=search_radius_meters
            )
            
            # 4. Extrair lista de ruas
            if progress_callback:
                progress_callback("Gerando listagem de ruas...")
            
            # Adicionar coluna 'label' ao intersection_gdf para facilitar exportação e filtragem no mapa
            if not intersection_gdf.empty:
                def get_label(row):
                    route_id = str(row['route_id']) if 'route_id' in row and pd.notna(row['route_id']) else ""
                    route_short = str(row['route_short_name']) if 'route_short_name' in row and pd.notna(row['route_short_name']) else ""
                    headsign = str(row['trip_headsign']) if 'trip_headsign' in row and pd.notna(row['trip_headsign']) else ""
                    shape_id = str(row['shape_id'])
                    
                    parts = []
                    if route_id: parts.append(route_id)
                    if route_short: parts.append(route_short)
                    if headsign: parts.append(headsign)
                    
                    return f"{' | '.join(parts)} (Shape: {shape_id})" if parts else shape_id
                
                intersection_gdf['label'] = intersection_gdf.apply(get_label, axis=1)

            # Converter resultados de volta para WGS84 para visualização e exportação
            if not intersection_gdf.empty:
                intersection_gdf = intersection_gdf.to_crs(DEFAULT_CRS)
                # Também converter a coluna de geometria extra se existir
                if 'shapefile_geometry' in intersection_gdf.columns:
                    # GeoPandas to_crs só age na coluna ativa. Precisamos converter a secundária manualmente.
                    from pyproj import Transformer
                    transformer = Transformer.from_crs(metric_crs, DEFAULT_CRS, always_xy=True)
                    
                    def reproj_geom(geom):
                        if geom and not geom.is_empty:
                            from shapely.ops import transform
                            return transform(transformer.transform, geom)
                        return geom
                    
                    intersection_gdf['shapefile_geometry'] = intersection_gdf['shapefile_geometry'].apply(reproj_geom)

            streets_by_route = SpatialOps.extract_streets_list(
                intersection_gdf,
                street_column=shapefile_data.street_column
            )
            
            # 5. Compilar estatísticas
            unique_streets = set()
            for streets_str in streets_by_route.values():
                if streets_str:
                    unique_streets.update(streets_str.split(";"))
            
            elapsed_time = time.time() - start_time
            
            result = SpatialJoinResult(
                intersection_gdf=intersection_gdf,
                streets_by_route=streets_by_route,
                total_streets=len(unique_streets),
                total_intersections=len(intersection_gdf),
                routes_count=len(streets_by_route),
                processing_time_seconds=elapsed_time
            )
            
            logger.info(f"Análise concluída em {elapsed_time:.2f}s. "
                       f"{result.total_streets} ruas em {result.routes_count} rotas")
            
            return result
            
        except Exception as e:
            logger.error(f"Erro na análise completa: {str(e)}", exc_info=True)
            raise

    @staticmethod
    def normalize_crs_internal(
        shapes_gdf: gpd.GeoDataFrame,
        shapefile_gdf: gpd.GeoDataFrame,
        target_crs: str
    ) -> Tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
        """Versão interna de normalização que opera diretamente em GeoDataFrames."""
        if shapes_gdf.crs != target_crs:
            shapes_gdf = shapes_gdf.to_crs(target_crs)
        if shapefile_gdf.crs != target_crs:
            shapefile_gdf = shapefile_gdf.to_crs(target_crs)
        return shapes_gdf, shapefile_gdf



