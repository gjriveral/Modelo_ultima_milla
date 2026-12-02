"""Auditoria longitud declarada en TDV vs geometria SIGMOV (Bloque A fase 5).

Fuente de la longitud/tramo (no es un catalogo aparte): cada xlsx de
anexoTDV, hoja del mes, columnas
  'ID Corredor', 'Corredor', 'Inicio', 'Fin', 'longitud km'
(alias en src/etl/tiempos_viaje.py: id_corredor, inicio, fin, longitud_km).
Se toma un mes con esquema completo (Octubre 2025) como catalogo; se
verifica que longitud e Inicio/Fin no cambian en Dic 2025.

Regla de agregacion al eje fisico:
  - dos sentidos del mismo id-tramo (mismo {Inicio,Fin} y misma longitud)
    cuentan una sola vez;
  - calzadas / id_corredor con tramo distinto se SUMAN.

Umbral geometria_no_confiable: razon declarada/matcheada fuera de [0.5, 2.0].
"""

from __future__ import annotations

import sys
import urllib.parse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import nearest_points, substring, unary_union

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.etl.tiempos_viaje import (
    ANEXO_REL,
    canonicalize_corredor,
    load_corridor_map,
    map_headers,
)
from src.spatial.pesos_corredor import LAYER_URL, _http_json, _sql_in
from src.spatial.join import load_comunas, resolve_comunas_path
from src.spatial.pesos_corredor import (
    CACHE_GEOM,
    CACHE_NOMBRES,
    MIN_SHARE,
    OUT_MATCH,
    OUT_PESOS,
    OUT_SIN_GEOM,
    SOURCE_CRS,
    dissolve_segments,
    intersect_comunas,
    physical_axis,
)
from src.utils.config import INTERIM_DIR, TABLES_DIR, assert_not_raw_output, require_raw_data_dir
from src.utils.io import read_excel_lazy

CATALOG_XLSX = Path("2025") / "SIMM_PM_2.3.1_GRAL_INF10_Tiempos de viaje Entrega 10_04112025.xlsx"
CATALOG_SHEET = "Octubre 2025"
CHECK_XLSX = Path("2025") / "SIMM_PM_2.3.1_GRAL_INF12_Tiempos de viaje Entrega 12_08012026_V2.xlsx"
CHECK_SHEET = "Diciembre 2025"
OUT_CATALOGO = INTERIM_DIR / "tv_catalogo_tramos.csv"
OUT_AUDIT = TABLES_DIR / "longitud_declarada_vs_matcheada.csv"
RATIO_LO = 0.5
RATIO_HI = 2.0
MOTIVO_LARGO = "longitud_declarada_no_coincide"

ORIENTAL_EJES = ("Av Oriental", "Avenida Oriental")
# Cortes pedidos: San Juan/Calle 44 y Calle 58 / Villanueva.
CUT_KEYS = {
    "calle_44": ("calle 44", "san juan"),
    "calle_58": ("calle 58",),
    "villanueva": ("villanueva",),
}


