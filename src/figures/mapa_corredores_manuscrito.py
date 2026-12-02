"""Mapa de los cinco corredores para el manuscrito (EN y ES).

No recalcula pesos. Separa el segmento homonimo de Avenida Ferrocarril
(objectid 24365) para dibujarlo punteado; la geometria del corredor
principal no se recorta.

Salidas:
  reports/figures/fig2_corridors_map_EN_v3.png
  reports/figures/fig3_corredores_ES_v3.png
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

_fuzz = types.ModuleType("rapidfuzz.fuzz")
_rapid = types.ModuleType("rapidfuzz")
_rapid.fuzz = _fuzz
sys.modules.setdefault("rapidfuzz", _rapid)
sys.modules.setdefault("rapidfuzz.fuzz", _fuzz)

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import font_manager
from matplotlib.ft2font import FT2Font
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
from shapely.geometry import Point, box
from shapely.ops import unary_union

from src.spatial.join import load_comunas, resolve_comunas_path
from src.spatial.mapa_corredores_finales import (
    EDGE_OUT,
    EDGE_PANEL,
    EJES,
    FILL_OUT,
    FILL_PANEL,
    LINE_COLORS,
    LINE_WIDTH,
    MAP_CRS,
    PANEL_CODES,
    add_north_arrow,
    add_scale_bar,
)
from src.spatial.pesos_corredor import CACHE_GEOM, MIN_SHARE, OUT_MATCH, SOURCE_CRS
from src.utils.config import FIGURES_DIR, assert_not_raw_output

WIDTH_MM = 190.0
DPI = 300
PAD_IN = 0.05
# Dos segmentos del mismo nombre pertenecen al corredor si se alcanzan
# saltando huecos de hasta 80 m. Mas de 1 km de separacion es otro tramo.
CONNECT_M = 80.0
HOMONYM_GAP_M = 1000.0
EXPECTED_HOMONYM_ID = 24365

ACCENT = {
    "Belen": "Belén",
    "La America": "La América",
    "San Sebastian de Palmitas": "San Sebastián de Palmitas",
    "San Cristobal": "San Cristóbal",
}

COPY = {
    "en": {
        "inset": "Panel detail",
        "legend": "Legend",
        "panel": "Panel districts (5)",
        "rest": "Rest of the city (16)",
        "homonym": "Same-name segment outside the corridor",
        "note": (
            "Bounded illustrative case: 5 / 21 units. SIGMOV geometry (EPSG:9377) "
            "reprojected to EPSG:3116 for the scale bar.\n"
            "Boundary source: Alcaldía de Medellín, VC_Limite_Politico_Admtivo."
        ),
        "out": FIGURES_DIR / "fig2_corridors_map_EN_v3.png",
    },
    "es": {
        "inset": "Detalle del panel",
        "legend": "Leyenda",
        "panel": "Comunas del panel (5)",
        "rest": "Resto de la ciudad (16)",
        "homonym": "Segmento homónimo fuera del corredor",
        "note": (
            "Caso ilustrativo acotado: 5 / 21 unidades. Geometría SIGMOV (EPSG:9377) "
            "reproyectada a EPSG:3116 para la barra de escala.\n"
            "Fuente de límites: Alcaldía de Medellín, VC_Limite_Politico_Admtivo."
        ),
        "out": FIGURES_DIR / "fig3_corredores_ES_v3.png",
    },
}


def _dejavu() -> str:
    path = font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans"), fallback_to_default=False)
    font = FT2Font(path)
    for ch in "áéíóúñÁÉÍÓÚÑ":
        if font.get_char_index(ord(ch)) == 0:
            raise RuntimeError(f"DejaVu Sans no tiene el glifo {ch!r} ({path})")
    return path


def _clusters(geoms: list) -> list[list[int]]:
    order = sorted(range(len(geoms)), key=lambda i: geoms[i].length, reverse=True)
    used: set[int] = set()
    clusters: list[list[int]] = []
    for i in order:
        if i in used:
            continue
        members = [i]
        used.add(i)
        grew = True
        while grew:
            grew = False
            uni = unary_union([geoms[j] for j in members])
            for k in order:
                if k in used:
                    continue
                if geoms[k].distance(uni) <= CONNECT_M:
                    members.append(k)
                    used.add(k)
                    grew = True
        clusters.append(members)
    clusters.sort(key=lambda m: sum(geoms[i].length for i in m), reverse=True)
    return clusters


def load_parts() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, dict]:
    """Corredor principal y segmento homonimo, en EPSG:9377."""
    matches = pd.read_csv(OUT_MATCH, encoding="utf-8-sig")
    segs = gpd.read_file(CACHE_GEOM)
    segs = segs.set_crs(SOURCE_CRS) if segs.crs is None else segs.to_crs(SOURCE_CRS)
    main_rows = []
    homo_rows = []
    report = {}
    for eje in EJES:
        nombres = set(matches.loc[matches["corredor_canonico"] == eje, "sigmov_nombre"].astype(str))
        sub = segs.loc[segs["nombre"].astype(str).isin(nombres)].copy().reset_index(drop=True)
        geoms = list(sub.geometry)
        clusters = _clusters(geoms)
        main_idx = set(clusters[0])
        main_union = unary_union([geoms[i] for i in clusters[0]])
        # El corredor dibujado en solido incluye los grupos a menos de 1 km.
        for members in clusters[1:]:
            uni = unary_union([geoms[i] for i in members])
            if uni.distance(main_union) <= HOMONYM_GAP_M:
                main_idx.update(members)
        main_union = unary_union([geoms[i] for i in main_idx])
        homo_idx = [i for i in range(len(geoms)) if i not in main_idx and geoms[i].distance(main_union) > HOMONYM_GAP_M]
        main_rows.append({"corredor_canonico": eje, "geometry": unary_union([geoms[i] for i in main_idx])})
        for i in homo_idx:
            homo_rows.append(
                {
                    "corredor_canonico": eje,
                    "objectid": int(sub.loc[i, "objectid"]),
                    "nombre": str(sub.loc[i, "nombre"]),
                    "length_m": float(geoms[i].length),
                    "dist_m": float(geoms[i].distance(main_union)),
                    "geometry": geoms[i],
                }
            )
        all_union = unary_union(geoms)
        report[eje] = {
            "n": int(len(sub)),
            "length_m": float(all_union.length),
            "nombres": sorted(nombres),
        }
    main = gpd.GeoDataFrame(main_rows, geometry="geometry", crs=SOURCE_CRS)
    homo = gpd.GeoDataFrame(homo_rows, geometry="geometry", crs=SOURCE_CRS)
    if homo.empty:
        raise RuntimeError("No aparecio el segmento homonimo.")
    inside = homo.copy()
    report["homonyms"] = inside
    return main, inside, report


def audit_homonym(homo: gpd.GeoDataFrame, comunas: gpd.GeoDataFrame, report: dict) -> dict:
    city = comunas.to_crs(SOURCE_CRS)
    visible = []
    for _, rec in homo.iterrows():
        hits = []
        for _, com in city.iterrows():
            if rec.geometry.intersects(com.geometry):
                hits.append((int(com["comuna_codigo"]), str(com["comuna"])))
        if hits:
            visible.append((rec, hits))
    if len(visible) != 1:
        raise RuntimeError(f"Se esperaba un homonimo dentro del municipio; hay {len(visible)}")
    rec, hits = visible[0]
    if int(rec["objectid"]) != EXPECTED_HOMONYM_ID:
        raise RuntimeError(f"El homonimo visible es {rec['objectid']}, no {EXPECTED_HOMONYM_ID}")
    total_m = report["Avenida Ferrocarril"]["length_m"]
    share = float(rec["length_m"]) / total_m
    info = {
        "objectid": int(rec["objectid"]),
        "nombre": rec["nombre"],
        "length_m": float(rec["length_m"]),
        "dist_m": float(rec["dist_m"]),
        "comunas": hits,
        "share": share,
        "total_m": total_m,
        "entra_ell": True,
        "entra_length_share_propio": share >= MIN_SHARE,
    }
    if hits != [(4, "Aranjuez")]:
        raise RuntimeError(f"El homonimo no cae solo en Aranjuez: {hits}")
    if info["entra_length_share_propio"]:
        raise RuntimeError("El segmento supera el umbral de length_share; no corresponde al resumen.")
    return info


def display_name(raw: str) -> str:
    return ACCENT.get(raw, raw)


def _label_boxes(ax, panel: gpd.GeoDataFrame, roads, ferro) -> list[tuple[float, float, str]]:
    fig = ax.figure
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    pos = ax.get_position()
    aw = pos.width * fig.get_figwidth()
    ah = pos.height * fig.get_figheight()
    need = (y1 - y0) / (x1 - x0)
    if ah / aw > need:
        ah = aw * need
    else:
        aw = ah / need
    per_in_x = (x1 - x0) / aw
    per_in_y = (y1 - y0) / ah
    placed: list[tuple[float, float, str, float, float]] = []
    out = []
    for _, rec in panel.iterrows():
        name = display_name(str(rec["comuna"]))
        if " " in name and len(name) > 10:
            name = name.replace(" ", "\n", 1)
        poly = rec.geometry
        longest = max(len(line) for line in name.split("\n"))
        n_lines = name.count("\n") + 1
        w = 0.70 * longest * (6.6 / 72.0) * per_in_x
        h = 1.25 * n_lines * (6.6 / 72.0) * per_in_y
        minx, miny, maxx, maxy = poly.bounds
        pad = 1500.0 if int(rec["comuna_codigo"]) == 10 else 0.2 * max(w, h)
        best = None
        for clearance in (120.0, 40.0):
            for i in range(22):
                for j in range(22):
                    cx = (minx - pad) + (i + 0.5) / 22 * ((maxx - minx) + 2 * pad)
                    cy = (miny - pad) + (j + 0.5) / 22 * ((maxy - miny) + 2 * pad)
                    center = Point(cx, cy)
                    if int(rec["comuna_codigo"]) == 10:
                        if not poly.buffer(1400).covers(center):
                            continue
                    elif not poly.covers(center):
                        continue
                    rect = box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                    if int(rec["comuna_codigo"]) == 10:
                        north = ferro.bounds[3]
                        west = ferro.bounds[0]
                        clear_of_ferro = rect.bounds[1] > north + 280 or rect.bounds[2] < west - 250
                        if not clear_of_ferro:
                            continue
                    if rect.buffer(clearance).intersects(roads):
                        continue
                    if not (x0 + 30 <= rect.bounds[0] and rect.bounds[2] <= x1 - 30 and y0 + 30 <= rect.bounds[1] and rect.bounds[3] <= y1 - 30):
                        continue
                    if any(rect.intersects(box(px - pw / 2, py - ph / 2, px + pw / 2, py + ph / 2)) for px, py, _, pw, ph in placed):
                        continue
                    score = center.distance(roads) + (800.0 if clearance == 120.0 else 0.0)
                    if int(rec["comuna_codigo"]) == 10 and cx < poly.centroid.x:
                        score += 600.0
                    if best is None or score > best[0]:
                        best = (score, cx, cy)
            if best is not None and best[0] >= 800.0:
                break
        if best is None:
            raise RuntimeError(
                f"No hay sitio para el rotulo {name} sin tapar un corredor. "
                f"w={w:.0f} h={h:.0f} bounds={poly.bounds} xlim=({x0:.0f},{x1:.0f}) ylim=({y0:.0f},{y1:.0f})"
            )
        placed.append((best[1], best[2], name, w, h))
        out.append((best[1], best[2], name))
    return out


def _figure_size(com: gpd.GeoDataFrame) -> tuple[float, float]:
    """Ancho de figura tal que, con pad_inches, el PNG quede en 190 mm."""
    minx, miny, maxx, maxy = com.total_bounds
    data_aspect = (maxy - miny) / (maxx - minx)
    width_in = WIDTH_MM / 25.4 - 2 * PAD_IN
    axes_w = width_in * 0.98
    axes_h = axes_w * data_aspect
    height_in = axes_h / 0.90 + 0.35
    return width_in, height_in


def _paint(ax, outside, panel, lin, hom, lw_scale: float) -> None:
    outside.plot(ax=ax, facecolor=FILL_OUT, edgecolor=EDGE_OUT, linewidth=0.45, zorder=1)
    panel.plot(ax=ax, facecolor=FILL_PANEL, edgecolor=EDGE_PANEL, linewidth=0.9, zorder=2)
    for eje in EJES:
        lin.loc[lin["corredor_canonico"] == eje].plot(
            ax=ax, color=LINE_COLORS[eje], linewidth=LINE_WIDTH[eje] * lw_scale, zorder=4
        )
    for _, rec in hom.iterrows():
        geom = rec.geometry
        parts = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
        for part in parts:
            xs, ys = part.xy
            ax.plot(
                xs, ys, color=LINE_COLORS[rec["corredor_canonico"]],
                linewidth=1.7 * lw_scale, linestyle=(0, (0.8, 1.4)),
                solid_capstyle="round", zorder=5,
            )


def draw(lang: str, comunas: gpd.GeoDataFrame, main: gpd.GeoDataFrame, homo: gpd.GeoDataFrame, scale: float = 1.0) -> Path:
    text = COPY[lang]
    com = comunas.to_crs(MAP_CRS)
    lin = main.to_crs(MAP_CRS)
    hom = homo.to_crs(MAP_CRS)
    panel = com.loc[com["comuna_codigo"].isin(PANEL_CODES)]
    outside = com.loc[~com["comuna_codigo"].isin(PANEL_CODES)]
    roads = unary_union(list(lin.geometry) + list(hom.geometry))

    width_in, height_in = _figure_size(com)
    width_in *= scale
    height_in *= scale
    fig = plt.figure(figsize=(width_in, height_in), dpi=DPI)
    plt.rcParams["font.family"] = "DejaVu Sans"
    ax = fig.add_axes((0.01, 0.055, 0.98, 0.93))
    _paint(ax, outside, panel, lin, hom, 1.0)

    minx, miny, maxx, maxy = com.total_bounds
    pad_x = 0.02 * (maxx - minx)
    pad_y = 0.02 * (maxy - miny)
    ax.set_xlim(minx - pad_x, maxx + pad_x)
    ax.set_ylim(miny - pad_y, maxy + pad_y)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("")
    ax.set_ylabel("")
    ax.set_axis_off()
    add_north_arrow(ax)
    add_scale_bar(ax, 5000.0)

    pminx, pminy, pmaxx, pmaxy = panel.total_bounds
    hminx, hminy, hmaxx, hmaxy = hom.total_bounds
    box_pad = 700
    inset_box = (
        min(pminx, hminx) - box_pad,
        min(pminy, hminy) - box_pad,
        max(pmaxx, hmaxx) + box_pad,
        max(pmaxy, hmaxy) + box_pad,
    )
    ax.add_patch(
        Rectangle(
            (inset_box[0], inset_box[1]),
            inset_box[2] - inset_box[0],
            inset_box[3] - inset_box[1],
            fill=False, edgecolor="#1a1a1a", linewidth=0.8, linestyle=(0, (3, 2)), zorder=5,
        )
    )
    axins = fig.add_axes((0.56, 0.58, 0.40, 0.36))
    _paint(axins, outside, panel, lin, hom, 1.15)
    # Margen extra para que los rotulos quepan dentro del recuadro.
    label_pad = 1600
    axins.set_xlim(inset_box[0] - label_pad, inset_box[2] + label_pad)
    axins.set_ylim(inset_box[1] - label_pad, inset_box[3] + label_pad)
    axins.set_aspect("equal", adjustable="box")
    axins.set_xticks([])
    axins.set_yticks([])
    axins.set_xlabel("")
    axins.set_ylabel("")
    for spine in axins.spines.values():
        spine.set_color("#1a1a1a")
        spine.set_linewidth(0.9)
    axins.set_title(text["inset"], fontsize=8, pad=2, fontname="DejaVu Sans")
    add_scale_bar(axins, 2000.0)

    halo = [pe.withStroke(linewidth=2.5, foreground="white")]
    ferro = lin.loc[lin["corredor_canonico"] == "Avenida Ferrocarril"].geometry.iloc[0]
    for x, y, name in _label_boxes(axins, panel, roads, ferro):
        axins.text(
            x, y, name, ha="center", va="center", fontsize=6.6, color="#1b3a54",
            zorder=7, fontname="DejaVu Sans", path_effects=halo,
        )

    handles = [
        Patch(facecolor=FILL_PANEL, edgecolor=EDGE_PANEL, label=text["panel"]),
        Patch(facecolor=FILL_OUT, edgecolor=EDGE_OUT, label=text["rest"]),
    ]
    handles += [Line2D([0], [0], color=LINE_COLORS[eje], lw=2.4, label=eje) for eje in EJES]
    handles.append(
        Line2D(
            [0], [0], color=LINE_COLORS["Avenida Ferrocarril"], lw=1.7,
            linestyle=(0, (0.8, 1.4)), label=text["homonym"],
        )
    )
    xmin, xmax = ax.get_xlim()
    # A la izquierda del recuadro de detalle, por encima de la barra de 5 km.
    left_frac = (inset_box[0] - xmin) / (xmax - xmin)
    legend = ax.legend(
        handles=handles, loc="lower right", bbox_to_anchor=(left_frac - 0.012, 0.15),
        bbox_transform=ax.transAxes, frameon=True, fontsize=7.2,
        title=text["legend"], title_fontsize=8, borderpad=0.5, labelspacing=0.3,
    )
    legend.get_frame().set_linewidth(0.6)
    legend.get_frame().set_edgecolor("#666666")
    fig.text(
        0.5, 0.008, text["note"], ha="center", va="bottom", fontsize=6.4,
        color="#333333", fontname="DejaVu Sans",
    )
    path = assert_not_raw_output(text["out"])
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, bbox_inches="tight", pad_inches=PAD_IN, facecolor="white")
    plt.close(fig)
    return path


def main() -> None:
    font_path = _dejavu()
    plt.rcParams["font.family"] = "DejaVu Sans"
    comunas = load_comunas(resolve_comunas_path())
    raw_names = sorted(display_name(str(n)) for n in comunas["comuna"])
    if "Belén" not in {display_name(str(n)) for n in comunas["comuna"]}:
        raise RuntimeError("Belén no quedo entre los rotulos.")
    main_gdf, homo, report = load_parts()
    info = audit_homonym(homo, comunas, report)
    # Solo se dibuja el homonimo que cae en el municipio.
    homo = homo.loc[homo["objectid"] == info["objectid"]].copy()
    print(f"fuente={font_path}")
    print("comunas=" + " | ".join(raw_names))
    print(
        f"objectid={info['objectid']} nombre={info['nombre']!r} "
        f"length_m={info['length_m']:.3f} dist_m={info['dist_m']:.3f} "
        f"comuna={info['comunas']} share={info['share']:.6f} "
        f"ell_m={info['total_m']:.3f} entra_ell={info['entra_ell']} "
        f"length_share_propio={info['entra_length_share_propio']} umbral={MIN_SHARE}"
    )
    from PIL import Image

    target_px = 190.0 / 25.4 * DPI
    for lang in ("en", "es"):
        path = draw(lang, comunas, main_gdf, homo)
        got = Image.open(path).size[0]
        if abs(got - target_px) > 4:
            path = draw(lang, comunas, main_gdf, homo, scale=target_px / got)
            got = Image.open(path).size[0]
        if abs(got - target_px) > 8:
            raise RuntimeError(f"{path.name} mide {got} px; el objetivo es {target_px:.0f} px (190 mm)")
        print(f"{path} px={got}")


if __name__ == "__main__":
    main()
