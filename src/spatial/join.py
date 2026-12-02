"""Une los cuatro interim a nivel comuna-mes.

- aforo y pluviometria: geopandas.sjoin punto (lon/lat) contra poligonos
  de ${RAW_DATA_DIR}/Datos/comunas_medellin.geojson
- tiempos de viaje: src/spatial/corredores_comuna_pesos.csv (length_share).
  indice_congestion comunal = promedio ponderado de indice_congestion_p85
  de los ejes que cruzan la comuna ese mes, peso = length_share.
  Corredor sin dato ese mes: se excluye; el denominador es la suma de
  los pesos presentes (no se reescalan los demas a priori).
  El csv binario corredores_comuna.csv queda solo como contraste QA.
- siniestralidad: ya viene agregada por comuna-mes.

Pluviometria no trae coordenadas: se cruzan con
src/spatial/estaciones_pluvio.csv (catalogo SIATA). Las estaciones sin
coordenada se listan y no entran al sjoin.

Salidas (nunca bajo RAW_DATA_DIR):
  data/processed/comuna_mes_integrado.parquet
  data/processed/join_log.csv
  data/processed/corredores_comuna_revisar.csv
  data/processed/estaciones_sin_coordenada.csv
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from shapely.geometry import Point

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.etl.siniestralidad import COMUNAS, fold_comuna
from src.utils.config import INTERIM_DIR, PROCESSED_DIR, assert_not_raw_output, require_raw_data_dir
from src.utils.etl_log import write_log

COMUNAS_REL = Path("Datos") / "comunas_medellin.geojson"
COMUNAS_SHP_REL = Path("Datos") / "comunas_medellin.shp"
CORREDOR_MAP = Path(__file__).resolve().parent / "corredores_comuna.csv"
CORREDOR_PESOS = Path(__file__).resolve().parent / "corredores_comuna_pesos.csv"
ESTACIONES_CSV = Path(__file__).resolve().parent / "estaciones_pluvio.csv"

OUT_PARQUET = PROCESSED_DIR / "comuna_mes_integrado.parquet"
OUT_LOG = PROCESSED_DIR / "join_log.csv"
OUT_REVISAR = PROCESSED_DIR / "corredores_comuna_revisar.csv"
OUT_SIN_XY = PROCESSED_DIR / "estaciones_sin_coordenada.csv"

CRS = "EPSG:4326"
CODE_FIELDS = ("codigo", "CODIGO", "comuna_codigo", "CODIGO_COM", "identificacion")
NAME_FIELDS = ("nombre", "Comuna", "NOMBRE", "Unidad_Territorial", "comuna")

OUTPUT_SCHEMA = pa.schema(
    [
        ("comuna", pa.string()),
        ("comuna_codigo", pa.int64()),
        ("comuna_tipo", pa.string()),
        ("anio", pa.int64()),
        ("mes", pa.int64()),
        ("n_siniestros", pa.int64()),
        ("n_heridos", pa.int64()),
        ("n_muertos", pa.int64()),
        ("tpd_suma", pa.float64()),
        ("autos_suma", pa.float64()),
        ("motos_suma", pa.float64()),
        ("buses_suma", pa.float64()),
        ("camiones_suma", pa.float64()),
        ("otros_suma", pa.float64()),
        ("n_aforos", pa.int64()),
        ("n_aforos_dias_insuficientes", pa.int64()),
        ("precip_mm_media", pa.float64()),
        ("precip_mm_suma", pa.float64()),
        ("n_eventos_intensos", pa.int64()),
        ("n_estaciones_pluvio", pa.int64()),
        ("indice_congestion_media", pa.float64()),
        ("indice_congestion_p85_media", pa.float64()),
        ("n_corredores_tv", pa.int64()),
    ]
)


def fold_text(value: object) -> str:
    if value is None:
        return ""
    return fold_comuna(str(value))


def resolve_comunas_path(raw_root: Path | None = None) -> Path:
    """Límite administrativo del perfil activo. Medellín sigue en Datos/comunas_medellin.geojson."""
    from src.cities.perfil import perfil_activo

    from src.utils.config import REPO_ROOT, RAW_DATA_DIR

    copia_repo = REPO_ROOT / "data" / "external" / "comunas_medellin.geojson"
    if raw_root is None and RAW_DATA_DIR is None and copia_repo.exists():
        return copia_repo
    root = raw_root or require_raw_data_dir()
    perfil = perfil_activo()
    candidatos: list[Path] = []
    ruta = perfil.fuente("limites_administrativos").ruta
    if ruta and not ruta.startswith("http"):
        candidatos.append(Path(ruta))
    candidatos.extend([COMUNAS_REL, COMUNAS_SHP_REL])
    vistos: set[str] = set()
    for rel in candidatos:
        clave = rel.as_posix()
        if clave in vistos:
            continue
        vistos.add(clave)
        path = rel if rel.is_absolute() else root / rel
        if path.exists():
            return path
    raise FileNotFoundError(
        f"Coloca el GeoJSON de {perfil.tipo_unidad_administrativa} en {(root / (candidatos[0] if candidatos else COMUNAS_REL))}"
    )


def _pick_field(columns, candidates: tuple[str, ...]) -> str | None:
    lower = {str(col).strip().lower(): col for col in columns}
    for name in candidates:
        if name in columns:
            return name
        if name.lower() in lower:
            return lower[name.lower()]
    return None


def _parse_codigo(value: object) -> int | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    text = str(value).strip()
    match = re.search(r"(\d{1,2})", text)
    if not match:
        return None
    codigo = int(match.group(1))
    return codigo if codigo in COMUNAS else None


def load_comunas(path: Path | None = None) -> gpd.GeoDataFrame:
    geo_path = path or resolve_comunas_path()
    gdf = gpd.read_file(geo_path)
    if gdf.crs is None:
        gdf = gdf.set_crs(CRS)
    else:
        gdf = gdf.to_crs(CRS)
    code_field = _pick_field(gdf.columns, CODE_FIELDS)
    name_field = _pick_field(gdf.columns, NAME_FIELDS)
    if code_field is None and name_field is None:
        raise ValueError(f"El GeoJSON no tiene codigo/nombre de comuna. Columnas: {list(gdf.columns)}")

    codes = []
    names = []
    tipos = []
    for _, row in gdf.iterrows():
        codigo = _parse_codigo(row[code_field]) if code_field else None
        if codigo is None and name_field:
            folded = fold_text(row[name_field])
            from src.etl.siniestralidad import NOMBRES_A_CODIGO, CORREGIMIENTO_PREFIX_RE

            lookup = CORREGIMIENTO_PREFIX_RE.sub("", folded).strip()
            codigo = NOMBRES_A_CODIGO.get(lookup)
        if codigo is None or codigo not in COMUNAS:
            codes.append(None)
            names.append(None)
            tipos.append(None)
            continue
        nombre, tipo = COMUNAS[codigo]
        codes.append(codigo)
        names.append(nombre)
        tipos.append(tipo)

    gdf = gdf.assign(comuna_codigo=codes, comuna=names, comuna_tipo=tipos)
    gdf = gdf.loc[gdf["comuna_codigo"].notna(), ["comuna_codigo", "comuna", "comuna_tipo", "geometry"]]
    gdf["comuna_codigo"] = gdf["comuna_codigo"].astype(int)
    return gdf


def sjoin_points(frame: pd.DataFrame, lon_col: str, lat_col: str, comunas: gpd.GeoDataFrame) -> pd.DataFrame:
    valid = frame[lon_col].notna() & frame[lat_col].notna()
    pts = frame.loc[valid].copy()
    geometry = [Point(float(lon), float(lat)) for lon, lat in zip(pts[lon_col], pts[lat_col], strict=True)]
    gdf = gpd.GeoDataFrame(pts, geometry=geometry, crs=CRS)
    joined = gpd.sjoin(
        gdf,
        comunas,
        how="left",
        predicate="within",
    )
    extra = [col for col in ("index_right", "comuna_left", "comuna_right") if col in joined.columns]
    return joined.drop(columns=extra, errors="ignore")


def load_corredor_map(path: Path = CORREDOR_MAP) -> pd.DataFrame:
    table = pd.read_csv(path, encoding="utf-8-sig")
    table["incluir"] = pd.to_numeric(table["incluir"], errors="coerce").fillna(0).astype(int)
    table["comuna_codigo"] = pd.to_numeric(table["comuna_codigo"], errors="coerce").astype("Int64")
    return table


def load_corredor_pesos(path: Path = CORREDOR_PESOS) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(
            f"No existe {path}. Ejecuta primero src/spatial/pesos_corredor.py."
        )
    table = pd.read_csv(path, encoding="utf-8-sig")
    table["comuna_codigo"] = pd.to_numeric(table["comuna_codigo"], errors="coerce").astype("Int64")
    table["length_share"] = pd.to_numeric(table["length_share"], errors="coerce")
    table["corredor_canonico"] = table["corredor_canonico"].astype(str).str.strip()
    table = table.loc[table["length_share"].notna() & (table["length_share"] > 0)].copy()
    if table.empty:
        raise ValueError(f"{path} no tiene filas con length_share > 0")
    return table.reset_index(drop=True)


def map_corredor_to_eje(nombre: object) -> str:
    from src.spatial.pesos_corredor import physical_axis

    return physical_axis(str(nombre).strip()) if nombre is not None else ""


def report_corredores_ambiguos(table: pd.DataFrame) -> pd.DataFrame:
    revisar = table.loc[table["confianza"].astype(str).str.lower() == "revisar"].copy()
    multi = (
        table.loc[table["incluir"] == 1]
        .groupby("corredor")["comuna_codigo"]
        .nunique()
        .reset_index(name="n_comunas")
    )
    multi = multi.loc[multi["n_comunas"] > 1]
    print("Corredores ambiguos / a revisar (no decido yo):")
    if revisar.empty:
        print("  (ninguno marcado como revisar)")
    else:
        for corredor, grp in revisar.groupby("corredor"):
            comunas = ", ".join(f"{row.comuna} ({int(row.comuna_codigo)})" for row in grp.itertuples())
            print(f"  {corredor}: {comunas}")
    if not multi.empty:
        print("Corredores incluidos en mas de una comuna (intencional):")
        for row in multi.itertuples():
            print(f"  {row.corredor}: {int(row.n_comunas)} comunas")
    return revisar


def aggregate_aforo(aforo: pd.DataFrame, comunas: gpd.GeoDataFrame) -> tuple[pd.DataFrame, dict]:
    usable = aforo.loc[aforo["location_valida"] == True].copy()  # noqa: E712
    joined = sjoin_points(usable, "lon", "lat", comunas)
    n_sin = int(joined["comuna_codigo"].isna().sum())
    inside = joined.loc[joined["comuna_codigo"].notna()].copy()
    grouped = (
        inside.groupby(["comuna_codigo", "comuna", "comuna_tipo", "anio", "mes"], as_index=False)
        .agg(
            tpd_suma=("tpd", "sum"),
            autos_suma=("autos", "sum"),
            motos_suma=("motos", "sum"),
            buses_suma=("buses", "sum"),
            camiones_suma=("camiones", "sum"),
            otros_suma=("otros", "sum"),
            n_aforos=("tpd", "size"),
            n_aforos_dias_insuficientes=("dias_validos_insuficientes", "sum"),
        )
    )
    log = {
        "archivo": "aforo_clean.parquet",
        "hoja": "sjoin",
        "schema": "punto_comuna",
        "filas_leidas": int(len(aforo)),
        "filas_validas": int(len(inside)),
        "filas_descartadas": int(len(aforo) - len(inside)),
        "motivos": {
            "location_invalida": int((aforo["location_valida"] != True).sum()),  # noqa: E712
            "fuera_de_poligono": n_sin,
        },
    }
    return grouped, log


def aggregate_pluviometria(
    pluvio: pd.DataFrame,
    comunas: gpd.GeoDataFrame,
    estaciones: pd.DataFrame,
) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    merged = pluvio.merge(estaciones, on="codigo_estacion", how="left")
    sin_xy = merged.loc[merged["lon"].isna(), ["codigo_estacion"]].drop_duplicates()
    with_xy = merged.loc[merged["lon"].notna()].copy()
    joined = sjoin_points(with_xy, "lon", "lat", comunas)
    n_sin = int(joined["comuna_codigo"].isna().sum())
    inside = joined.loc[joined["comuna_codigo"].notna()].copy()
    grouped = (
        inside.groupby(["comuna_codigo", "comuna", "comuna_tipo", "anio", "mes"], as_index=False)
        .agg(
            precip_mm_media=("precip_mm", "mean"),
            precip_mm_suma=("precip_mm", "sum"),
            n_eventos_intensos=("n_eventos_intensos", "sum"),
            n_estaciones_pluvio=("codigo_estacion", "nunique"),
        )
    )
    log = {
        "archivo": "pluviometria_clean.parquet",
        "hoja": "sjoin",
        "schema": "punto_comuna",
        "filas_leidas": int(len(pluvio)),
        "filas_validas": int(len(inside)),
        "filas_descartadas": int(len(pluvio) - len(inside)),
        "motivos": {
            "sin_coordenada": int(len(merged) - len(with_xy)),
            "fuera_de_poligono": n_sin,
        },
    }
    return grouped, log, sin_xy


def report_corredores_sin_peso(tv: pd.DataFrame, pesos: pd.DataFrame) -> pd.DataFrame:
    ejes_con_peso = set(pesos["corredor_canonico"].astype(str))
    names = tv[["corredor"]].drop_duplicates().copy()
    names["corredor_canonico"] = names["corredor"].map(map_corredor_to_eje)
    names["motivo"] = names["corredor_canonico"].map(
        lambda eje: "" if eje in ejes_con_peso else "sin_length_share"
    )
    return names.loc[names["motivo"] != ""].reset_index(drop=True)


def _weighted_mean(values: pd.Series, weights: pd.Series) -> float:
    mask = values.notna() & weights.notna() & (weights > 0)
    if not mask.any():
        return float("nan")
    w = weights.loc[mask].to_numpy(dtype=float)
    x = values.loc[mask].to_numpy(dtype=float)
    den = float(w.sum())
    if den <= 0:
        return float("nan")
    return float((w * x).sum() / den)


def aggregate_tiempos(tv: pd.DataFrame, pesos: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Promedio ponderado por length_share. Sin dato ese mes → se omite el peso."""
    work = tv.copy()
    work["corredor_canonico"] = work["corredor"].map(map_corredor_to_eje)
    eje_mes = (
        work.groupby(["corredor_canonico", "anio", "mes"], as_index=False)
        .agg(
            indice_congestion_media=("indice_congestion_media", "mean"),
            indice_congestion_p85=("indice_congestion_p85", "mean"),
        )
    )
    merged = eje_mes.merge(
        pesos[["corredor_canonico", "comuna_codigo", "length_share"]],
        on="corredor_canonico",
        how="inner",
    )
    present = merged.loc[merged["indice_congestion_p85"].notna() & (merged["length_share"] > 0)].copy()
    if present.empty:
        grouped = pd.DataFrame(
            columns=[
                "comuna_codigo",
                "comuna",
                "comuna_tipo",
                "anio",
                "mes",
                "indice_congestion_media",
                "indice_congestion_p85_media",
                "n_corredores_tv",
            ]
        )
    else:
        rows = []
        for keys, grp in present.groupby(["comuna_codigo", "anio", "mes"], sort=False):
            codigo, anio, mes = keys
            codigo = int(codigo)
            nombre, tipo = COMUNAS[codigo]
            rows.append(
                {
                    "comuna_codigo": codigo,
                    "comuna": nombre,
                    "comuna_tipo": tipo,
                    "anio": int(anio),
                    "mes": int(mes),
                    "indice_congestion_media": _weighted_mean(
                        grp["indice_congestion_media"], grp["length_share"]
                    ),
                    "indice_congestion_p85_media": _weighted_mean(
                        grp["indice_congestion_p85"], grp["length_share"]
                    ),
                    "n_corredores_tv": int(grp["corredor_canonico"].nunique()),
                }
            )
        grouped = pd.DataFrame(rows)

    n_tv_ejes = int(work["corredor_canonico"].nunique())
    n_con_peso = int(eje_mes["corredor_canonico"].isin(set(pesos["corredor_canonico"])).sum())
    log = {
        "archivo": "tiempos_viaje_clean.parquet",
        "hoja": "corredores_comuna_pesos.csv",
        "schema": "corredor_comuna_ponderado",
        "filas_leidas": int(len(tv)),
        "filas_validas": int(len(present)),
        "filas_descartadas": int(len(tv) - n_con_peso),
        "motivos": {
            "eje_sin_length_share": int(
                (~work["corredor_canonico"].isin(set(pesos["corredor_canonico"]))).sum()
            ),
            "ejes_tv": n_tv_ejes,
        },
    }
    return grouped, log


