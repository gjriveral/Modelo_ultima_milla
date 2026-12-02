"""Aplica Bloques A+B: fallback OSM y exclusion de Calle 54.

No relanza la descarga SIGMOV. Parte de corredores_comuna_pesos.csv
existente, anade fuente_geometria y escribe las salidas actualizadas.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.spatial.join import load_comunas, resolve_comunas_path
from src.spatial.osm_fallback import (
    OUT_MATCH_OSM,
    OSM_KEYS,
    download_osm_edges,
    geocode_named_streets,
    match_missing_on_osm,
    pesos_from_osm_matches,
)
from src.spatial.pesos_corredor import OUT_PESOS, OUT_SIN_GEOM
from src.utils.config import assert_not_raw_output

CALLE54 = "Calle 54"
CALLE54_MOTIVO = "coleccion_nomenclatura_no_representa_tramo_monitoreado"
EJES_SIN_SIGMOV = list(OSM_KEYS.keys())


def apply_bloque_a_b() -> dict[str, Path]:
    pesos = pd.read_csv(OUT_PESOS, encoding="utf-8-sig")
    if "fuente_geometria" not in pesos.columns:
        pesos["fuente_geometria"] = "SIGMOV"
    else:
        pesos["fuente_geometria"] = pesos["fuente_geometria"].fillna("SIGMOV")

    sin_g = pd.read_csv(OUT_SIN_GEOM, encoding="utf-8-sig")

    calle54_rows = pesos.loc[pesos["corredor_canonico"] == CALLE54]
    pesos = pesos.loc[pesos["corredor_canonico"] != CALLE54].copy()
    if CALLE54 not in set(sin_g["corredor_canonico"].astype(str)):
        sin_g = pd.concat(
            [
                sin_g,
                pd.DataFrame(
                    [
                        {
                            "corredor_canonico": CALLE54,
                            "motivo": CALLE54_MOTIVO,
                            "nombres_sigmov": "Calle 54",
                            "miembros": CALLE54,
                        }
                    ]
                ),
            ],
            ignore_index=True,
        )
    else:
        sin_g.loc[sin_g["corredor_canonico"] == CALLE54, "motivo"] = CALLE54_MOTIVO
    print(f"Bloque B: excluidas {len(calle54_rows)} filas de {CALLE54}")
    pesos.to_csv(assert_not_raw_output(OUT_PESOS), index=False, encoding="utf-8-sig")
    sin_g.to_csv(assert_not_raw_output(OUT_SIN_GEOM), index=False, encoding="utf-8-sig")

    pending = [e for e in EJES_SIN_SIGMOV if e in set(sin_g["corredor_canonico"].astype(str))]
    comunas = load_comunas(resolve_comunas_path())
    query_names = [
        "Autopista Sur",
        "Avenida Primero de Mayo",
        "Primero de Mayo",
        "Regional Paralela",
        "Bombona",
        "Avenida La Playa",
        "La Playa",
        "Avenida de Greiff",
        "De Greiff",
        "Calle 58",
    ]
    try:
        edges = download_osm_edges(comunas, query_names=query_names)
    except RuntimeError as exc:
        print(f"Overpass no disponible: {exc}")
        print("Intentando Nominatim (solo LineString/MultiLineString).")
        edges = geocode_named_streets(pending)
        if edges.empty:
            for eje in pending:
                mask = sin_g["corredor_canonico"] == eje
                sin_g.loc[mask, "motivo"] = (
                    "sin_nombre_candidato; osm_overpass_timeout; nominatim_sin_linea"
                )
            sin_g.to_csv(assert_not_raw_output(OUT_SIN_GEOM), index=False, encoding="utf-8-sig")
            return {"pesos": OUT_PESOS, "sin_geometria": OUT_SIN_GEOM}
    osm_matches, osm_miss = match_missing_on_osm(pending, edges)
    osm_pesos = pesos_from_osm_matches(osm_matches, edges, comunas) if not osm_matches.empty else pd.DataFrame()

    found = set(osm_pesos["corredor_canonico"]) if not osm_pesos.empty else set()
    print(f"Bloque A: OSM encontro geometria para {sorted(found) or 'ningun eje'}")
    if not osm_matches.empty:
        target = assert_not_raw_output(OUT_MATCH_OSM)
        target.parent.mkdir(parents=True, exist_ok=True)
        osm_matches.to_csv(target, index=False, encoding="utf-8-sig")

    if not osm_pesos.empty:
        pesos = pd.concat([pesos, osm_pesos], ignore_index=True)
        sin_g = sin_g.loc[~sin_g["corredor_canonico"].isin(found)].copy()

    still = [e for e in pending if e not in found]
    for eje in still:
        mask = sin_g["corredor_canonico"] == eje
        if mask.any():
            prev = sin_g.loc[mask, "motivo"].astype(str)
            sin_g.loc[mask, "motivo"] = prev.where(
                prev.str.contains("osm", case=False),
                prev + "; sin_nombre_candidato_osm",
            )
        extra = "" if osm_miss.empty else ""
        if not osm_miss.empty and eje in set(osm_miss["corredor_canonico"]):
            sin_g.loc[sin_g["corredor_canonico"] == eje, "motivo"] = "sin_nombre_candidato; sin_nombre_candidato_osm"

    pesos = pesos.sort_values(["corredor_canonico", "length_share"], ascending=[True, False]).reset_index(drop=True)
    cols = [
        "corredor_canonico",
        "comuna_codigo",
        "comuna_nombre",
        "length_share",
        "length_km_en_comuna",
        "length_km_total",
        "fuente_geometria",
    ]
    pesos = pesos[cols]

    assert_not_raw_output(OUT_PESOS).parent.mkdir(parents=True, exist_ok=True)
    pesos.to_csv(assert_not_raw_output(OUT_PESOS), index=False, encoding="utf-8-sig")
    sin_g.to_csv(assert_not_raw_output(OUT_SIN_GEOM), index=False, encoding="utf-8-sig")
    print(f"Pesos: {len(pesos)} filas, {pesos['corredor_canonico'].nunique()} ejes")
    print(f"Sin geometria: {len(sin_g)}")
    if not sin_g.empty:
        print(sin_g.to_string(index=False))
    return {"pesos": OUT_PESOS, "sin_geometria": OUT_SIN_GEOM}


if __name__ == "__main__":
    apply_bloque_a_b()
