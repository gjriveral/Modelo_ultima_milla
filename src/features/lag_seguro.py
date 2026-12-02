"""Rezago espacial de y en t-1, construido sin usar las filas ocultas.

El rezago del panel completo se calcula antes de partir la muestra. En un
GroupKFold eso mete la y de la comuna de prueba en las predictoras del
entrenamiento. Aquí las filas ocultas (el pliegue de prueba, o cualquier
bloque que no debe informar) no aportan valor al promedio de los vecinos.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

def previous_month(anio: int, mes: int) -> tuple[int, int]:
    if mes == 1:
        return anio - 1, 12
    return anio, mes - 1


def spatial_lag_t_minus_1(
    frame: pd.DataFrame,
    y_col: str,
    neighbors: dict[int, list[int]],
    weights: dict[int, list[float]],
    hidden: np.ndarray | list[int] | set[int] | None = None,
) -> pd.Series:
    """W y_{t-1}. Las posiciones en `hidden` se tratan como y no observada."""
    hidden_pos = set(int(i) for i in (hidden if hidden is not None else []))
    lookup: dict[tuple[int, int, int], float] = {}
    for pos, row in enumerate(frame.itertuples(index=False)):
        codigo = int(row.comuna_codigo)
        anio = int(row.anio)
        mes = int(row.mes)
        if pos in hidden_pos:
            lookup[(codigo, anio, mes)] = float("nan")
            continue
        valor = getattr(row, y_col)
        lookup[(codigo, anio, mes)] = float(valor) if pd.notna(valor) else float("nan")

    lags: list[float] = []
    for row in frame.itertuples(index=False):
        codigo = int(row.comuna_codigo)
        prev_y, prev_m = previous_month(int(row.anio), int(row.mes))
        neigh = neighbors.get(codigo, [])
        wts = weights.get(codigo, [])
        num = 0.0
        den = 0.0
        for node, weight in zip(neigh, wts, strict=True):
            valor = lookup.get((int(node), prev_y, prev_m), float("nan"))
            if np.isfinite(valor) and np.isfinite(weight) and float(weight) > 0:
                num += float(weight) * valor
                den += float(weight)
        lags.append(num / den if den > 0 else float("nan"))
    return pd.Series(lags, index=frame.index, name="lag_espacial_y")
