"""ESDA sobre el panel comuna-mes: Queen, Moran global y LISA.

Entradas:
  data/processed/comuna_mes_integrado.parquet
  shapefile/GeoJSON de comunas (misma ruta que src/spatial/join.py)

La I de Moran y LISA son transversales. El panel se colapsa a una fila
por comuna:

- indice_congestion_p85: media de indice_congestion_p85_media
- tasa_siniestralidad: 10000 * sum(n_siniestros) / sum(tpd_suma)
  en meses con ambos datos y TPD > 0 (siniestros por 10.000 veh-dia).
  Comunas sin TPD quedan NaN (no se imputan) y salen como Sin dato.

La matriz Queen se construye sobre TODAS las comunas. Para cada variable
se restringe W a las unidades con valor (libpysal.weights.Queen sobre
ese subconjunto) para no inventar ceros.

Clasificacion LISA (p_sim < 0.05, 999 permutaciones):
  HH, LL, HL, LH, NS. Isla = sin vecinos Queen.

Salidas (nunca bajo RAW_DATA_DIR):
  reports/figures/lisa_map.png          (300 dpi, dos paneles)
  data/processed/esda_lisa.parquet
  data/processed/esda_log.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from esda.moran import Moran, Moran_Local
from libpysal.weights import Queen
from matplotlib.patches import Patch

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.spatial.join import load_comunas, resolve_comunas_path
from src.utils.config import FIGURES_DIR, PROCESSED_DIR, assert_not_raw_output

PANEL_PATH = PROCESSED_DIR / "comuna_mes_integrado.parquet"
OUT_LISA = PROCESSED_DIR / "esda_lisa.parquet"
OUT_LOG = PROCESSED_DIR / "esda_log.csv"
OUT_MAP = FIGURES_DIR / "lisa_map.png"

CONGESTION_COL = "indice_congestion_p85_media"
TASA_ESCALA = 10_000
LISA_ALPHA = 0.05
PERMUTATIONS = 999
MIN_N_MORAN = 4
MIN_N_INTERPRET = 8
MAP_DPI = 300
MAP_CRS = "EPSG:3116"

LISA_LABELS = {
    1: "HH",
    2: "LH",
    3: "LL",
    4: "HL",
}
LISA_COLORS = {
    "HH": "#d73027",
    "LL": "#4575b4",
    "HL": "#fc8d59",
    "LH": "#91bfdb",
    "NS": "#e0e0e0",
    "Isla": "#f7f7f7",
    "Sin dato": "#ffffff",
}
LISA_ORDER = ("HH", "LL", "HL", "LH", "NS", "Isla", "Sin dato")

MISSING_PANEL_MSG = (
    "No existe {path}. Ejecuta primero src/spatial/join.py. "
    "No se escribe lisa_map.png hasta que el panel exista."
)


def require_panel_path(path: Path | None = None) -> Path:
    target = path or PANEL_PATH
    if not target.exists():
        raise FileNotFoundError(MISSING_PANEL_MSG.format(path=target))
    return target


def aggregate_comuna(panel: pd.DataFrame) -> pd.DataFrame:
    """Una fila por comuna: congestion p85 media y tasa siniestros/TPD."""
    work = panel.copy()
    work["comuna_codigo"] = pd.to_numeric(work["comuna_codigo"], errors="coerce")
    work = work.loc[work["comuna_codigo"].notna()].copy()
    work["comuna_codigo"] = work["comuna_codigo"].astype(int)

    cong = (
        work.groupby("comuna_codigo", as_index=False)[CONGESTION_COL]
        .mean()
        .rename(columns={CONGESTION_COL: "indice_congestion_p85"})
    )

    both = work.loc[
        work["n_siniestros"].notna()
        & work["tpd_suma"].notna()
        & (pd.to_numeric(work["tpd_suma"], errors="coerce") > 0)
    ].copy()
    if both.empty:
        tasa = pd.DataFrame(columns=["comuna_codigo", "tasa_siniestralidad", "n_meses_tasa"])
    else:
        grouped = both.groupby("comuna_codigo", as_index=False).agg(
            n_siniestros=("n_siniestros", "sum"),
            tpd_suma=("tpd_suma", "sum"),
            n_meses_tasa=("mes", "size"),
        )
        grouped["tasa_siniestralidad"] = (
            TASA_ESCALA * grouped["n_siniestros"] / grouped["tpd_suma"]
        )
        tasa = grouped[["comuna_codigo", "tasa_siniestralidad", "n_meses_tasa"]]

    names = (
        work.dropna(subset=["comuna"])
        .drop_duplicates("comuna_codigo")[["comuna_codigo", "comuna", "comuna_tipo"]]
    )
    out = names.merge(cong, on="comuna_codigo", how="left").merge(tasa, on="comuna_codigo", how="left")
    return out


def queen_weights(gdf: gpd.GeoDataFrame, id_col: str = "comuna_codigo") -> Queen:
    """Matriz Queen sobre el GeoDataFrame (ids = comuna_codigo)."""
    if gdf.empty:
        raise ValueError("No hay geometrias para construir la matriz Queen.")
    frame = gdf.reset_index(drop=True)
    try:
        return Queen.from_dataframe(frame, ids=id_col, silence_warnings=True)
    except TypeError:
        return Queen.from_dataframe(frame, ids=list(frame[id_col]), silence_warnings=True)


def restrict_weights(gdf: gpd.GeoDataFrame, ids: list[int]) -> Queen:
    """Queen solo entre unidades con valor. No se imputan vecinas faltantes."""
    keep = set(int(i) for i in ids)
    sub = gdf.loc[gdf["comuna_codigo"].isin(keep)].copy()
    return queen_weights(sub)


def classify_lisa(quad: int, p_sim: float, alpha: float = LISA_ALPHA) -> str:
    if not np.isfinite(p_sim) or p_sim >= alpha:
        return "NS"
    return LISA_LABELS.get(int(quad), "NS")


def moran_global(values: pd.Series, w: Queen, permutations: int = PERMUTATIONS) -> dict[str, float]:
    aligned = values.reindex(list(w.neighbors.keys()))
    if aligned.isna().any():
        raise ValueError("Hay NaN en la serie alineada a W; restringe pesos antes.")
    y = aligned.to_numpy(dtype=float)
    np.random.seed(42)
    mi = Moran(y, w, permutations=permutations)
    return {
        "I": float(mi.I),
        "EI": float(mi.EI),
        "p_sim": float(mi.p_sim),
        "z_sim": float(mi.z_sim),
        "n": int(len(y)),
    }


def moran_local(
    values: pd.Series,
    w: Queen,
    permutations: int = PERMUTATIONS,
    alpha: float = LISA_ALPHA,
) -> pd.DataFrame:
    ids = list(w.neighbors.keys())
    aligned = values.reindex(ids)
    y = aligned.to_numpy(dtype=float)
    lisa = Moran_Local(y, w, permutations=permutations, seed=42)
    rows = []
    for idx, comuna_id in enumerate(ids):
        n_neigh = int(len(w.neighbors.get(comuna_id, [])))
        if n_neigh == 0:
            cluster = "Isla"
        else:
            cluster = classify_lisa(int(lisa.q[idx]), float(lisa.p_sim[idx]), alpha)
        rows.append(
            {
                "comuna_codigo": comuna_id,
                "valor": float(aligned.iloc[idx]),
                "Ii": float(lisa.Is[idx]),
                "p_sim": float(lisa.p_sim[idx]),
                "cuadrante": int(lisa.q[idx]),
                "cluster": cluster,
                "n_vecinos": n_neigh,
            }
        )
    return pd.DataFrame(rows)


def analyze_variable(
    gdf: gpd.GeoDataFrame,
    values: pd.Series,
    variable: str,
) -> tuple[dict[str, object], pd.DataFrame]:
    valid_ids = [int(i) for i in values.dropna().index]
    n_valid = len(valid_ids)
    meta: dict[str, object] = {
        "variable": variable,
        "n_valid": n_valid,
        "n_sin_dato": int(len(gdf) - n_valid),
    }
    if n_valid < MIN_N_MORAN:
        # I = -1/(n-1) es identico con n=3 y p_sim no es interpretable.
        # Igual se persisten I y p_sim (NaN) en esda_log.csv.
        meta.update(
            {
                "I": np.nan,
                "p_sim": np.nan,
                "EI": np.nan,
                "z_sim": np.nan,
                "n": n_valid,
                "motivo": "n_insuficiente_para_moran",
            }
        )
        empty = pd.DataFrame(
            {
                "comuna_codigo": valid_ids,
                "variable": variable,
                "valor": [float(values.loc[i]) for i in valid_ids],
                "Ii": np.nan,
                "p_sim": np.nan,
                "cuadrante": np.nan,
                "cluster": "Sin dato",
                "n_vecinos": 0,
            }
        )
        return meta, empty

    w = restrict_weights(gdf, valid_ids)
    islands = list(w.islands) if hasattr(w, "islands") else []
    global_stats = moran_global(values.loc[valid_ids], w)
    local = moran_local(values.loc[valid_ids], w)
    local["variable"] = variable
    meta.update(global_stats)
    meta["n_islas"] = int(len(islands))
    meta["fragil"] = n_valid < MIN_N_INTERPRET
    if n_valid < MIN_N_INTERPRET:
        meta["motivo"] = "n_menor_a_8_moran_fragil"
    else:
        meta["motivo"] = "ok"
    return meta, local


def _moran_title(meta: dict[str, object]) -> str:
    i_val = meta.get("I")
    p_val = meta.get("p_sim")
    n_val = meta.get("n_valid")
    if i_val is None or not np.isfinite(float(i_val)):
        return f"n={n_val} (Moran no estimable)"
    return f"I={float(i_val):.3f} p={float(p_val):.3f} n={n_val}"


def write_esda_log(
    path: Path,
    panel_path: Path,
    n_panel: int,
    n_unidades: int,
    queen_n: int,
    queen_aristas: int,
    metas: dict[str, dict[str, object]],
) -> Path:
    """Una fila por variable. I y p_sim siempre (NaN si Moran no es estimable)."""
    rows = []
    for variable, meta in metas.items():
        i_val = meta.get("I")
        p_val = meta.get("p_sim")
        rows.append(
            {
                "archivo": panel_path.name,
                "variable": variable,
                "I": i_val if i_val is not None else np.nan,
                "p_sim": p_val if p_val is not None else np.nan,
                "EI": meta.get("EI", np.nan),
                "z_sim": meta.get("z_sim", np.nan),
                "n_valid": int(meta.get("n_valid", 0)),
                "fragil": int(bool(meta.get("fragil", int(meta.get("n_valid", 0)) < MIN_N_INTERPRET))),
                "n_sin_dato": int(meta.get("n_sin_dato", 0)),
                "n_islas": int(meta.get("n_islas", 0)),
                "motivo": meta.get("motivo", ""),
                "queen_n": queen_n,
                "queen_aristas": queen_aristas,
                "filas_panel": int(n_panel),
                "n_unidades": int(n_unidades),
                "lisa_alpha": LISA_ALPHA,
                "mapa_dpi": MAP_DPI,
            }
        )
    frame = pd.DataFrame(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False, encoding="utf-8-sig")
    return path


def attach_clusters(gdf: gpd.GeoDataFrame, local: pd.DataFrame, variable: str) -> gpd.GeoDataFrame:
    subset = local.loc[local["variable"] == variable, ["comuna_codigo", "cluster", "valor", "p_sim"]]
    out = gdf.merge(subset, on="comuna_codigo", how="left")
    out["cluster"] = out["cluster"].fillna("Sin dato")
    return out


def plot_lisa_map(
    gdf: gpd.GeoDataFrame,
    clusters: dict[str, gpd.GeoDataFrame],
    titles: dict[str, str],
    path: Path,
    dpi: int = MAP_DPI,
) -> Path:
    keys = list(clusters.keys())
    n = max(1, len(keys))
    fig, axes = plt.subplots(1, n, figsize=(6.2 * n, 7.2), dpi=dpi)
    if n == 1:
        axes = [axes]
    for ax, key in zip(axes, keys, strict=True):
        frame = clusters[key].to_crs(MAP_CRS)
        frame["color"] = frame["cluster"].map(LISA_COLORS).fillna(LISA_COLORS["Sin dato"])
        frame.plot(
            ax=ax,
            color=frame["color"],
            edgecolor="#4a4a4a",
            linewidth=0.4,
            missing_kwds=None,
        )
        ax.set_axis_off()
        ax.set_title(titles.get(key, key), fontsize=11)
        handles = [
            Patch(facecolor=LISA_COLORS[lab], edgecolor="#4a4a4a", label=lab)
            for lab in LISA_ORDER
            if lab in set(frame["cluster"])
        ]
        ax.legend(handles=handles, loc="lower left", frameon=True, fontsize=8, title="LISA")
    fig.suptitle("Clusters LISA (Queen, p<0.05)", fontsize=13, y=0.98)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def run() -> tuple[pd.DataFrame, dict[str, dict[str, object]]]:
    panel_path = require_panel_path()
    comunas_path = resolve_comunas_path()
    print(f"Panel: {panel_path}")
    print(f"Comunas: {comunas_path}")

    panel = pd.read_parquet(panel_path)
    comunas = load_comunas(comunas_path)
    attrs = aggregate_comuna(panel)
    gdf = comunas.merge(attrs.drop(columns=["comuna", "comuna_tipo"], errors="ignore"), on="comuna_codigo", how="left")

    w_full = queen_weights(gdf)
    n_edges = int(sum(len(v) for v in w_full.neighbors.values()) / 2)

    cong = gdf.set_index("comuna_codigo")["indice_congestion_p85"]
    tasa = gdf.set_index("comuna_codigo")["tasa_siniestralidad"]
    meta_c, local_c = analyze_variable(gdf, cong, "indice_congestion_p85")
    meta_t, local_t = analyze_variable(gdf, tasa, "tasa_siniestralidad")
    lisa = pd.concat([local_c, local_t], ignore_index=True)

    clusters = {
        "indice_congestion_p85": attach_clusters(gdf, lisa, "indice_congestion_p85"),
        "tasa_siniestralidad": attach_clusters(gdf, lisa, "tasa_siniestralidad"),
    }
    titles = {
        "indice_congestion_p85": f"Congestion p85  {_moran_title(meta_c)}",
        "tasa_siniestralidad": f"Tasa siniestralidad  {_moran_title(meta_t)}",
    }

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    lisa_path = assert_not_raw_output(OUT_LISA)
    lisa.to_parquet(lisa_path, index=False)
    map_path = assert_not_raw_output(OUT_MAP)
    plot_lisa_map(gdf, clusters, titles, map_path, dpi=MAP_DPI)

    write_esda_log(
        path=assert_not_raw_output(OUT_LOG),
        panel_path=panel_path,
        n_panel=len(panel),
        n_unidades=len(gdf),
        queen_n=int(w_full.n),
        queen_aristas=n_edges,
        metas={"indice_congestion_p85": meta_c, "tasa_siniestralidad": meta_t},
    )

    for key, meta in (("congestion", meta_c), ("tasa", meta_t)):
        n_valid = int(meta["n_valid"])
        if n_valid < MIN_N_INTERPRET:
            print(
                f"AVISO: Moran de {key} usa n={n_valid} unidades "
                f"(< {MIN_N_INTERPRET}). I y p_sim son estadisticamente fragiles; "
                "no interpretar como evidencia espacial solida."
            )

    print(
        f"Queen n={w_full.n} aristas={n_edges}. "
        f"Moran congestion I={meta_c.get('I')} p={meta_c.get('p_sim')} ({meta_c.get('motivo')}). "
        f"Moran tasa I={meta_t.get('I')} p={meta_t.get('p_sim')} ({meta_t.get('motivo')}). "
        f"Mapa: {map_path}"
    )
    return lisa, {"indice_congestion_p85": meta_c, "tasa_siniestralidad": meta_t}


if __name__ == "__main__":
    run()
