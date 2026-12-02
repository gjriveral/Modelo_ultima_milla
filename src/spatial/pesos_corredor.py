"""Pesos corredor→comuna desde geometria vial real (reemplaza incluir=0/1).

Fuente usada (preferencia 1, oficial y descargable):
  Geomedellin / Secretaria de Movilidad — capa "Segmento Vial - Flujo"
  REST: transporte/VA_SIGMOV_Segmentovial/MapServer/1
  Campo de nombre: nombre (ej. "Av. El Poblado >(S)", "Calle 46")
  CRS nativo: EPSG:9377 (MAGNA-SIRGAS Origen-Nacional)
  https://www.medellin.gov.co/servidormapas/rest/services/transporte/VA_SIGMOV_Segmentovial/MapServer/1

No se uso:
  - Eje de nomenclatura (VM_Transporte/0): name es tramo catastral
    ("43A-CL 14 SUR"), peor para emparejar nombres de TV.
  - OSM / osmnx: la capa oficial respondio y es descargable.

Emparejamiento: exacto sobre nombre normalizado; si no, rapidfuzz.ratio >= 85
con restriccion de tipo+numero de via. Ejes N/S o E/O del mismo tramo se
agrupan. Sin geometria → data/interim/corredores_sin_geometria.csv.

Salidas (nunca bajo RAW_DATA_DIR):
  src/spatial/corredores_comuna_pesos.csv
  data/interim/corredores_sin_geometria.csv
  data/interim/corredores_match_geometria.csv
  data/interim/fuente_geometria_corredores.txt
  reports/tables/qa_pesos_vs_manual.csv
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import geopandas as gpd
import pandas as pd
from rapidfuzz import fuzz
from shapely.geometry import GeometryCollection, LineString, MultiLineString
from shapely.ops import unary_union

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.etl.siniestralidad import fold_comuna
from src.spatial.join import CORREDOR_MAP, load_comunas, resolve_comunas_path
from src.utils.config import INTERIM_DIR, TABLES_DIR, assert_not_raw_output

NORMALIZADOS_CSV = _REPO / "src" / "etl" / "corredores_normalizados.csv"
OUT_PESOS = Path(__file__).resolve().parent / "corredores_comuna_pesos.csv"
OUT_SIN_GEOM = INTERIM_DIR / "corredores_sin_geometria.csv"
OUT_MATCH = INTERIM_DIR / "corredores_match_geometria.csv"
OUT_FUENTE = INTERIM_DIR / "fuente_geometria_corredores.txt"
OUT_QA = TABLES_DIR / "qa_pesos_vs_manual.csv"
CACHE_NOMBRES = INTERIM_DIR / "geomedellin_segmento_vial_nombres.parquet"
CACHE_GEOM = INTERIM_DIR / "geomedellin_segmento_vial_matched.geojson"

LAYER_URL = (
    "https://www.medellin.gov.co/servidormapas/rest/services/transporte"
    "/VA_SIGMOV_Segmentovial/MapServer/1"
)
SOURCE_NAME = "Geomedellin Segmento Vial - Flujo (VA_SIGMOV_Segmentovial/1)"
SOURCE_CRS = "EPSG:9377"
PAGE_SIZE = 2000
FUZZY_THRESHOLD = 85
MIN_SHARE = 0.05
HTTP_RETRIES = 3
HTTP_TIMEOUT = 90

# Nombres oficiales de SIGMOV que no coinciden al 85 con el canonico de TV.
# No inventan geometria: solo expanden la busqueda de `nombre`.
OFFICIAL_NAME_ALIASES: dict[str, tuple[str, ...]] = {
    "Avenida Regional": ("Regional Oriental", "Regional Occidental"),
    "Avenida Regional Paralela": ("Regional Paralela", "Paralela Regional"),
    "Avenida Colombia": ("Calle 50 / Colombia", "Calle 50 /Colombia"),
    "Avenida Ferrocarril": ("Av. del Ferrocarril", "Avenida del Ferrocarril"),
}

NOISE_NAME_RE = re.compile(
    r"^(glorieta|salida a|salida|acceso a|acceso|puente|tunel|retorno)\b",
    re.I,
)
DIRECTION_RE = re.compile(
    r"(?:"
    r"\s*>\s*\((?:n|s|e|o|norte|sur|este|oeste)\)"
    r"|\s*>\s*(?:norte|sur|este|oeste|oriente|occidente|noroccidente|suroccidente|nororiente|suroriente)\b"
    r"|\s*\((?:n|s|e|o|norte|sur|este|oeste)\)"
    r"|\s+calzada\s+(?:norte|sur|este|oeste|oriental|occidental|n|s)\b"
    r")\s*$",
    re.I,
)
CALZADA_CANON_RE = re.compile(r"\s+Calzada\s+(norte|sur|este|oeste)$", re.I)
ABBREV_RES = (
    (re.compile(r"\bavda\.?\b", re.I), "avenida"),
    (re.compile(r"\bav\.?\b", re.I), "avenida"),
    (re.compile(r"\bcll?\.?\b", re.I), "calle"),
    (re.compile(r"\bcra\.?\b", re.I), "carrera"),
    (re.compile(r"\bcr\.?\b", re.I), "carrera"),
    (re.compile(r"\bkr\.?\b", re.I), "carrera"),
    (re.compile(r"\baut\.?\b", re.I), "autopista"),
    (re.compile(r"\bdg\.?\b", re.I), "diagonal"),
    (re.compile(r"\btv\.?\b", re.I), "transversal"),
)
VIA_TOKEN_RE = re.compile(
    r"\b(calle|carrera|avenida|autopista|diagonal|transversal|circular)\s+(\d+[a-z]*)\b"
)
SAN_JUAN_AXIS = "Avenida San Juan / Calle 44"

FUENTE_TXT = """fuente={source}
url={url}
alternativa_descartada=Eje de nomenclatura (VM_Transporte/0); OSM/osmnx no se uso
crs_nativo={crs}
umbral_fuzzy={fuzzy}
min_length_share={min_share}
nota=Segmento Vial - Flujo de Secretaria de Movilidad. Campo nombre.
"""


def normalize_via_name(value: object) -> str:
    """Minúsculas sin acento, Av./Cl./Cr. → avenida/calle/carrera, sin sentido."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = fold_comuna(str(value))
    text = DIRECTION_RE.sub("", text)
    text = text.replace(">", " ").replace("(", " ").replace(")", " ")
    for pattern, repl in ABBREV_RES:
        text = pattern.sub(repl, text)
    text = re.sub(r"[^\w\s-]", " ", text)
    text = re.sub(r"[-_]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def physical_axis(canonical: str) -> str:
    """Agrupa calzadas N/S o E/O del mismo eje fisico."""
    name = CALZADA_CANON_RE.sub("", str(canonical).strip())
    if name in {"Avenida San Juan", "Calle 44 - San Juan"}:
        return SAN_JUAN_AXIS
    return name


def load_canonical_corredores(path: Path = NORMALIZADOS_CSV) -> pd.DataFrame:
    table = pd.read_csv(path, encoding="utf-8-sig")
    table["canonical_name"] = table["canonical_name"].astype(str).str.strip()
    table["eje_fisico"] = table["canonical_name"].map(physical_axis)
    return table


def _is_bare_street(normalized: str) -> bool:
    token = via_token(normalized)
    return bool(token) and normalized == f"{token[0]} {token[1]}"


def search_keys(canonical: str) -> list[str]:
    """Nombre completo y topónimo. No usa 'calle 46' suelta si hay alias (Bombona)."""
    folded = normalize_via_name(canonical)
    if not folded:
        return []
    keys = [folded]
    raw = re.sub(r"\s+", " ", str(canonical).strip())
    if " - " in raw:
        left, right = raw.split(" - ", 1)
        norm_right = normalize_via_name(right)
        if norm_right and norm_right not in keys:
            keys.append(norm_right)
        norm_left = normalize_via_name(left)
        if norm_left and norm_left not in keys and not _is_bare_street(norm_left):
            keys.append(norm_left)
    return keys


def via_token(normalized: str) -> tuple[str, str] | None:
    match = VIA_TOKEN_RE.search(normalized or "")
    if not match:
        return None
    return match.group(1), match.group(2)


def is_noise_name(nombre: str) -> bool:
    stripped = DIRECTION_RE.sub("", str(nombre or "")).strip()
    return bool(NOISE_NAME_RE.match(stripped))


def tokens_compatible(query: str, candidate: str) -> bool:
    """Si ambos tienen tipo+numero de via, deben coincidir (calle 46 ≠ 46a)."""
    left = via_token(query)
    right = via_token(candidate)
    if left is None or right is None:
        return True
    return left == right


def _best_fuzzy(keys: list[str], candidate: str) -> float:
    return max((fuzz.ratio(key, candidate) for key in keys), default=0.0)


def match_names(
    axis_keys: list[str],
    unique_names: list[str],
    aliases: tuple[str, ...] = (),
) -> list[dict[str, object]]:
    """Exacto, alias oficial, luego fuzzy >= 85. Descarta glorietas/salidas."""
    usable = [n for n in unique_names if n and not is_noise_name(n)]
    norms = {n: normalize_via_name(n) for n in usable}
    alias_norms = {normalize_via_name(a) for a in aliases if normalize_via_name(a)}
    key_set = {k for k in axis_keys if k}

    hits: list[dict[str, object]] = []
    seen: set[str] = set()

    def add(nombre: str, metodo: str, score: float) -> None:
        if nombre in seen:
            return
        seen.add(nombre)
        hits.append({"sigmov_nombre": nombre, "metodo": metodo, "score": float(score)})

    for nombre, norm in norms.items():
        if not norm:
            continue
        if norm in key_set:
            add(nombre, "exacto", 100.0)
            continue
        if norm in alias_norms:
            add(nombre, "alias_oficial", 100.0)

    for nombre, norm in norms.items():
        if not norm:
            continue
        if not all(tokens_compatible(key, norm) for key in key_set):
            continue
        score = _best_fuzzy(list(key_set), norm)
        if score >= FUZZY_THRESHOLD:
            add(nombre, "fuzzy", score)
    return hits


def group_axis_keys(canon_table: pd.DataFrame) -> dict[str, dict[str, object]]:
    grouped: dict[str, dict[str, object]] = {}
    for eje, grp in canon_table.groupby("eje_fisico", sort=False):
        members = sorted(set(grp["canonical_name"].tolist()))
        keys: list[str] = []
        for name in members:
            for key in search_keys(name):
                if key not in keys:
                    keys.append(key)
        aliases: list[str] = []
        for name in members:
            aliases.extend(OFFICIAL_NAME_ALIASES.get(name, ()))
        grouped[str(eje)] = {
            "miembros": members,
            "keys": keys,
            "aliases": tuple(dict.fromkeys(aliases)),
        }
    return grouped


def _http_json(url: str) -> dict:
    last_error: Exception | None = None
    request = urllib.request.Request(url, headers={"User-Agent": "pasantia-ultima-milla/0.1"})
    for attempt in range(1, HTTP_RETRIES + 1):
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as resp:
                payload = resp.read().decode("utf-8")
            data = json.loads(payload)
            if "error" in data:
                raise RuntimeError(f"ArcGIS error: {data['error']}")
            return data
        except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(attempt * 2)
    raise RuntimeError(f"No se pudo consultar {url}: {last_error}") from last_error


def download_layer_names(layer_url: str = LAYER_URL, cache: Path = CACHE_NOMBRES) -> pd.DataFrame:
    if cache.exists():
        return pd.read_parquet(cache)

    rows: list[dict[str, object]] = []
    offset = 0
    while True:
        params = {
            "where": "nombre IS NOT NULL",
            "outFields": "nombre,jerarquia_op,objectid",
            "returnGeometry": "false",
            "resultOffset": str(offset),
            "resultRecordCount": str(PAGE_SIZE),
            "f": "json",
        }
        data = _http_json(f"{layer_url}/query?{urllib.parse.urlencode(params)}")
        features = data.get("features") or []
        for feat in features:
            attrs = feat.get("attributes") or {}
            nombre = attrs.get("nombre")
            if not nombre:
                continue
            rows.append(
                {
                    "objectid": attrs.get("objectid"),
                    "nombre": str(nombre),
                    "jerarquia_op": attrs.get("jerarquia_op"),
                }
            )
        if len(features) < PAGE_SIZE or not data.get("exceededTransferLimit"):
            if len(features) < PAGE_SIZE:
                break
        offset += PAGE_SIZE
        if offset > 200_000:
            break
        print(f"  nombres SIGMOV offset={offset} acumulados={len(rows)}")

    table = pd.DataFrame(rows)
    cache.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(assert_not_raw_output(cache), index=False)
    return table


def _sql_in(values: list[str], field: str = "nombre") -> str:
    escaped = [v.replace("'", "''") for v in values]
    joined = ",".join(f"'{v}'" for v in escaped)
    return f"{field} IN ({joined})"


def download_geometries_for_names(
    nombres: list[str],
    layer_url: str = LAYER_URL,
    cache: Path = CACHE_GEOM,
) -> gpd.GeoDataFrame:
    wanted = sorted({n for n in nombres if n})
    if cache.exists():
        cached = gpd.read_file(cache)
        have = set(cached["nombre"].astype(str)) if not cached.empty else set()
        if have >= set(wanted):
            return cached.loc[cached["nombre"].astype(str).isin(wanted)].copy()

    frames: list[gpd.GeoDataFrame] = []
    batch_size = 25
    print(f"  descargando geometria de {len(wanted)} nombres SIGMOV")
    for i in range(0, len(wanted), batch_size):
        batch = wanted[i : i + batch_size]
        offset = 0
        while True:
            params = {
                "where": _sql_in(batch),
                "outFields": "nombre,jerarquia_op,objectid",
                "returnGeometry": "true",
                "outSR": "9377",
                "resultOffset": str(offset),
                "resultRecordCount": str(PAGE_SIZE),
                "f": "geojson",
            }
            data = _http_json(f"{layer_url}/query?{urllib.parse.urlencode(params)}")
            features = data.get("features") or []
            if features:
                frames.append(gpd.GeoDataFrame.from_features(features, crs=SOURCE_CRS))
            if len(features) < PAGE_SIZE:
                break
            offset += PAGE_SIZE

    if not frames:
        return gpd.GeoDataFrame(columns=["nombre", "jerarquia_op", "objectid", "geometry"], crs=SOURCE_CRS)

    gdf = pd.concat(frames, ignore_index=True)
    gdf = gpd.GeoDataFrame(gdf, geometry="geometry", crs=SOURCE_CRS)
    gdf = gdf.drop_duplicates(subset=["objectid"]) if "objectid" in gdf.columns else gdf
    cache.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(assert_not_raw_output(cache), driver="GeoJSON")
    return gdf


def as_linework(geom):
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type in {"LineString", "MultiLineString"}:
        return geom
    if isinstance(geom, GeometryCollection):
        lines = [g for g in geom.geoms if g.geom_type in {"LineString", "MultiLineString"}]
        if not lines:
            return None
        return unary_union(lines)
    return None


def dissolve_segments(geoms) -> LineString | MultiLineString | None:
    valid = [g for g in geoms if g is not None and not g.is_empty]
    if not valid:
        return None
    return as_linework(unary_union(valid))


def intersect_comunas(
    line,
    comunas: gpd.GeoDataFrame,
    min_share: float = MIN_SHARE,
) -> pd.DataFrame:
    """length_share = longitud_en_comuna / longitud_total (geometria disuelta)."""
    if line is None or line.is_empty:
        return pd.DataFrame(
            columns=["comuna_codigo", "comuna_nombre", "length_share", "length_km_en_comuna", "length_km_total"]
        )
    total_m = float(line.length)
    if total_m <= 0:
        return pd.DataFrame(
            columns=["comuna_codigo", "comuna_nombre", "length_share", "length_km_en_comuna", "length_km_total"]
        )
    rows = []
    for _, com in comunas.iterrows():
        inter = as_linework(line.intersection(com.geometry))
        if inter is None or inter.is_empty:
            continue
        leng_m = float(inter.length)
        share = leng_m / total_m
        if share < min_share:
            continue
        rows.append(
            {
                "comuna_codigo": int(com["comuna_codigo"]),
                "comuna_nombre": str(com["comuna"]),
                "length_share": share,
                "length_km_en_comuna": leng_m / 1000.0,
                "length_km_total": total_m / 1000.0,
            }
        )
    return pd.DataFrame(rows)


def build_pesos(
    matches: pd.DataFrame,
    segments: gpd.GeoDataFrame,
    comunas: gpd.GeoDataFrame,
    min_share: float = MIN_SHARE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    comunas_m = comunas.to_crs(SOURCE_CRS)
    peso_rows: list[dict[str, object]] = []
    sin_rows: list[dict[str, object]] = []

    for eje, grp in matches.groupby("corredor_canonico", sort=False):
        nombres = set(grp["sigmov_nombre"].astype(str))
        subset = segments.loc[segments["nombre"].astype(str).isin(nombres)]
        line = dissolve_segments(subset.geometry.tolist()) if not subset.empty else None
        if line is None:
            sin_rows.append(
                {
                    "corredor_canonico": eje,
                    "motivo": "nombres_emparejados_sin_geometria",
                    "nombres_sigmov": "; ".join(sorted(nombres)),
                }
            )
            continue
        shares = intersect_comunas(line, comunas_m, min_share=min_share)
        if shares.empty:
            sin_rows.append(
                {
                    "corredor_canonico": eje,
                    "motivo": "sin_interseccion_comuna_ge_5pct",
                    "nombres_sigmov": "; ".join(sorted(nombres)),
                }
            )
            continue
        for rec in shares.to_dict(orient="records"):
            rec["corredor_canonico"] = eje
            peso_rows.append(rec)

    pesos = pd.DataFrame(peso_rows)
    if pesos.empty:
        pesos = pd.DataFrame(
            columns=[
                "corredor_canonico",
                "comuna_codigo",
                "comuna_nombre",
                "length_share",
                "length_km_en_comuna",
                "length_km_total",
            ]
        )
    else:
        pesos = pesos[
            [
                "corredor_canonico",
                "comuna_codigo",
                "comuna_nombre",
                "length_share",
                "length_km_en_comuna",
                "length_km_total",
            ]
        ]
        pesos = pesos.sort_values(
            ["corredor_canonico", "length_share"], ascending=[True, False]
        ).reset_index(drop=True)
    return pesos, pd.DataFrame(sin_rows)


def compare_vs_manual(pesos: pd.DataFrame, manual: pd.DataFrame, axis_of: dict[str, str]) -> pd.DataFrame:
    alta = manual.loc[pd.to_numeric(manual["incluir"], errors="coerce").fillna(0).astype(int) == 1].copy()
    if pesos.empty:
        dominant = pd.DataFrame(columns=["corredor_canonico", "comuna_codigo", "comuna_nombre", "length_share"])
    else:
        dominant = (
            pesos.sort_values("length_share", ascending=False)
            .groupby("corredor_canonico", as_index=False)
            .first()[["corredor_canonico", "comuna_codigo", "comuna_nombre", "length_share"]]
        )
    dom_map = dominant.set_index("corredor_canonico")

    rows = []
    for rec in alta.to_dict(orient="records"):
        nombre = str(rec["corredor"]).strip()
        eje = axis_of.get(nombre, physical_axis(nombre))
        if eje in dom_map.index:
            com_p = int(dom_map.loc[eje, "comuna_codigo"])
            nom_p = str(dom_map.loc[eje, "comuna_nombre"])
            share = float(dom_map.loc[eje, "length_share"])
            nota = ""
            coincide = int(com_p == int(rec["comuna_codigo"]))
        else:
            com_p = pd.NA
            nom_p = ""
            share = pd.NA
            coincide = 0
            nota = "sin_peso_geometria"
        rows.append(
            {
                "corredor_manual": nombre,
                "corredor_canonico": eje,
                "comuna_manual": rec["comuna"],
                "comuna_codigo_manual": int(rec["comuna_codigo"]),
                "comuna_dominante_pesos": nom_p,
                "comuna_codigo_dominante": com_p,
                "length_share_dominante": share,
                "coincide": coincide,
                "nota": nota,
            }
        )
    return pd.DataFrame(rows)


def match_all_axes(canon_table: pd.DataFrame, unique_names: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    grouped = group_axis_keys(canon_table)
    match_rows: list[dict[str, object]] = []
    sin_rows: list[dict[str, object]] = []
    for eje, info in grouped.items():
        hits = match_names(info["keys"], unique_names, aliases=info["aliases"])
        if not hits:
            sin_rows.append(
                {
                    "corredor_canonico": eje,
                    "motivo": "sin_nombre_candidato",
                    "nombres_sigmov": "",
                    "miembros": "; ".join(info["miembros"]),
                }
            )
            continue
        for hit in hits:
            match_rows.append(
                {
                    "corredor_canonico": eje,
                    "miembros": "; ".join(info["miembros"]),
                    **hit,
                }
            )
    return pd.DataFrame(match_rows), pd.DataFrame(sin_rows)


def write_fuente(path: Path = OUT_FUENTE) -> Path:
    target = assert_not_raw_output(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        FUENTE_TXT.format(
            source=SOURCE_NAME,
            url=LAYER_URL,
            crs=SOURCE_CRS,
            fuzzy=FUZZY_THRESHOLD,
            min_share=MIN_SHARE,
        ),
        encoding="utf-8",
    )
    return target


def run(refresh: bool = False) -> dict[str, Path]:
    if refresh:
        for cache in (CACHE_NOMBRES, CACHE_GEOM):
            if cache.exists():
                cache.unlink()

    canon = load_canonical_corredores()
    axis_of = dict(zip(canon["canonical_name"], canon["eje_fisico"], strict=True))
    names_table = download_layer_names()
    unique_names = sorted(names_table["nombre"].dropna().astype(str).unique())

    matches, sin_nombre = match_all_axes(canon, unique_names)
    wanted = sorted(matches["sigmov_nombre"].astype(str).unique()) if not matches.empty else []
    segments = download_geometries_for_names(wanted) if wanted else gpd.GeoDataFrame(geometry=[], crs=SOURCE_CRS)

    comunas = load_comunas(resolve_comunas_path())
    pesos, sin_geom_extra = build_pesos(matches, segments, comunas) if not matches.empty else (
        pd.DataFrame(
            columns=[
                "corredor_canonico",
                "comuna_codigo",
                "comuna_nombre",
                "length_share",
                "length_km_en_comuna",
                "length_km_total",
            ]
        ),
        pd.DataFrame(),
    )

    sin_geom = pd.concat([sin_nombre, sin_geom_extra], ignore_index=True) if not sin_nombre.empty or not sin_geom_extra.empty else pd.DataFrame(
        columns=["corredor_canonico", "motivo", "nombres_sigmov", "miembros"]
    )
    # Un eje con pesos no debe quedar en sin_geometria.
    if not pesos.empty and not sin_geom.empty:
        sin_geom = sin_geom.loc[~sin_geom["corredor_canonico"].isin(set(pesos["corredor_canonico"]))]

    manual = pd.read_csv(CORREDOR_MAP, encoding="utf-8-sig")
    qa = compare_vs_manual(pesos, manual, axis_of)

    for path, frame in (
        (OUT_PESOS, pesos),
        (OUT_SIN_GEOM, sin_geom),
        (OUT_MATCH, matches),
        (OUT_QA, qa),
    ):
        target = assert_not_raw_output(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(target, index=False, encoding="utf-8-sig")
    write_fuente()
    return {
        "pesos": OUT_PESOS,
        "sin_geometria": OUT_SIN_GEOM,
        "match": OUT_MATCH,
        "qa": OUT_QA,
        "fuente": OUT_FUENTE,
    }


def main() -> None:
    paths = run()
    pesos = pd.read_csv(paths["pesos"], encoding="utf-8-sig")
    sin_g = pd.read_csv(paths["sin_geometria"], encoding="utf-8-sig")
    qa = pd.read_csv(paths["qa"], encoding="utf-8-sig")
    n_ejes = pesos["corredor_canonico"].nunique() if not pesos.empty else 0
    n_comunas = pesos["comuna_codigo"].nunique() if not pesos.empty else 0
    print(f"Fuente: {SOURCE_NAME}")
    print(f"Ejes con peso: {n_ejes} | comunas cubiertas: {n_comunas} | filas: {len(pesos)}")
    print(f"Sin geometria: {len(sin_g)} -> {paths['sin_geometria']}")
    if not qa.empty:
        n_disc = int((qa["coincide"] == 0).sum())
        print(f"QA 18 incluir=1: {int(qa['coincide'].sum())} coinciden, {n_disc} discrepancias -> {paths['qa']}")
        if n_disc:
            print(qa.loc[qa["coincide"] == 0].to_string(index=False))


if __name__ == "__main__":
    main()
