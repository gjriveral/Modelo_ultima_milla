"""Fallback OSM (osmnx) para ejes sin geometria SIGMOV.

No inventa coordenadas. Descarga la red 'drive' del poligono union de
comunas_medellin.geojson y empareja name / name:es con las mismas reglas
de exacto + fuzzy >= 85. Solo se usan toponimos (no 'calle 46' suelta).

Salidas (nunca bajo RAW_DATA_DIR):
  data/interim/osm_drive_medellin.geojson  (cache de aristas)
  data/interim/corredores_match_osm.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.spatial.join import load_comunas, resolve_comunas_path
from src.spatial.pesos_corredor import (
    FUZZY_THRESHOLD,
    SOURCE_CRS,
    dissolve_segments,
    intersect_comunas,
    match_names,
    normalize_via_name,
)
from src.utils.config import INTERIM_DIR, assert_not_raw_output

CACHE_OSM = INTERIM_DIR / "osm_drive_medellin.geojson"
OUT_MATCH_OSM = INTERIM_DIR / "corredores_match_osm.csv"
HIGHWAY_KEEP = {
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "motorway_link",
    "trunk_link",
    "primary_link",
    "secondary_link",
    "tertiary_link",
}

# Claves OSM: toponimo o nombre completo. No se usa el numero de via suelto.
OSM_KEYS: dict[str, list[str]] = {
    "Autopista Sur": ["autopista sur"],
    "Av Primero de Mayo": [
        "avenida primero de mayo",
        "primero de mayo",
        "1 de mayo",
        "1ro de mayo",
    ],
    "Avenida Regional Paralela": [
        "avenida regional paralela",
        "regional paralela",
        "paralela regional",
    ],
    "Calle 46 - Bombona": ["calle 46 bombona", "bombona", "avenida bombona"],
    "Calle 52 Av La Playa": [
        "calle 52 avenida la playa",
        "avenida la playa",
        "av la playa",
        "la playa",
    ],
    "Calle 53 Avenida de Greiff": [
        "calle 53 avenida de greiff",
        "avenida de greiff",
        "de greiff",
        "greiff",
    ],
    "Calle 58 Av Oriental": ["calle 58 avenida oriental", "calle 58 oriental"],
}


def _edge_names(row: pd.Series) -> list[str]:
    names: list[str] = []
    for col in ("name", "name:es", "alt_name", "official_name"):
        if col not in row.index:
            continue
        val = row[col]
        if val is None or (isinstance(val, float) and pd.isna(val)):
            continue
        if isinstance(val, list):
            names.extend(str(v) for v in val if v)
        else:
            names.append(str(val))
    return names


OVERPASS_MIRRORS = (
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.fr/api/interpreter",
    "https://overpass-api.de/api/interpreter",
)


NOMINATIM_QUERIES: dict[str, list[str]] = {
    "Autopista Sur": [
        "Autopista Sur, Medellín, Colombia",
        "Autopista Sur, Antioquia, Colombia",
    ],
    "Av Primero de Mayo": [
        "Avenida Primero de Mayo, Medellín, Colombia",
        "Primero de Mayo, Medellín, Colombia",
    ],
    "Avenida Regional Paralela": [
        "Avenida Regional Paralela, Medellín, Colombia",
        "Regional Paralela, Medellín, Colombia",
    ],
    "Calle 46 - Bombona": [
        "Avenida Bombona, Medellín, Colombia",
        "Calle 46 Bombona, Medellín, Colombia",
        "Bombona, Medellín, Colombia",
    ],
    "Calle 52 Av La Playa": [
        "Avenida La Playa, Medellín, Colombia",
        "Av. La Playa, Medellín, Colombia",
    ],
    "Calle 53 Avenida de Greiff": [
        "Avenida de Greiff, Medellín, Colombia",
        "Avenida Greiff, Medellín, Colombia",
    ],
    "Calle 58 Av Oriental": [
        "Calle 58 Avenida Oriental, Medellín, Colombia",
    ],
}


def geocode_named_streets(ejes: list[str] | None = None) -> gpd.GeoDataFrame:
    """Nominatim via osmnx: solo LineString/MultiLineString, no puntos ni poligonos de barrio."""
    import osmnx as ox

    ox.settings.timeout = 25
    ox.settings.requests_timeout = 25
    wanted = ejes or list(NOMINATIM_QUERIES)
    frames: list[gpd.GeoDataFrame] = []
    for eje in wanted:
        for query in NOMINATIM_QUERIES.get(eje, [f"{eje}, Medellín, Colombia"]):
            try:
                gdf = ox.geocode_to_gdf(query)
            except Exception as exc:
                print(f"  Nominatim fallo {query!r}: {type(exc).__name__}")
                continue
            if gdf.empty:
                continue
            geom_ok = gdf.geometry.geom_type.isin({"LineString", "MultiLineString"})
            line = gdf.loc[geom_ok].copy()
            print(
                f"  Nominatim {query!r}: {len(gdf)} hits, "
                f"{len(line)} lineas, tipos={gdf.geometry.geom_type.value_counts().to_dict()}"
            )
            if line.empty:
                continue
            line["corredor_canonico"] = eje
            line["osm_nombre"] = query
            line["name"] = query
            frames.append(line)
            break
    if not frames:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
    out = pd.concat(frames, ignore_index=True)
    return gpd.GeoDataFrame(out, geometry="geometry", crs=frames[0].crs)


def _try_named_features(poly, names: list[str]) -> gpd.GeoDataFrame:
    import osmnx as ox

    frames = []
    for name in names:
        tags = {"highway": True, "name": name}
        try:
            feat = ox.features_from_polygon(poly, tags=tags)
        except Exception as exc:
            print(f"  OSM sin resultado para name={name!r}: {type(exc).__name__}")
            continue
        if feat.empty:
            continue
        line = feat.loc[feat.geometry.geom_type.isin({"LineString", "MultiLineString", "GeometryCollection"})]
        if not line.empty:
            frames.append(line)
        print(f"  OSM name={name!r}: {len(line)} geometrias")
    if not frames:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
    out = pd.concat(frames, ignore_index=True)
    return gpd.GeoDataFrame(out, geometry="geometry", crs=frames[0].crs)


def download_osm_edges(
    comunas: gpd.GeoDataFrame,
    cache: Path = CACHE_OSM,
    query_names: list[str] | None = None,
) -> gpd.GeoDataFrame:
    if cache.exists():
        return gpd.read_file(cache)
    import osmnx as ox

    poly = comunas.to_crs("EPSG:4326").unary_union
    last_error: Exception | None = None
    for url in OVERPASS_MIRRORS:
        ox.settings.overpass_url = url
        ox.settings.requests_timeout = 180
        print(f"Intentando Overpass {url}")
        if query_names:
            edges = _try_named_features(poly, query_names)
            if not edges.empty:
                cache.parent.mkdir(parents=True, exist_ok=True)
                edges.to_file(assert_not_raw_output(cache), driver="GeoJSON")
                print(f"Cache OSM (por nombre): {cache} ({len(edges)} features)")
                return edges
            continue
        try:
            graph = ox.graph_from_polygon(poly, network_type="drive", simplify=True)
            edges = ox.graph_to_gdfs(graph, nodes=False).reset_index()
            if "highway" in edges.columns:
                hw = edges["highway"].apply(lambda v: v[0] if isinstance(v, list) and v else v)
                edges = edges.loc[hw.astype(str).isin(HIGHWAY_KEEP)].copy()
            cache.parent.mkdir(parents=True, exist_ok=True)
            edges.to_file(assert_not_raw_output(cache), driver="GeoJSON")
            print(f"Cache OSM: {cache} ({len(edges)} aristas)")
            return edges
        except Exception as exc:
            last_error = exc
            print(f"  fallo {type(exc).__name__}: {exc}")
    raise RuntimeError(f"OSM/Overpass no disponible: {last_error}") from last_error


def unique_osm_names(edges: gpd.GeoDataFrame) -> list[str]:
    seen: set[str] = set()
    for _, row in edges.iterrows():
        for name in _edge_names(row):
            if name and name not in seen:
                seen.add(name)
    return sorted(seen)


def match_missing_on_osm(
    ejes: list[str],
    edges: gpd.GeoDataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    names = unique_osm_names(edges)
    match_rows: list[dict[str, object]] = []
    miss_rows: list[dict[str, object]] = []
    for eje in ejes:
        keys = OSM_KEYS.get(eje, [normalize_via_name(eje)])
        hits = match_names(keys, names)
        if not hits:
            miss_rows.append(
                {
                    "corredor_canonico": eje,
                    "motivo": "sin_nombre_candidato_osm",
                    "nombres_osm": "",
                }
            )
            continue
        for hit in hits:
            match_rows.append(
                {
                    "corredor_canonico": eje,
                    "osm_nombre": hit["sigmov_nombre"],
                    "metodo": hit["metodo"],
                    "score": hit["score"],
                }
            )
    return pd.DataFrame(match_rows), pd.DataFrame(miss_rows)


def _row_has_name(row: pd.Series, wanted: set[str]) -> bool:
    return any(n in wanted for n in _edge_names(row))


def pesos_from_osm_matches(
    matches: pd.DataFrame,
    edges: gpd.GeoDataFrame,
    comunas: gpd.GeoDataFrame,
) -> pd.DataFrame:
    if matches.empty:
        return pd.DataFrame(
            columns=[
                "corredor_canonico",
                "comuna_codigo",
                "comuna_nombre",
                "length_share",
                "length_km_en_comuna",
                "length_km_total",
                "fuente_geometria",
            ]
        )
    edges_m = edges.to_crs(SOURCE_CRS)
    comunas_m = comunas.to_crs(SOURCE_CRS)
    rows: list[dict[str, object]] = []
    for eje, grp in matches.groupby("corredor_canonico", sort=False):
        wanted = set(grp["osm_nombre"].astype(str))
        mask = edges_m.apply(lambda row, w=wanted: _row_has_name(row, w), axis=1)
        subset = edges_m.loc[mask]
        line = dissolve_segments(subset.geometry.tolist()) if not subset.empty else None
        if line is None:
            continue
        shares = intersect_comunas(line, comunas_m)
        for rec in shares.to_dict(orient="records"):
            rec["corredor_canonico"] = eje
            rec["fuente_geometria"] = "OSM"
            rows.append(rec)
    return pd.DataFrame(rows)
