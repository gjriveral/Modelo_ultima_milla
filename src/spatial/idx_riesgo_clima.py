"""Recalcula idx_riesgo_clima a partir de pluviometria_clean.parquet.

En la tesis (seccion 3.2.4 / 02_vulnerability_indices.py) el indice quedo
fijo en 0.5 porque 01_siata_processor.py nunca se conecto al pipeline.
Este script replica los 4 pasos de ese modulo sobre el agregado mensual
que ya construyo src/etl/pluviometria.py. NO reescribe el 0.5 original
ni toca comuna_mes_integrado.parquet.

Pasos (mapeo tesis → pasantia):

1. Ingesta paralela + calidad==1
   Ya resuelto en data/interim/pluviometria_clean.parquet. No se releen
   los ~24 GB de CSV ni se usa dask.

2. Agregacion intra-periodo: media, desv. estandar, p10, p90
   El diseno original pedia serie diaria/semanal de minutos. El parquet
   solo tiene estacion-mes. Supuesto (declarado en el log): cada estacion-
   anio usa sus 12 meses como serie intra-periodo.

3. Cruce espacial por centroide mas cercano (haversine)
   Igual que 01_siata_processor.py. Centroides = representative_point del
   GeoJSON de comunas. Sin fallback hash: estacion sin coordenada se
   reporta y no entra.

4. Agregacion final por unidad-periodo
   Primero comuna-anio (granularidad de la tesis). El idx anual se copia
   a los 12 meses (supuesto en el log) para poder unirlo despues al panel.
   idx_riesgo_clima_mes es el compuesto del mismo mes (variacion intra-anio).

Compuesto (propuesta; la tesis no dejo formula, solo el placeholder):
  media de MinMax(precip_media, precip_p90, precip_std, intensos_media)
  Polaridad tesis: mas alto = mas vulnerable. Ninguna inversion.

Salidas (nunca bajo RAW_DATA_DIR):
  data/processed/idx_riesgo_clima_recalculado.parquet
  data/processed/idx_riesgo_clima_recalculado_log.csv
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.etl.siniestralidad import COMUNAS
from src.spatial.join import ESTACIONES_CSV, load_comunas, resolve_comunas_path
from src.utils.config import INTERIM_DIR, PROCESSED_DIR, assert_not_raw_output
from src.utils.etl_log import write_log

PLUVIO_PATH = INTERIM_DIR / "pluviometria_clean.parquet"
OUT_PARQUET = PROCESSED_DIR / "idx_riesgo_clima_recalculado.parquet"
OUT_LOG = PROCESSED_DIR / "idx_riesgo_clima_recalculado_log.csv"

EARTH_RADIUS_KM = 6371.0
MIN_MINUTOS_MES = 10_000  # ~7 dias de serie minutaria
INDEX_COMPONENTS = (
    "precip_media_mm",
    "precip_p90_mm",
    "precip_std_mm",
    "intensos_media",
)
MISSING_PLUVIO_MSG = (
    "No existe {path}. Ejecuta primero src/etl/pluviometria.py. "
    "No se escribe idx_riesgo_clima_recalculado.parquet hasta que exista."
)


def require_pluvio_path(path: Path | None = None) -> Path:
    target = path or PLUVIO_PATH
    if not target.exists():
        raise FileNotFoundError(MISSING_PLUVIO_MSG.format(path=target))
    return target


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia de gran circulo (km) entre dos puntos WGS84. Radio 6371 km."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, a)))


def centroids_from_comunas(comunas) -> pd.DataFrame:
    pts = comunas.geometry.representative_point()
    return pd.DataFrame(
        {
            "comuna_codigo": comunas["comuna_codigo"].astype(int).to_numpy(),
            "comuna": comunas["comuna"].to_numpy(),
            "comuna_tipo": comunas["comuna_tipo"].to_numpy(),
            "centroid_lon": pts.x.to_numpy(),
            "centroid_lat": pts.y.to_numpy(),
        }
    )


def assign_nearest_centroid(
    estaciones: pd.DataFrame,
    centroids: pd.DataFrame,
) -> pd.DataFrame:
    """Una estacion → comuna del centroide mas cercano. Sin hash."""
    usable = estaciones.loc[estaciones["lon"].notna() & estaciones["lat"].notna()].copy()
    if usable.empty or centroids.empty:
        return usable.assign(
            comuna_codigo=pd.Series(dtype="int64"),
            comuna=pd.Series(dtype="object"),
            comuna_tipo=pd.Series(dtype="object"),
            distancia_haversine_km=pd.Series(dtype="float64"),
        )

    assigned = []
    for row in usable.itertuples(index=False):
        best_dist = float("inf")
        best = None
        for centro in centroids.itertuples(index=False):
            dist = haversine_km(
                float(row.lat),
                float(row.lon),
                float(centro.centroid_lat),
                float(centro.centroid_lon),
            )
            if dist < best_dist:
                best_dist = dist
                best = centro
        assigned.append(
            {
                "codigo_estacion": int(row.codigo_estacion),
                "comuna_codigo": int(best.comuna_codigo),
                "comuna": best.comuna,
                "comuna_tipo": best.comuna_tipo,
                "distancia_haversine_km": best_dist,
                "lon": float(row.lon),
                "lat": float(row.lat),
            }
        )
    return pd.DataFrame(assigned)


def filter_coverage(pluvio: pd.DataFrame, min_minutos: int = MIN_MINUTOS_MES) -> tuple[pd.DataFrame, int]:
    minutos = pd.to_numeric(pluvio["n_minutos_validos"], errors="coerce")
    ok = minutos >= min_minutos
    return pluvio.loc[ok].copy(), int((~ok).sum())


def _series_stats(values: np.ndarray) -> dict[str, float]:
    clean = values[np.isfinite(values)]
    n = int(clean.size)
    if n == 0:
        return {"media": np.nan, "std": np.nan, "p10": np.nan, "p90": np.nan, "n": 0}
    return {
        "media": float(np.mean(clean)),
        "std": float(np.std(clean, ddof=1)) if n >= 2 else np.nan,
        "p10": float(np.percentile(clean, 10)),
        "p90": float(np.percentile(clean, 90)),
        "n": n,
    }


def station_year_stats(pluvio: pd.DataFrame) -> pd.DataFrame:
    """Paso 2 a granularidad tesis: media/std/p10/p90 de los meses de cada estacion-anio."""
    rows = []
    grouped = pluvio.groupby(["codigo_estacion", "anio"], sort=False)
    for (codigo, anio), grp in grouped:
        precip = _series_stats(grp["precip_mm"].to_numpy(dtype=float))
        intensos = _series_stats(grp["n_eventos_intensos"].to_numpy(dtype=float))
        rows.append(
            {
                "codigo_estacion": int(codigo),
                "anio": int(anio),
                "precip_media_mm": precip["media"],
                "precip_std_mm": precip["std"],
                "precip_p10_mm": precip["p10"],
                "precip_p90_mm": precip["p90"],
                "intensos_media": intensos["media"],
                "intensos_std": intensos["std"],
                "intensos_p10": intensos["p10"],
                "intensos_p90": intensos["p90"],
                "n_meses": precip["n"],
            }
        )
    return pd.DataFrame(rows)


def _agg_across_stations(frame: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    rows = []
    for key, grp in frame.groupby(keys, sort=False):
        key_vals = key if isinstance(key, tuple) else (key,)
        precip = _series_stats(grp["precip_mm"].to_numpy(dtype=float))
        intensos = _series_stats(grp["n_eventos_intensos"].to_numpy(dtype=float))
        rec = dict(zip(keys, key_vals, strict=True))
        rec.update(
            {
                "precip_media_mm": precip["media"],
                "precip_std_mm": precip["std"],
                "precip_p10_mm": precip["p10"],
                "precip_p90_mm": precip["p90"],
                "intensos_media": intensos["media"],
                "intensos_std": intensos["std"],
                "intensos_p10": intensos["p10"],
                "intensos_p90": intensos["p90"],
                "n_estaciones": int(grp["codigo_estacion"].nunique()),
                "distancia_haversine_media_km": float(grp["distancia_haversine_km"].mean()),
            }
        )
        rows.append(rec)
    return pd.DataFrame(rows)


def aggregate_comuna_mes(assigned_monthly: pd.DataFrame) -> pd.DataFrame:
    keys = ["comuna_codigo", "comuna", "comuna_tipo", "anio", "mes"]
    return _agg_across_stations(assigned_monthly, keys)


def aggregate_comuna_anio(station_year: pd.DataFrame, asignacion: pd.DataFrame) -> pd.DataFrame:
    """Paso 4: promedio de stats estacion-anio por comuna (ponderado por n_meses)."""
    merged = station_year.merge(
        asignacion[["codigo_estacion", "comuna_codigo", "comuna", "comuna_tipo", "distancia_haversine_km"]],
        on="codigo_estacion",
        how="inner",
    )
    if merged.empty:
        return merged

    def _wavg(grp: pd.DataFrame, col: str) -> float:
        weights = grp["n_meses"].to_numpy(dtype=float)
        values = grp[col].to_numpy(dtype=float)
        mask = np.isfinite(values) & np.isfinite(weights) & (weights > 0)
        if not mask.any():
            return float("nan")
        return float(np.average(values[mask], weights=weights[mask]))

    rows = []
    keys = ["comuna_codigo", "comuna", "comuna_tipo", "anio"]
    for key, grp in merged.groupby(keys, sort=False):
        rec = dict(zip(keys, key, strict=True))
        rec.update(
            {
                "precip_media_mm": _wavg(grp, "precip_media_mm"),
                "precip_std_mm": _wavg(grp, "precip_std_mm"),
                "precip_p10_mm": _wavg(grp, "precip_p10_mm"),
                "precip_p90_mm": _wavg(grp, "precip_p90_mm"),
                "intensos_media": _wavg(grp, "intensos_media"),
                "intensos_std": _wavg(grp, "intensos_std"),
                "intensos_p10": _wavg(grp, "intensos_p10"),
                "intensos_p90": _wavg(grp, "intensos_p90"),
                "n_estaciones": int(grp["codigo_estacion"].nunique()),
                "n_meses_estacion": int(grp["n_meses"].sum()),
                "distancia_haversine_media_km": float(grp["distancia_haversine_km"].mean()),
            }
        )
        rows.append(rec)
    return pd.DataFrame(rows)


def minmax(series: pd.Series) -> pd.Series:
    arr = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float)
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return pd.Series(np.nan, index=series.index)
    lo = float(finite.min())
    hi = float(finite.max())
    if hi == lo:
        out = np.where(np.isfinite(arr), 0.0, np.nan)
        return pd.Series(out, index=series.index)
    return pd.Series((arr - lo) / (hi - lo), index=series.index)


def compose_index(frame: pd.DataFrame, cols: tuple[str, ...] = INDEX_COMPONENTS) -> pd.Series:
    """MinMax por componente + media. Misma convencion que scale_mean de la tesis."""
    present = [col for col in cols if col in frame.columns]
    if not present:
        return pd.Series(np.nan, index=frame.index)
    scaled = pd.DataFrame({col: minmax(frame[col]) for col in present})
    return scaled.mean(axis=1, skipna=True)


def expand_annual_to_months(annual: pd.DataFrame) -> pd.DataFrame:
    months = pd.DataFrame({"mes": list(range(1, 13)), "_k": 1})
    return annual.assign(_k=1).merge(months, on="_k").drop(columns="_k")


def build_panel(monthly: pd.DataFrame, annual: pd.DataFrame) -> pd.DataFrame:
    monthly = monthly.copy()
    monthly["idx_riesgo_clima_mes"] = compose_index(monthly)

    annual = annual.copy()
    annual["idx_riesgo_clima"] = compose_index(annual)
    annual_idx = annual[
        [
            "comuna_codigo",
            "anio",
            "idx_riesgo_clima",
            "precip_media_mm",
            "precip_std_mm",
            "precip_p10_mm",
            "precip_p90_mm",
            "intensos_media",
            "n_estaciones",
            "distancia_haversine_media_km",
        ]
    ].rename(
        columns={
            "precip_media_mm": "precip_media_mm_anual",
            "precip_std_mm": "precip_std_mm_anual",
            "precip_p10_mm": "precip_p10_mm_anual",
            "precip_p90_mm": "precip_p90_mm_anual",
            "intensos_media": "intensos_media_anual",
            "n_estaciones": "n_estaciones_anual",
            "distancia_haversine_media_km": "distancia_haversine_media_km_anual",
        }
    )
    expanded = expand_annual_to_months(annual_idx)
    panel = monthly.merge(expanded, on=["comuna_codigo", "anio", "mes"], how="outer")
    catalog = pd.DataFrame(
        [
            {"comuna_codigo": code, "comuna": nombre, "comuna_tipo": tipo}
            for code, (nombre, tipo) in COMUNAS.items()
        ]
    )
    if "comuna" in panel.columns:
        panel = panel.drop(columns=["comuna", "comuna_tipo"], errors="ignore")
    panel = panel.merge(catalog, on="comuna_codigo", how="left")
    panel["metodo"] = "siata_haversine_centroid_recalculado"
    panel["no_reemplaza_tesis"] = 1
    return panel.sort_values(["anio", "mes", "comuna_codigo"]).reset_index(drop=True)


def run() -> pd.DataFrame:
    pluvio_path = require_pluvio_path()
    comunas_path = resolve_comunas_path()
    print(f"Pluviometria: {pluvio_path}")
    print(f"Comunas: {comunas_path}")

    pluvio = pd.read_parquet(pluvio_path)
    n_leidas = int(len(pluvio))
    pluvio, n_cobertura = filter_coverage(pluvio)

    comunas = load_comunas(comunas_path)
    centroids = centroids_from_comunas(comunas)
    estaciones = pd.read_csv(ESTACIONES_CSV, encoding="utf-8-sig")
    n_catalogo = int(len(estaciones))
    n_sin_xy = int(estaciones["lon"].isna().sum())
    asignacion = assign_nearest_centroid(estaciones, centroids)
    n_asignadas = int(len(asignacion))

    monthly = pluvio.merge(asignacion, on="codigo_estacion", how="inner")
    n_sin_asignar = int(pluvio["codigo_estacion"].nunique() - monthly["codigo_estacion"].nunique())
    comuna_mes = aggregate_comuna_mes(monthly)

    yearly_station = station_year_stats(pluvio)
    comuna_anio = aggregate_comuna_anio(yearly_station, asignacion)
    panel = build_panel(comuna_mes, comuna_anio)

    idx = panel["idx_riesgo_clima"]
    n_comunas_idx = int(panel.loc[idx.notna(), "comuna_codigo"].nunique())
    logs = [
        {
            "archivo": pluvio_path.name,
            "hoja": "parquet",
            "schema": "idx_riesgo_clima_recalculado",
            "filas_leidas": n_leidas,
            "filas_validas": int(len(monthly)),
            "filas_descartadas": n_leidas - int(len(monthly)),
            "motivos": {
                "cobertura_minutos_insuficiente": n_cobertura,
                "estacion_sin_coordenada": n_sin_xy,
                "estacion_asignada_haversine": n_asignadas,
                "estacion_catalogo": n_catalogo,
                "estacion_sin_asignar_tras_cruce": n_sin_asignar,
                "supuesto_serie_mensual_como_diaria_semanal": int(len(yearly_station)),
                "idx_anual_repetido_en_12_meses": int(panel["idx_riesgo_clima"].notna().sum()),
                "comunas_con_variacion": n_comunas_idx,
                "no_se_toco_placeholder_tesis_0_5": 1,
            },
        }
    ]

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = assert_not_raw_output(OUT_PARQUET)
    panel.to_parquet(out_path, index=False)
    write_log(logs, assert_not_raw_output(OUT_LOG))

    valid = idx.dropna()
    print(
        f"Escrito {out_path} ({len(panel)} filas). "
        f"idx_riesgo_clima min={valid.min():.3f} max={valid.max():.3f} "
        f"std={valid.std():.3f} comunas={n_comunas_idx}. "
        f"No se modifico el 0.5 de la tesis."
    )
    return panel


if __name__ == "__main__":
    run()