def build_panel(*frames: pd.DataFrame) -> pd.DataFrame:
    keys = []
    for frame in frames:
        if frame.empty:
            continue
        keys.append(frame[["comuna_codigo", "anio", "mes"]].drop_duplicates())
    if not keys:
        raise ValueError("No hay claves comuna-mes para integrar")
    panel = pd.concat(keys, ignore_index=True).drop_duplicates()
    catalog = pd.DataFrame(
        [
            {"comuna_codigo": code, "comuna": nombre, "comuna_tipo": tipo}
            for code, (nombre, tipo) in COMUNAS.items()
        ]
    )
    panel = panel.merge(catalog, on="comuna_codigo", how="left")
    return panel.sort_values(["anio", "mes", "comuna_codigo"]).reset_index(drop=True)


def integrate(
    sini: pd.DataFrame,
    aforo: pd.DataFrame,
    pluvio: pd.DataFrame,
    tv: pd.DataFrame,
) -> pd.DataFrame:
    panel = build_panel(sini, aforo, pluvio, tv)
    out = panel.merge(
        sini[
            [
                "comuna_codigo",
                "anio",
                "mes",
                "n_siniestros",
                "n_heridos",
                "n_muertos",
            ]
        ],
        on=["comuna_codigo", "anio", "mes"],
        how="left",
    )
    out = out.merge(aforo, on=["comuna_codigo", "comuna", "comuna_tipo", "anio", "mes"], how="left")
    out = out.merge(pluvio, on=["comuna_codigo", "comuna", "comuna_tipo", "anio", "mes"], how="left")
    out = out.merge(tv, on=["comuna_codigo", "comuna", "comuna_tipo", "anio", "mes"], how="left")
    int_cols = [
        "n_siniestros",
        "n_heridos",
        "n_muertos",
        "n_aforos",
        "n_aforos_dias_insuficientes",
        "n_eventos_intensos",
        "n_estaciones_pluvio",
        "n_corredores_tv",
    ]
    for col in int_cols:
        if col in out.columns:
            out[col] = out[col].astype("Int64")
    return out.sort_values(["anio", "mes", "comuna_codigo"]).reset_index(drop=True)


