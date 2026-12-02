"""Bloque C: evidencia segmento a segmento. No excluye ni fusiona."""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.spatial.join import load_comunas, resolve_comunas_path
from src.spatial.osm_fallback import CACHE_OSM, _edge_names, _row_has_name
from src.spatial.pesos_corredor import CACHE_GEOM, OUT_MATCH, SOURCE_CRS
from src.utils.config import INTERIM_DIR, TABLES_DIR, assert_not_raw_output

OUT_QA = TABLES_DIR / "qa_anomalias_geometria.csv"
TV_PATH = INTERIM_DIR.parents[0] / "interim"  # unused; TV is in INTERIM

CASOS = (
    "Girardot",
    "Avenida Nutibara",
    "Carrera 54 - Cucuta",
    "Avenida Ferrocarril",
    "Av Oriental",
    "Avenida Oriental",
)


def _comuna_of_line(geom, comunas_m: gpd.GeoDataFrame) -> str:
    if geom is None or geom.is_empty:
        return ""
    hits = []
    for _, com in comunas_m.iterrows():
        inter = geom.intersection(com.geometry)
        if inter.is_empty:
            continue
        hits.append((float(inter.length), int(com["comuna_codigo"]), str(com["comuna"])))
    if not hits:
        return "fuera_de_comuna"
    hits.sort(reverse=True)
    _leng, codigo, nombre = hits[0]
    return f"{nombre} ({codigo})"


def export_anomalias() -> pd.DataFrame:
    matches = pd.read_csv(OUT_MATCH, encoding="utf-8-sig")
    segments = gpd.read_file(CACHE_GEOM)
    if segments.crs is None:
        segments = segments.set_crs(SOURCE_CRS)
    else:
        segments = segments.to_crs(SOURCE_CRS)
    comunas = load_comunas(resolve_comunas_path()).to_crs(SOURCE_CRS)

    rows: list[dict[str, object]] = []
    for eje in CASOS:
        hits = matches.loc[matches["corredor_canonico"] == eje]
        nombres = set(hits["sigmov_nombre"].astype(str)) if not hits.empty else set()
        subset = segments.loc[segments["nombre"].astype(str).isin(nombres)] if nombres else segments.iloc[0:0]
        for _, seg in subset.iterrows():
            geom = seg.geometry
            leng_m = float(geom.length) if geom is not None and not geom.is_empty else 0.0
            rows.append(
                {
                    "corredor_canonico": eje,
                    "fuente": "SIGMOV",
                    "segmento_id": seg.get("objectid", seg.get("OBJECTID", "")),
                    "nombre_capa": seg.get("nombre", ""),
                    "metodo_match": "; ".join(sorted(set(hits["metodo"].astype(str)))) if not hits.empty else "",
                    "length_m": leng_m,
                    "comuna_segmento": _comuna_of_line(geom, comunas),
                }
            )

    osm_match_path = INTERIM_DIR / "corredores_match_osm.csv"
    if CACHE_OSM.exists() and osm_match_path.exists():
        osm_m = pd.read_csv(osm_match_path, encoding="utf-8-sig")
        edges = gpd.read_file(CACHE_OSM).to_crs(SOURCE_CRS)
        for eje in CASOS:
            hits = osm_m.loc[osm_m["corredor_canonico"] == eje]
            if hits.empty:
                continue
            wanted = set(hits["osm_nombre"].astype(str))
            mask = edges.apply(lambda row, w=wanted: _row_has_name(row, w), axis=1)
            for i, seg in edges.loc[mask].iterrows():
                geom = seg.geometry
                leng_m = float(geom.length) if geom is not None and not geom.is_empty else 0.0
                osmid = seg.get("osmid", i)
                rows.append(
                    {
                        "corredor_canonico": eje,
                        "fuente": "OSM",
                        "segmento_id": osmid if not isinstance(osmid, list) else str(osmid),
                        "nombre_capa": "; ".join(_edge_names(seg)),
                        "metodo_match": "; ".join(sorted(set(hits["metodo"].astype(str)))),
                        "length_m": leng_m,
                        "comuna_segmento": _comuna_of_line(geom, comunas),
                    }
                )

    table = pd.DataFrame(rows)
    if table.empty:
        table = pd.DataFrame(
            columns=[
                "corredor_canonico",
                "fuente",
                "segmento_id",
                "nombre_capa",
                "metodo_match",
                "length_m",
                "comuna_segmento",
            ]
        )
    target = assert_not_raw_output(OUT_QA)
    target.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(target, index=False, encoding="utf-8-sig")
    print(f"Escrito {target} ({len(table)} segmentos)")
    return table


if __name__ == "__main__":
    export_anomalias()
