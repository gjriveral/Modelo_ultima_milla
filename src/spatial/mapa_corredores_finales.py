"""Mapa de los 5 corredores del panel congelado sobre las 21 comunas.

No recalcula pesos ni reentrena. Lee:
  - Datos/comunas_medellin.geojson (limites administrativos)
  - data/interim/geomedellin_segmento_vial_matched.geojson
  - data/interim/corredores_match_geometria.csv (nombres SIGMOV ya emparejados)
  - reports/tables/corredores_finales_resumen.csv (control de consistencia)

Salida: reports/figures/mapa_corredores_finales.png (>= 200 dpi).
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrow, Patch, Rectangle
from mpl_toolkits.axes_grid1.inset_locator import inset_axes

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.spatial.join import load_comunas, resolve_comunas_path
from src.spatial.pesos_corredor import CACHE_GEOM, OUT_MATCH, SOURCE_CRS, dissolve_segments
from src.utils.config import FIGURES_DIR, TABLES_DIR, assert_not_raw_output

OUT_MAP = FIGURES_DIR / "mapa_corredores_finales.png"
RESUMEN = TABLES_DIR / "corredores_finales_resumen.csv"
MAP_CRS = "EPSG:3116"
MAP_DPI = 220
PANEL_CODES = {8, 10, 11, 14, 16}

EJES = [
    "Avenida 33",
    "Avenida Ferrocarril",
    "Avenida Regional",
    "Carrera 43 - Girardot",
    "Carrera 45 - El Palo",
]
# Okabe-Ito (accesible; no usa rojo/verde como unico contraste).
LINE_COLORS = {
    "Avenida 33": "#0072B4",
    "Avenida Ferrocarril": "#E69F00",
    "Avenida Regional": "#56B4E9",
    "Carrera 43 - Girardot": "#CC79A7",
    "Carrera 45 - El Palo": "#332288",
}
LINE_WIDTH = {
    "Avenida 33": 2.3,
    "Avenida Ferrocarril": 2.5,
    "Avenida Regional": 2.3,
    "Carrera 43 - Girardot": 2.6,
    "Carrera 45 - El Palo": 2.6,
}
LABEL_OFFSET = {
    8: (900, 400),
    10: (-200, -700),
    11: (-400, 700),
    14: (200, -900),
    16: (-900, -200),
}
FILL_PANEL = "#9ECAE1"
FILL_OUT = "#F2F2F2"
EDGE_PANEL = "#2C4A6E"
EDGE_OUT = "#8A8A8A"


def load_corridor_lines() -> gpd.GeoDataFrame:
    matches = pd.read_csv(OUT_MATCH, encoding="utf-8-sig")
    segs = gpd.read_file(CACHE_GEOM)
    if segs.crs is None:
        segs = segs.set_crs(SOURCE_CRS)
    else:
        segs = segs.to_crs(SOURCE_CRS)
    rows = []
    for eje in EJES:
        nombres = set(matches.loc[matches["corredor_canonico"] == eje, "sigmov_nombre"].astype(str))
        subset = segs.loc[segs["nombre"].astype(str).isin(nombres)]
        line = dissolve_segments(subset.geometry.tolist())
        if line is None or line.is_empty:
            raise RuntimeError(f"Sin geometria SIGMOV para {eje}: {sorted(nombres)}")
        rows.append(
            {
                "corredor_canonico": eje,
                "nombres_sigmov": "; ".join(sorted(nombres)),
                "n_segmentos": int(len(subset)),
                "length_km": float(line.length) / 1000.0,
                "geometry": line,
            }
        )
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=SOURCE_CRS)


def verify_against_resumen(lines: gpd.GeoDataFrame) -> pd.DataFrame:
    resumen = pd.read_csv(RESUMEN, encoding="utf-8-sig")
    rows = []
    for eje in EJES:
        drawn = float(lines.loc[lines["corredor_canonico"] == eje, "length_km"].iloc[0])
        ref = resumen.loc[resumen["corredor_canonico"] == eje]
        declared_total = float(ref["length_km_total"].iloc[0])
        delta = drawn - declared_total
        rows.append(
            {
                "corredor_canonico": eje,
                "length_km_dibujada": drawn,
                "length_km_resumen": declared_total,
                "delta_km": delta,
                "coincide_1m": abs(delta) < 0.001,
                "n_comunas_resumen": int(ref["comuna_codigo"].nunique()),
                "comunas": "; ".join(
                    f"{int(r.comuna_codigo)} {r.comuna_nombre} ({r.length_share:.3f})"
                    for r in ref.itertuples()
                ),
            }
        )
    return pd.DataFrame(rows)


def add_north_arrow(ax) -> None:
    xmin, xmax = ax.get_xlim()
    ymin, ymax = ax.get_ylim()
    x = xmin + 0.08 * (xmax - xmin)
    y = ymin + 0.88 * (ymax - ymin)
    length = 0.07 * (ymax - ymin)
    ax.add_patch(
        FancyArrow(
            x,
            y - length * 0.15,
            0,
            length,
            width=length * 0.18,
            head_width=length * 0.55,
            head_length=length * 0.38,
            length_includes_head=True,
            color="#1a1a1a",
            zorder=6,
        )
    )
    ax.text(x, y + length * 1.12, "N", ha="center", va="bottom", fontsize=11, fontweight="bold", zorder=6)


def add_scale_bar(ax, length_m: float = 5000.0) -> None:
    xmin, xmax = ax.get_xlim()
    ymin, ymax = ax.get_ylim()
    tick = 0.012 * (ymax - ymin)
    x0 = xmin + 0.08 * (xmax - xmin)
    y0 = ymin + 0.07 * (ymax - ymin)
    ax.plot([x0, x0 + length_m], [y0, y0], color="#1a1a1a", lw=2.2, solid_capstyle="butt", zorder=6)
    ax.plot([x0, x0], [y0 - tick, y0 + tick], color="#1a1a1a", lw=1.3, zorder=6)
    ax.plot([x0 + length_m, x0 + length_m], [y0 - tick, y0 + tick], color="#1a1a1a", lw=1.3, zorder=6)
    label = f"{length_m / 1000:.0f} km"
    ax.text(x0 + length_m / 2, y0 + 1.6 * tick, label, ha="center", va="bottom", fontsize=8, zorder=6)


def _draw_layers(ax, outside, panel, lin, line_width_scale: float = 1.0, labels: bool = False) -> None:
    outside.plot(ax=ax, facecolor=FILL_OUT, edgecolor=EDGE_OUT, linewidth=0.45, zorder=1)
    panel.plot(ax=ax, facecolor=FILL_PANEL, edgecolor=EDGE_PANEL, linewidth=0.9, zorder=2)
    for eje in EJES:
        lin.loc[lin["corredor_canonico"] == eje].plot(
            ax=ax,
            color=LINE_COLORS[eje],
            linewidth=LINE_WIDTH[eje] * line_width_scale,
            zorder=4,
        )
    if labels:
        for _, rec in panel.iterrows():
            pt = rec.geometry.representative_point()
            dx, dy = LABEL_OFFSET.get(int(rec["comuna_codigo"]), (0, 0))
            ax.annotate(
                str(rec["comuna"]),
                xy=(pt.x, pt.y),
                xytext=(pt.x + dx, pt.y + dy),
                ha="center",
                va="center",
                fontsize=7.0,
                color="#1b3a54",
                zorder=5,
                arrowprops={"arrowstyle": "-", "color": "#5a7a94", "lw": 0.4},
            )


def plot_map(comunas: gpd.GeoDataFrame, lines: gpd.GeoDataFrame, path: Path) -> Path:
    com = comunas.to_crs(MAP_CRS)
    lin = lines.to_crs(MAP_CRS)
    panel = com.loc[com["comuna_codigo"].isin(PANEL_CODES)]
    outside = com.loc[~com["comuna_codigo"].isin(PANEL_CODES)]

    fig, ax = plt.subplots(figsize=(9.4, 10.6), dpi=MAP_DPI)
    _draw_layers(ax, outside, panel, lin, line_width_scale=1.0, labels=False)
    add_north_arrow(ax)
    add_scale_bar(ax, 5000.0)

    minx, miny, maxx, maxy = panel.total_bounds
    pad = 800
    box = (minx - pad, miny - pad, maxx + pad, maxy + pad)
    ax.add_patch(
        Rectangle(
            (box[0], box[1]),
            box[2] - box[0],
            box[3] - box[1],
            fill=False,
            edgecolor="#1a1a1a",
            linewidth=0.8,
            linestyle=(0, (3, 2)),
            zorder=5,
        )
    )

    axins = inset_axes(ax, width="38%", height="34%", loc="upper right", borderpad=0.8)
    _draw_layers(axins, outside, panel, lin, line_width_scale=1.15, labels=True)
    axins.set_xlim(box[0], box[2])
    axins.set_ylim(box[1], box[3])
    axins.set_aspect("equal")
    axins.set_xticks([])
    axins.set_yticks([])
    for spine in axins.spines.values():
        spine.set_color("#1a1a1a")
        spine.set_linewidth(0.9)
    axins.set_title("Detalle del panel", fontsize=8, pad=3)
    add_scale_bar(axins, 2000.0)

    com_handles = [
        Patch(facecolor=FILL_PANEL, edgecolor=EDGE_PANEL, label="Comunas del panel (5)"),
        Patch(facecolor=FILL_OUT, edgecolor=EDGE_OUT, label="Resto de la ciudad (16)"),
    ]
    line_handles = [
        Line2D([0], [0], color=LINE_COLORS[eje], lw=2.4, label=eje) for eje in EJES
    ]
    legend = ax.legend(
        handles=com_handles + line_handles,
        loc="lower right",
        frameon=True,
        fontsize=8,
        title="Leyenda",
        title_fontsize=9,
        borderpad=0.6,
        labelspacing=0.35,
    )
    legend.get_frame().set_linewidth(0.6)
    legend.get_frame().set_edgecolor("#666666")

    ax.set_aspect("equal")
    ax.set_axis_off()
    ax.set_title(
        "Cinco corredores del panel congelado sobre las 21 comunas de Medellín",
        fontsize=11,
        pad=10,
    )
    fig.text(
        0.5,
        0.012,
        "Caso ilustrativo acotado: 5 / 21 unidades. Geometría SIGMOV (EPSG:9377) "
        "reproyectada a EPSG:3116 para la barra de escala. Fuente de límites: "
        "Alcaldía de Medellín, VC_Limite_Politico_Admtivo.",
        ha="center",
        va="bottom",
        fontsize=7.2,
        color="#333333",
    )
    fig.subplots_adjust(left=0.02, right=0.98, top=0.94, bottom=0.06)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(assert_not_raw_output(path), dpi=MAP_DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def comunas_layer_meta(path: Path, raw: gpd.GeoDataFrame) -> dict[str, object]:
    fuentes = sorted({str(v) for v in raw["fuente"].dropna().unique()}) if "fuente" in raw.columns else []
    mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return {
        "path": str(path),
        "crs": str(raw.crs),
        "n": int(len(raw)),
        "fuente_campo": "; ".join(fuentes),
        "mtime_utc": mtime.strftime("%Y-%m-%d"),
        "bytes": int(path.stat().st_size),
        "columnas": list(raw.columns),
    }


def run() -> pd.DataFrame:
    comunas_path = resolve_comunas_path()
    raw = gpd.read_file(comunas_path)
    meta = comunas_layer_meta(comunas_path, raw)
    print(f"Comunas: {comunas_path}")
    print(f"  crs={meta['crs']} n={meta['n']} fuente={meta['fuente_campo']} mtime_utc={meta['mtime_utc']}")

    comunas = load_comunas(comunas_path)
    if set(comunas["comuna_codigo"]) != set(range(1, 17)) | {50, 60, 70, 80, 90}:
        raise RuntimeError(f"Se esperaban 21 unidades; hay {sorted(comunas['comuna_codigo'])}")

    lines = load_corridor_lines()
    check = verify_against_resumen(lines)
    print(check.to_string(index=False))
    if not bool(check["coincide_1m"].all()):
        raise RuntimeError("La geometria dibujada no coincide con length_km_total del resumen.")

    out = plot_map(comunas, lines, OUT_MAP)
    print(f"Escrito {out} dpi={MAP_DPI} display_crs={MAP_CRS}")
    return check


if __name__ == "__main__":
    run()
