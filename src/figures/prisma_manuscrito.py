"""Diagramas PRISMA 2020 del manuscrito, en ingles y en espanol.

No cambia las cifras. La caja de elegibilidad usa 724 textos completos
y 1.022 decisiones solo con titulo y resumen (1.746 - 724).

Salidas:
  reports/figures/figS1_prisma_EN_v3.png
  reports/figures/figura1_prisma_ES_v2.png
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

from src.figures.prisma_conteos import cargar_conteos, validar_conteos
from src.utils.config import FIGURES_DIR, assert_not_raw_output

_C = cargar_conteos()
validar_conteos(_C)
N_ID = int(_C["n_identificados"])
N_DUP = int(_C["n_duplicados"])
N_SCREENED = int(_C["n_cribados"])
N_NOMATCH = int(_C["n_sin_cadena"])
N_RUBRIC = int(_C["n_rubrica"])
N_MULTI = int(_C["n_multi_eje"])
N_EXCL_SCREEN = int(_C["n_excluidos_cribado"])
N_SOUGHT = int(_C["n_buscados"])
N_NOT_RETRIEVED = int(_C["n_no_recuperados"])
N_ASSESSED = int(_C["n_evaluados"])
N_FULL = int(_C["n_texto_completo"])
N_TITLE_ONLY = int(_C["n_solo_titulo"])
N_EXCL = int(_C["n_excluidos_elegibilidad"])
REASONS = tuple(int(x) for x in _C["razones_exclusion"])
N_REPORTS = int(_C["n_informes"])
N_EXTRA = int(_C["n_informes_extra"])
N_STUDIES = int(_C["n_estudios"])


def _check() -> None:
    assert N_ID - N_DUP == N_SCREENED
    assert N_SCREENED - N_EXCL_SCREEN == N_SOUGHT
    assert N_NOMATCH + N_RUBRIC - N_MULTI == N_EXCL_SCREEN
    assert N_SOUGHT - N_NOT_RETRIEVED == N_ASSESSED
    assert sum(REASONS) == N_EXCL
    assert N_ASSESSED - N_EXCL == N_REPORTS
    assert N_REPORTS - N_EXTRA == N_STUDIES
    assert N_ASSESSED - N_FULL == N_TITLE_ONLY


def _fmt(n: int, lang: str) -> str:
    if lang == "es":
        return f"{n:,}".replace(",", ".")
    return f"{n:,}"


def _strings(lang: str) -> dict:
    f = lambda n: _fmt(n, lang)
    if lang == "en":
        return {
            "id_label": "Identification",
            "sc_label": "Screening",
            "in_label": "Included",
            "identified": (
                "Records identified from:\n"
                f"Databases (n = {f(N_ID)})\n"
                f"Scopus {f(27950)} · Web of Science {f(528)} ·\n"
                f"IEEE Xplore {f(855)} · ScienceDirect {f(152)}"
            ),
            "removed": (
                "Records removed before\nscreening\n"
                f"Duplicate records removed\n(n = {f(N_DUP)})"
            ),
            "screened": (
                "Records screened\n"
                f"(n = {f(N_SCREENED)})\n"
                "Dual blinded screening of title and abstract\n"
                "(rule-based script + large language model)"
            ),
            "excl_screen": (
                "Records excluded\n"
                f"(n = {f(N_EXCL_SCREEN)})\n\n"
                "No match to a search string\n"
                f"of the six axes: {f(N_NOMATCH)}\n"
                "Assigned-axis rubric\n"
                f"not met: {f(N_RUBRIC)}"
            ),
            "sought": f"Reports sought for retrieval\n(n = {f(N_SOUGHT)})",
            "not_retrieved": (
                "Reports not retrieved\n"
                f"(n = {f(N_NOT_RETRIEVED)})\n"
                "Full text unavailable"
            ),
            "assessed": (
                "Reports assessed for eligibility\n"
                f"(n = {f(N_ASSESSED)})\n"
                f"Full text: {f(N_FULL)}; title/abstract only: {f(N_TITLE_ONLY)}"
            ),
            "excl": (
                "Reports excluded\n"
                f"(n = {f(N_EXCL)})\n\n"
                f"Did not meet central criterion of E5: {REASONS[0]}\n"
                f"Outside the 2020–2026 time window: {REASONS[1]}\n"
                "Map matching only as\n"
                f"preprocessing (E3): {REASONS[2]}\n"
                f"Did not meet central criterion of E3: {REASONS[3]}\n"
                f"Did not meet central criterion of E1: {REASONS[4]}\n"
                f"Did not meet central criterion of E2: {REASONS[5]}\n"
                f"Not an individual study: {REASONS[6]}\n"
                f"Did not meet central criterion of E4: {REASONS[7]}\n"
                f"Did not meet central criterion of E6: {REASONS[8]}"
            ),
            "reports": (
                "Reports of included studies\n"
                f"(n = {f(N_REPORTS)})\n"
                f"of which {N_EXTRA} are additional reports\n"
                "of a study already counted"
            ),
            "studies": f"Studies included in review\n(n = {f(N_STUDIES)})",
            "note": (
                "PRISMA 2020 flow diagram. Six thematic axes (E1–E6) screened in parallel from the same identified\n"
                "corpus. Title and abstract screening combines an automated filter of Boolean search strings by axis\n"
                "and an eligibility rubric applied by independent dual blinded screening (first pass rule-based through\n"
                "scripts; second pass by a large language model blind to the first; all disagreements arbitrated and logged).\n"
                "Final deduplication collapses multiple reports of the same study (preprint, conference paper, or reprinted\n"
                f"chapter; n = {N_EXTRA}). The two screening-exclusion reasons sum to {f(N_NOMATCH + N_RUBRIC)} because "
                f"{N_MULTI} records were assigned to more than one axis (E2 and E5)."
            ),
            "out": FIGURES_DIR / "figS1_prisma_EN_v3.png",
        }
    return {
        "id_label": "Identificación",
        "sc_label": "Cribado",
        "in_label": "Incluidos",
        "identified": (
            "Registros identificados en:\n"
            f"Bases de datos (n = {f(N_ID)})\n"
            f"Scopus {f(27950)} · Web of Science {f(528)} ·\n"
            f"IEEE Xplore {f(855)} · ScienceDirect {f(152)}"
        ),
        "removed": (
            "Registros eliminados antes\ndel cribado\n"
            f"Registros duplicados eliminados\n(n = {f(N_DUP)})"
        ),
        "screened": (
            "Registros cribados\n"
            f"(n = {f(N_SCREENED)})\n"
            "Doble cribado ciego de título y resumen\n"
            "(script de reglas + modelo de lenguaje)"
        ),
        "excl_screen": (
            "Registros excluidos\n"
            f"(n = {f(N_EXCL_SCREEN)})\n\n"
            "No coincide con ninguna cadena\n"
            f"de búsqueda de los seis ejes: {f(N_NOMATCH)}\n"
            "No cumple la rúbrica\n"
            f"del eje asignado: {f(N_RUBRIC)}"
        ),
        "sought": f"Informes buscados para su recuperación\n(n = {f(N_SOUGHT)})",
        "not_retrieved": (
            "Informes no recuperados\n"
            f"(n = {f(N_NOT_RETRIEVED)})\n"
            "Texto completo no disponible"
        ),
        "assessed": (
            "Informes evaluados para elegibilidad\n"
            f"(n = {f(N_ASSESSED)})\n"
            f"Texto completo: {f(N_FULL)}; solo título/resumen: {f(N_TITLE_ONLY)}"
        ),
        "excl": (
            "Informes excluidos\n"
            f"(n = {f(N_EXCL)})\n\n"
            f"No cumple el criterio central de E5: {REASONS[0]}\n"
            f"Fuera de la ventana temporal 2020-2026: {REASONS[1]}\n"
            "Map matching solo como\n"
            f"preprocesamiento (E3): {REASONS[2]}\n"
            f"No cumple el criterio central de E3: {REASONS[3]}\n"
            f"No cumple el criterio central de E1: {REASONS[4]}\n"
            f"No cumple el criterio central de E2: {REASONS[5]}\n"
            f"No es un estudio individual: {REASONS[6]}\n"
            f"No cumple el criterio central de E4: {REASONS[7]}\n"
            f"No cumple el criterio central de E6: {REASONS[8]}"
        ),
        "reports": (
            "Informes de los estudios incluidos\n"
            f"(n = {f(N_REPORTS)})\n"
            f"de los cuales {N_EXTRA} son informes adicionales\n"
            "de un estudio ya contado"
        ),
        "studies": f"Estudios incluidos en la revisión\n(n = {f(N_STUDIES)})",
        "note": (
            "Diagrama de flujo PRISMA 2020. Seis ejes temáticos (E1–E6) cribados en paralelo desde el mismo\n"
            "corpus identificado. El cribado de título y resumen combina un filtro automatizado de cadenas de búsqueda\n"
            "booleanas por eje y una rúbrica de elegibilidad aplicada por doble cribado ciego independiente (primer pase\n"
            "con un script de reglas; segundo pase con un modelo de lenguaje ciego al primero; todos los desacuerdos\n"
            f"arbitrados y registrados). La deduplicación final colapsa reportes múltiples del mismo estudio (preprint,\n"
            f"artículo de congreso o capítulo reimpreso; n = {N_EXTRA}). Las dos razones de exclusión del cribado suman "
            f"{f(N_NOMATCH + N_RUBRIC)} porque {N_MULTI} registros fueron asignados a más de un eje (E2 y E5)."
        ),
        "out": FIGURES_DIR / "figura1_prisma_ES_v2.png",
    }


def _draw(lang: str) -> Path:
    s = _strings(lang)
    plt.rcParams["font.family"] = "DejaVu Sans"
    fig, ax = plt.subplots(figsize=(12.6, 13.4), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(12.5, 99.2)
    ax.set_axis_off()

    blue, blue_ec = "#EAF1FB", "#2C5F8A"
    red, red_ec = "#FBEAEA", "#9A3B3B"

    def box(x, y, w, h, text, fc=blue, ec=blue_ec, fontsize=8.3):
        ax.add_patch(
            FancyBboxPatch(
                (x, y), w, h,
                boxstyle="round,pad=0.22,rounding_size=0.9",
                linewidth=1.35, edgecolor=ec, facecolor=fc, zorder=2,
            )
        )
        ax.text(
            x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=fontsize, color="#1a1a1a", zorder=3, linespacing=1.25,
            fontname="DejaVu Sans",
        )

    def varrow(x, y_top, y_bot):
        ax.annotate(
            "", xy=(x, y_bot + 0.12), xytext=(x, y_top - 0.12),
            arrowprops=dict(arrowstyle="-|>", color="#444444", lw=1.3, shrinkA=0, shrinkB=0),
            zorder=1,
        )

    def harrow(x_left, x_right, y):
        ax.annotate(
            "", xy=(x_right - 0.15, y), xytext=(x_left + 0.12, y),
            arrowprops=dict(arrowstyle="-|>", color="#444444", lw=1.3, shrinkA=0, shrinkB=0),
            zorder=1,
        )

    main_x, main_w = 9, 50
    side_x, side_w = 67, 31
    cx = main_x + main_w / 2

    ax.text(2.4, 93.2, s["id_label"], rotation=90, fontsize=11, fontweight="bold",
            va="center", ha="center", color=blue_ec, fontname="DejaVu Sans")
    ax.text(2.4, 68, s["sc_label"], rotation=90, fontsize=11, fontweight="bold",
            va="center", ha="center", color=blue_ec, fontname="DejaVu Sans")
    ax.text(2.4, 30, s["in_label"], rotation=90, fontsize=11, fontweight="bold",
            va="center", ha="center", color=blue_ec, fontname="DejaVu Sans")

    box(main_x, 89.0, main_w, 8.4, s["identified"], fontsize=8.2)
    box(side_x, 89.7, side_w, 7.0, s["removed"], fc=red, ec=red_ec, fontsize=8.0)
    harrow(main_x + main_w, side_x, 93.2)

    box(main_x, 74.6, main_w, 9.4, s["screened"], fontsize=8.0)
    box(side_x, 73.2, side_w, 12.2, s["excl_screen"], fc=red, ec=red_ec, fontsize=7.7)
    harrow(main_x + main_w, side_x, 79.3)
    varrow(cx, 89.0, 84.0)

    box(main_x, 63.6, main_w, 6.4, s["sought"], fontsize=8.3)
    box(side_x, 63.6, side_w, 6.4, s["not_retrieved"], fc=red, ec=red_ec, fontsize=8.1)
    harrow(main_x + main_w, side_x, 66.8)
    varrow(cx, 74.6, 70.0)

    box(main_x, 50.4, main_w, 8.2, s["assessed"], fontsize=8.1)
    box(side_x, 44.6, side_w, 17.2, s["excl"], fc=red, ec=red_ec, fontsize=7.05)
    harrow(main_x + main_w, side_x, 54.5)
    varrow(cx, 63.6, 58.6)

    box(main_x, 34.6, main_w, 7.6, s["reports"], fontsize=8.1)
    varrow(cx, 50.4, 42.2)
    box(main_x, 23.4, main_w, 6.6, s["studies"], fc="#E3F0E3", ec="#3B7A3B", fontsize=10.5)
    varrow(cx, 34.6, 30.0)

    ax.text(
        50, 21.2, s["note"], ha="center", va="top", fontsize=6.7, style="italic",
        color="#444444", linespacing=1.28, fontname="DejaVu Sans",
    )

    fig.subplots_adjust(left=0.005, right=0.995, top=0.995, bottom=0.005)
    path = assert_not_raw_output(s["out"])
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=300, bbox_inches="tight", pad_inches=0.04, facecolor="white")
    plt.close(fig)
    return path


def _top_gap(path: Path) -> float:
    from PIL import Image

    im = Image.open(path).convert("RGB")
    px = im.load()
    w, h = im.size
    for y in range(h):
        for x in range(0, w, 3):
            if px[x, y] != (255, 255, 255):
                return y / h
    return 1.0


def main() -> None:
    _check()
    for lang in ("en", "es"):
        path = _draw(lang)
        gap = _top_gap(path)
        if gap > 0.05:
            raise RuntimeError(f"{path.name}: la primera marca empieza al {gap:.1%} del borde")
        print(f"{path} top_gap={gap:.3%}")


if __name__ == "__main__":
    main()
