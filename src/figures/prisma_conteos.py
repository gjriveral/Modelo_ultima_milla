"""Conteos del diagrama PRISMA leídos de un archivo, no escritos en el código.

El 724 de textos completos no tiene, en este repositorio, el archivo de
cribado que lo produjo. Si el JSON de configuración no está, el diagrama no
se dibuja.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONFIG_DEFECTO = REPO / "config" / "prisma_conteos.json"

FALTA_CONFIG = (
    "No está {path}. El conteo de 724 textos completos no se inventa ni se "
    "copia desde el código: hace falta config/prisma_conteos.json, que declara "
    "las cifras del diagrama y avisa que su archivo de cribado no está en el repositorio."
)


def cargar_conteos(path: Path | None = None) -> dict:
    target = path or CONFIG_DEFECTO
    if not target.exists():
        raise FileNotFoundError(FALTA_CONFIG.format(path=target))
    data = json.loads(target.read_text(encoding="utf-8"))
    if "n_texto_completo" not in data:
        raise ValueError(f"{target} no declara n_texto_completo.")
    return data


def validar_conteos(conteos: dict) -> None:
    n_id = int(conteos["n_identificados"])
    n_dup = int(conteos["n_duplicados"])
    n_screened = int(conteos["n_cribados"])
    n_excl_screen = int(conteos["n_excluidos_cribado"])
    n_sought = int(conteos["n_buscados"])
    n_missing = int(conteos["n_no_recuperados"])
    n_assessed = int(conteos["n_evaluados"])
    n_full = int(conteos["n_texto_completo"])
    n_title = int(conteos["n_solo_titulo"])
    reasons = [int(x) for x in conteos["razones_exclusion"]]
    n_excl = int(conteos["n_excluidos_elegibilidad"])
    n_reports = int(conteos["n_informes"])
    n_extra = int(conteos["n_informes_extra"])
    n_studies = int(conteos["n_estudios"])
    errores = []
    if n_id - n_dup != n_screened:
        errores.append("identificados - duplicados != cribados")
    if n_screened - n_excl_screen != n_sought:
        errores.append("cribados - excluidos != buscados")
    if int(conteos["n_sin_cadena"]) + int(conteos["n_rubrica"]) - int(conteos["n_multi_eje"]) != n_excl_screen:
        errores.append("motivos de cribado no suman la exclusión")
    if n_sought - n_missing != n_assessed:
        errores.append("buscados - no recuperados != evaluados")
    if sum(reasons) != n_excl:
        errores.append("razones de elegibilidad no suman los excluidos")
    if n_assessed - n_excl != n_reports:
        errores.append("evaluados - excluidos != informes")
    if n_reports - n_extra != n_studies:
        errores.append("informes - extra != estudios")
    if n_assessed - n_full != n_title:
        errores.append("evaluados - texto completo != solo título")
    if errores:
        raise ValueError(
            "Los conteos PRISMA no cierran (" + "; ".join(errores) + "). "
            "Revisa config/prisma_conteos.json; no se dibuja el diagrama."
        )
