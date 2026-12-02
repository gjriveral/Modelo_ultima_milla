"""Índices de la tesis que sí están en el repositorio.

`idx_habitat`, `idx_tejido_social` e `idx_pobreza` salen de
`data/external/indices_comunas_export_pasantia.csv` (años 2022-2024).
El panel de movilidad es posterior: el año que no está en el export queda
NaN. No se rellena con una constante.

`idx_riesgo_clima` en ese export es 0.5 en todas las filas. No se usa como
medición. Si existe `data/processed/idx_riesgo_clima_recalculado.parquet`,
se incorpora su valor anual; si no cubre el año, el índice climático queda
NaN y el registro lo dice.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

COLUMNAS = ("idx_habitat", "idx_tejido_social", "idx_pobreza", "idx_riesgo_clima", "ivc")


def _constante(serie: pd.Series) -> bool:
    valores = pd.to_numeric(serie, errors="coerce").dropna()
    if valores.empty:
        return True
    return float(valores.max() - valores.min()) == 0.0


def cargar_export(path: Path) -> tuple[pd.DataFrame, list[str]]:
    if not path.exists():
        raise FileNotFoundError(
            f"No está {path}. Sin ese export no se unen hábitat, tejido social "
            "ni pobreza, y no se inventan."
        )
    raw = pd.read_csv(path, encoding="utf-8-sig")
    avisos: list[str] = []
    columnas = {c.lower(): c for c in raw.columns}
    codigo = columnas.get("id_territorio") or columnas.get("comuna_codigo")
    anio = columnas.get("anio")
    if codigo is None or anio is None:
        raise ValueError(f"{path} no trae id_territorio/comuna_codigo y anio.")
    out = pd.DataFrame(
        {
            "comuna_codigo": pd.to_numeric(raw[codigo], errors="coerce").astype("Int64"),
            "anio": pd.to_numeric(raw[anio], errors="coerce").astype("Int64"),
        }
    )
    for col in COLUMNAS:
        origen = columnas.get(col)
        if origen is None:
            out[col] = np.nan
            avisos.append(f"{col} no está en {path.name}.")
            continue
        out[col] = pd.to_numeric(raw[origen], errors="coerce")
    if "idx_riesgo_clima" in out and _constante(out["idx_riesgo_clima"]):
        constante = float(pd.to_numeric(out["idx_riesgo_clima"], errors="coerce").dropna().iloc[0])
        avisos.append(
            f"idx_riesgo_clima del export es constante ({constante}). "
            "No se trata como medición y no entra al panel."
        )
        out["idx_riesgo_clima"] = np.nan
    return out, avisos


def incorporar_clima_recalculado(
    annual: pd.DataFrame,
    path: Path,
) -> tuple[pd.DataFrame, str]:
    """Sustituye el clima solo donde el recálculo tiene un valor no constante."""
    if not path.exists():
        return annual, (
            f"No está {path}. idx_riesgo_clima queda vacío: el 0.5 del export no se copia."
        )
    rec = pd.read_parquet(path)
    columnas = {c.lower(): c for c in rec.columns}
    codigo = columnas.get("comuna_codigo") or columnas.get("id_territorio")
    anio = columnas.get("anio")
    clima = columnas.get("idx_riesgo_clima")
    if not all((codigo, anio, clima)):
        return annual, (
            f"{path.name} no tiene comuna_codigo, anio e idx_riesgo_clima. "
            "No se copia el 0.5 del export."
        )
    serie = pd.to_numeric(rec[clima], errors="coerce")
    if _constante(serie):
        return annual, (
            f"{path.name} también es constante. idx_riesgo_clima queda vacío."
        )
    extra = pd.DataFrame(
        {
            "comuna_codigo": pd.to_numeric(rec[codigo], errors="coerce").astype("Int64"),
            "anio": pd.to_numeric(rec[anio], errors="coerce").astype("Int64"),
            "idx_riesgo_clima_recalc": serie,
        }
    )
    # El recálculo puede venir mensual: se promedia el año.
    extra = extra.groupby(["comuna_codigo", "anio"], as_index=False)["idx_riesgo_clima_recalc"].mean()
    merged = annual.drop(columns=["idx_riesgo_clima"], errors="ignore").merge(
        extra, on=["comuna_codigo", "anio"], how="left"
    )
    merged["idx_riesgo_clima"] = merged["idx_riesgo_clima_recalc"]
    merged = merged.drop(columns=["idx_riesgo_clima_recalc"])
    n = int(merged["idx_riesgo_clima"].notna().sum())
    return merged, f"idx_riesgo_clima recalculado unido en {n} filas comuna-año. El resto queda NaN."


def expandir_a_meses(annual: pd.DataFrame) -> pd.DataFrame:
    meses = pd.DataFrame({"mes": list(range(1, 13))})
    annual = annual.copy()
    annual["_k"] = 1
    meses["_k"] = 1
    out = annual.merge(meses, on="_k").drop(columns="_k")
    return out


def indices_para_panel(
    export_path: Path,
    clima_path: Path,
    anios_panel: list[int],
) -> tuple[pd.DataFrame, list[str]]:
    annual, avisos = cargar_export(export_path)
    annual, nota_clima = incorporar_clima_recalculado(annual, clima_path)
    avisos.append(nota_clima)
    anios_export = sorted(int(a) for a in annual["anio"].dropna().unique())
    fuera = sorted(set(int(a) for a in anios_panel) - set(anios_export))
    if fuera:
        avisos.append(
            "Sin índices de tesis para los años "
            + ", ".join(str(a) for a in fuera)
            + f". El export cubre {anios_export[0]}-{anios_export[-1]}. "
            "Esas filas quedan NaN; no se rellenan."
        )
    monthly = expandir_a_meses(annual)
    keep = ["comuna_codigo", "anio", "mes", "idx_habitat", "idx_tejido_social", "idx_pobreza", "idx_riesgo_clima", "ivc"]
    return monthly[keep], avisos