def _fold(text: object) -> str:
    import unicodedata

    raw = "" if text is None or (isinstance(text, float) and pd.isna(text)) else str(text)
    nfkd = unicodedata.normalize("NFKD", raw.strip().lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def read_tramo_catalog(rel: Path, sheet: str) -> pd.DataFrame:
    path = require_raw_data_dir() / ANEXO_REL / rel
    wb = read_excel_lazy(path)
    try:
        sh = wb[sheet]
        header = next(sh.iter_rows(min_row=1, max_row=1, values_only=True))
        mapped = map_headers(header)
        need = ("corredor", "id_corredor", "inicio", "fin", "longitud_km")
        missing = [k for k in need if k not in mapped]
        if missing:
            raise KeyError(f"{path.name} / {sheet} sin columnas {missing}. Mapeo={mapped}")
        seen: dict[tuple, dict] = {}
        for row in sh.iter_rows(min_row=2, values_only=True):
            name = row[mapped["corredor"]]
            if name is None or str(name).strip() == "":
                continue
            leng = row[mapped["longitud_km"]]
            try:
                leng_f = float(leng)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(leng_f) or leng_f <= 0:
                continue
            key = (
                str(name).strip(),
                str(row[mapped["id_corredor"]]).strip() if row[mapped["id_corredor"]] is not None else "",
                str(row[mapped["inicio"]] or "").strip(),
                str(row[mapped["fin"]] or "").strip(),
                round(leng_f, 3),
            )
            if key in seen:
                seen[key]["n"] += 1
                continue
            seen[key] = {
                "corredor_raw": key[0],
                "id_corredor": key[1],
                "inicio": key[2],
                "fin": key[3],
                "longitud_km_declarada": leng_f,
                "n": 1,
                "archivo": path.name,
                "hoja": sheet,
                "columna_longitud": "longitud km",
                "columna_inicio": "Inicio",
                "columna_fin": "Fin",
            }
    finally:
        wb.close()
    table = pd.DataFrame(seen.values())
    mapping = load_corridor_map()
    table["corredor_canonico_raw"] = table["corredor_raw"].map(lambda n: canonicalize_corredor(n, mapping))
    table["eje_fisico"] = table["corredor_canonico_raw"].map(physical_axis)
    return table


def declared_by_axis(catalog: pd.DataFrame) -> pd.DataFrame:
    """Una longitud por eje: sentidos del mismo nombre no se duplican; calzadas se SUMAN."""
    rows = []
    for eje, grp in catalog.groupby("eje_fisico", sort=False):
        by_id = grp.drop_duplicates(subset=["id_corredor"])
        segs = []
        seen_name_len = set()
        for rec in by_id.itertuples(index=False):
            token = (str(rec.corredor_raw), round(float(rec.longitud_km_declarada), 3))
            if token in seen_name_len:
                continue
            seen_name_len.add(token)
            segs.append(rec)
        declared = float(sum(float(s.longitud_km_declarada) for s in segs))
        rows.append(
            {
                "corredor_canonico": eje,
                "n_tramos_unicos": len(segs),
                "ids_corredor": "; ".join(sorted({str(s.id_corredor) for s in segs})),
                "tramos": " | ".join(f"{s.inicio}↔{s.fin} ({s.longitud_km_declarada} km)" for s in segs),
                "longitud_km_declarada": declared,
                "miembros_raw": "; ".join(sorted(set(grp["corredor_raw"].astype(str)))),
                "fuente_catalogo": f"{grp['archivo'].iloc[0]} / {grp['hoja'].iloc[0]} / columnas Inicio, Fin, longitud km",
            }
        )
    return pd.DataFrame(rows)


def matched_length(pesos: pd.DataFrame) -> pd.DataFrame:
    one = (
        pesos.groupby("corredor_canonico", as_index=False)
        .agg(length_km_total=("length_km_total", "first"), n_comunas=("comuna_codigo", "nunique"))
    )
    return one


def classify_ratio(declared: float, matched: float) -> tuple[float, str]:
    if not np.isfinite(declared) or not np.isfinite(matched) or matched <= 0:
        return float("nan"), "sin_comparacion"
    ratio = declared / matched
    if ratio < RATIO_LO or ratio > RATIO_HI:
        return ratio, "geometria_no_confiable"
    return ratio, "ok"


def _name_hits(series: pd.Series, keys: tuple[str, ...]) -> pd.Series:
    folded = series.astype(str).map(_fold)
    mask = pd.Series(False, index=series.index)
    for key in keys:
        mask = mask | folded.str.contains(key, na=False)
    return mask


def _project_on_line(line: LineString, pt: Point) -> float:
    return float(line.project(pt))


def _as_single_line(geom) -> LineString | None:
    if geom is None or geom.is_empty:
        return None
    if geom.geom_type == "LineString":
        return geom
    if geom.geom_type == "MultiLineString":
        merged = unary_union(geom)
        if merged.geom_type == "LineString":
            return merged
        # toma el componente mas largo
        parts = list(merged.geoms) if merged.geom_type == "MultiLineString" else [merged]
        parts = [p for p in parts if p.geom_type == "LineString"]
        if not parts:
            return None
        return max(parts, key=lambda p: p.length)
    return None


def try_clip_oriental(
    comunas: gpd.GeoDataFrame,
) -> tuple[gpd.GeoDataFrame | None, str]:
    """Recorta Av. Oriental SIGMOV entre las calles de inicio/fin. None si no hay confianza."""
    if not CACHE_GEOM.exists() or not CACHE_NOMBRES.exists():
        return None, "sin_cache_sigmov"
    segs = gpd.read_file(CACHE_GEOM)
    if segs.crs is None:
        segs = segs.set_crs(SOURCE_CRS)
    else:
        segs = segs.to_crs(SOURCE_CRS)
    extra_names = ["Calle 58", "Calle 44", "Calle 44 / San Juan", "Av. San Juan >Oriente", "Av. San Juan >Occidente"]
    try:
        params = {
            "where": _sql_in(extra_names),
            "outFields": "nombre,jerarquia_op,objectid",
            "returnGeometry": "true",
            "outSR": "9377",
            "f": "geojson",
        }
        data = _http_json(f"{LAYER_URL}/query?{urllib.parse.urlencode(params)}")
        feats = data.get("features") or []
        if feats:
            extra = gpd.GeoDataFrame.from_features(feats, crs=SOURCE_CRS)
            segs = pd.concat([segs, extra], ignore_index=True)
            segs = gpd.GeoDataFrame(segs, geometry="geometry", crs=SOURCE_CRS)
            print(f"  cortes extra SIGMOV: {len(extra)} segmentos {sorted(extra['nombre'].astype(str).unique())}")
    except Exception as exc:
        print(f"  no se pudo bajar calles de corte: {type(exc).__name__}: {exc}")
    # geometria Oriental ya matcheada
    oriental = segs.loc[segs["nombre"].astype(str).str.contains("Oriental", case=False, na=False)]
    if oriental.empty:
        return None, "sin_segmentos_oriental_en_cache"
    line = _as_single_line(dissolve_segments(oriental.geometry.tolist()))
    if line is None:
        return None, "no_se_disolvio_oriental"

    # Busca intersecciones por nombre en la capa de nombres (toda SIGMOV cacheada).
    # CACHE_NOMBRES no trae geometria; usamos segmentos matched + nombres de la capa
    # si el parquet de nombres no alcanza, buscamos en segs.
    cut_pts: dict[str, Point] = {}
    for label, keys in CUT_KEYS.items():
        hits = segs.loc[_name_hits(segs["nombre"], keys)]
        if hits.empty:
            continue
        # punto de hits mas cercano a la linea Oriental
        union = unary_union(hits.geometry.tolist())
        _, nearest = nearest_points(line, union)
        cut_pts[label] = nearest

    # Tramo Avenida Oriental: San Juan/Calle 44 ↔ Villanueva
    # Tramo calzadas: Calle 44 ↔ Calle 58
    needed_av = ("calle_44", "villanueva")
    needed_cal = ("calle_44", "calle_58")
    if not all(k in cut_pts for k in needed_av) and not all(k in cut_pts for k in needed_cal):
        return None, f"cortes_insuficientes pts={list(cut_pts)}"

    comunas_m = comunas.to_crs(SOURCE_CRS)
    rows = []
    attempts = []
    if all(k in cut_pts for k in needed_av):
        a = _project_on_line(line, cut_pts["calle_44"])
        b = _project_on_line(line, cut_pts["villanueva"])
        lo, hi = (a, b) if a <= b else (b, a)
        piece = substring(line, lo, hi, normalized=False)
        km = float(piece.length) / 1000.0 if piece is not None and not piece.is_empty else 0.0
        attempts.append(("Avenida Oriental", km, 1.6, piece))
    if all(k in cut_pts for k in needed_cal):
        a = _project_on_line(line, cut_pts["calle_44"])
        b = _project_on_line(line, cut_pts["calle_58"])
        lo, hi = (a, b) if a <= b else (b, a)
        piece = substring(line, lo, hi, normalized=False)
        km = float(piece.length) / 1000.0 if piece is not None and not piece.is_empty else 0.0
        attempts.append(("Av Oriental", km, 2.8, piece))  # este+oeste 1.4+1.4

    usable = []
    for eje, km, declared, geom in attempts:
        ratio = declared / km if km > 0 else float("nan")
        ok = np.isfinite(ratio) and RATIO_LO <= ratio <= RATIO_HI
        print(f"  recorte {eje}: {km:.3f} km vs declarado {declared:.3f} razon={ratio:.3f} ok={ok}")
        if ok and geom is not None and not geom.is_empty:
            shares = intersect_comunas(geom, comunas_m, min_share=MIN_SHARE)
            for rec in shares.to_dict(orient="records"):
                rec["corredor_canonico"] = eje
                rec["fuente_geometria"] = "SIGMOV_recorte_tramo"
                usable.append(rec)
    if not usable:
        return None, "recorte_fuera_de_tolerancia_0.5_2.0"
    return pd.DataFrame(usable), "recorte_ok"


def apply_exclusions(
    audit: pd.DataFrame,
    pesos: pd.DataFrame,
    sin_g: pd.DataFrame,
    clip_rows: pd.DataFrame | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    drop = set(audit.loc[audit["marca"] == "geometria_no_confiable", "corredor_canonico"])
    # Oriental: si no hay recorte usable, se excluyen ambos
    if clip_rows is None or clip_rows.empty:
        drop.update(ORIENTAL_EJES)
    else:
        drop.difference_update(set(clip_rows["corredor_canonico"]))
        pesos = pesos.loc[~pesos["corredor_canonico"].isin(ORIENTAL_EJES)].copy()
        pesos = pd.concat([pesos, clip_rows], ignore_index=True)

    extra = []
    for eje in sorted(drop):
        ev = audit.loc[audit["corredor_canonico"] == eje]
        decl = float(ev["longitud_km_declarada"].iloc[0]) if not ev.empty else float("nan")
        match = float(ev["length_km_matcheada"].iloc[0]) if not ev.empty else float("nan")
        extra.append(
            {
                "corredor_canonico": eje,
                "motivo": MOTIVO_LARGO,
                "nombres_sigmov": "",
                "miembros": ev["miembros_raw"].iloc[0] if not ev.empty else eje,
                "longitud_km_declarada": decl,
                "length_km_matcheada": match,
            }
        )
    pesos = pesos.loc[~pesos["corredor_canonico"].isin(drop)].copy()
    if extra:
        add = pd.DataFrame(extra)
        # alinea columnas
        for col in add.columns:
            if col not in sin_g.columns:
                sin_g[col] = ""
        for col in sin_g.columns:
            if col not in add.columns:
                add[col] = ""
        sin_g = pd.concat([sin_g.loc[~sin_g["corredor_canonico"].isin(drop)], add[sin_g.columns]], ignore_index=True)
    return pesos, sin_g


def run() -> pd.DataFrame:
    print(f"Catalogo TDV: {CATALOG_XLSX} hoja={CATALOG_SHEET} columnas Inicio/Fin/longitud km")
    catalog = read_tramo_catalog(CATALOG_XLSX, CATALOG_SHEET)
    check = read_tramo_catalog(CHECK_XLSX, CHECK_SHEET)
    merged = catalog.merge(
        check[["corredor_raw", "id_corredor", "longitud_km_declarada"]],
        on=["corredor_raw", "id_corredor"],
        how="outer",
        suffixes=("_oct", "_dic"),
    )
    n_diff = int(
        (
            merged["longitud_km_declarada_oct"].notna()
            & merged["longitud_km_declarada_dic"].notna()
            & (merged["longitud_km_declarada_oct"] - merged["longitud_km_declarada_dic"]).abs()
            > 0.05
        ).sum()
    )
    print(f"Tramos catalogo oct={len(catalog)} dic={len(check)} longitudes distintas>50m: {n_diff}")

    OUT_CATALOGO.parent.mkdir(parents=True, exist_ok=True)
    catalog.to_csv(assert_not_raw_output(OUT_CATALOGO), index=False, encoding="utf-8-sig")

    declared = declared_by_axis(catalog)
    pesos = pd.read_csv(OUT_PESOS, encoding="utf-8-sig")
    matched = matched_length(pesos)
    audit = declared.merge(matched, on="corredor_canonico", how="outer")
    audit = audit.rename(columns={"length_km_total": "length_km_matcheada"})
    ratios = audit.apply(
        lambda r: classify_ratio(float(r["longitud_km_declarada"]) if pd.notna(r["longitud_km_declarada"]) else float("nan"),
                                 float(r["length_km_matcheada"]) if pd.notna(r["length_km_matcheada"]) else float("nan")),
        axis=1,
    )
    audit["razon_declarada_sobre_matcheada"] = [r[0] for r in ratios]
    audit["marca"] = [r[1] for r in ratios]
    # ejes en pesos sin catalogo
    audit.loc[audit["longitud_km_declarada"].isna() & audit["length_km_matcheada"].notna(), "marca"] = (
        "sin_longitud_declarada"
    )
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    audit.to_csv(assert_not_raw_output(OUT_AUDIT), index=False, encoding="utf-8-sig")
    print(audit[["corredor_canonico", "longitud_km_declarada", "length_km_matcheada", "razon_declarada_sobre_matcheada", "marca"]].to_string(index=False))

    comunas = load_comunas(resolve_comunas_path())
    print("Intento recorte Oriental...")
    clip_rows, clip_msg = try_clip_oriental(comunas)
    print(f"  recorte: {clip_msg}")

    sin_g = pd.read_csv(OUT_SIN_GEOM, encoding="utf-8-sig")
    pesos2, sin2 = apply_exclusions(audit, pesos, sin_g, clip_rows)
    cols_p = [
        "corredor_canonico",
        "comuna_codigo",
        "comuna_nombre",
        "length_share",
        "length_km_en_comuna",
        "length_km_total",
        "fuente_geometria",
    ]
    pesos2 = pesos2[cols_p].sort_values(["corredor_canonico", "length_share"], ascending=[True, False])
    pesos2.to_csv(assert_not_raw_output(OUT_PESOS), index=False, encoding="utf-8-sig")
    sin2.to_csv(assert_not_raw_output(OUT_SIN_GEOM), index=False, encoding="utf-8-sig")
    print(f"Pesos: {len(pesos2)} filas, {pesos2['corredor_canonico'].nunique()} ejes")
    print(f"Sin geometria: {len(sin2)}")
    return audit


if __name__ == "__main__":
    run()