def write_parquet(frame: pd.DataFrame, path: Path) -> None:
    table = pa.Table.from_pandas(frame, schema=OUTPUT_SCHEMA, preserve_index=False)
    pq.write_table(table, path)


def run() -> pd.DataFrame:
    comunas_path = resolve_comunas_path()
    print(f"Comunas: {comunas_path}")
    comunas = load_comunas(comunas_path)
    print(f"  poligonos={len(comunas)} codigos={sorted(comunas['comuna_codigo'].tolist())}")

    pesos = load_corredor_pesos()
    print(f"Pesos corredor-comuna: {len(pesos)} filas, {pesos['corredor_canonico'].nunique()} ejes")

    estaciones = pd.read_csv(ESTACIONES_CSV, encoding="utf-8-sig")
    sini = pd.read_parquet(INTERIM_DIR / "siniestralidad_clean.parquet")
    aforo = pd.read_parquet(INTERIM_DIR / "aforo_clean.parquet")
    pluvio = pd.read_parquet(INTERIM_DIR / "pluviometria_clean.parquet")
    tv = pd.read_parquet(INTERIM_DIR / "tiempos_viaje_clean.parquet")

    revisar = report_corredores_sin_peso(tv, pesos)
    if not revisar.empty:
        print("Corredores TV sin length_share (no entran al promedio ponderado):")
        for row in revisar.itertuples():
            print(f"  {row.corredor} -> {row.corredor_canonico}")

    aforo_m, log_aforo = aggregate_aforo(aforo, comunas)
    pluvio_m, log_pluvio, sin_xy = aggregate_pluviometria(pluvio, comunas, estaciones)
    tv_m, log_tv = aggregate_tiempos(tv, pesos)
    log_sini = {
        "archivo": "siniestralidad_clean.parquet",
        "hoja": "ya_agregado",
        "schema": "comuna_mes",
        "filas_leidas": int(len(sini)),
        "filas_validas": int(len(sini)),
        "filas_descartadas": 0,
        "motivos": {},
    }

    integrado = integrate(sini, aforo_m, pluvio_m, tv_m)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    parquet_path = assert_not_raw_output(OUT_PARQUET)
    write_parquet(integrado, parquet_path)
    write_log([log_aforo, log_pluvio, log_tv, log_sini], assert_not_raw_output(OUT_LOG))
    revisar.to_csv(assert_not_raw_output(OUT_REVISAR), index=False, encoding="utf-8-sig")
    sin_xy.to_csv(assert_not_raw_output(OUT_SIN_XY), index=False, encoding="utf-8-sig")
    print(f"Escrito {parquet_path} ({len(integrado)} filas)")
    print(f"Estaciones pluvio sin coordenada: {len(sin_xy)}")
    print(f"Corredores a revisar: {OUT_REVISAR}")
    return integrado


if __name__ == "__main__":
    run()
