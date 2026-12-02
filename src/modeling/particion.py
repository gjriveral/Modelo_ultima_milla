"""Particiones de la evaluación espacial.

La partición original deja una comuna fuera. Belén (16) y Laureles Estadio (11)
solo reciben Avenida 33, así que su serie objetivo es la misma y pasa de un
pliegue al otro. La partición sin fuga las une en un solo grupo.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Códigos oficiales del panel final (fase 5).
CODIGO_CANDELARIA = 10
CODIGO_VILLA_HERMOSA = 8
CODIGO_POBLADO = 14
CODIGO_LAURELES = 11
CODIGO_BELEN = 16

GRUPO_SIN_FUGA: dict[int, str] = {
    CODIGO_CANDELARIA: "la_candelaria",
    CODIGO_VILLA_HERMOSA: "villa_hermosa",
    CODIGO_POBLADO: "el_poblado",
    CODIGO_LAURELES: "belen_laureles",
    CODIGO_BELEN: "belen_laureles",
}

ORDEN_SIN_FUGA = (
    "la_candelaria",
    "villa_hermosa",
    "el_poblado",
    "belen_laureles",
)

ETIQUETA_SIN_FUGA = {
    "la_candelaria": "La Candelaria",
    "villa_hermosa": "Villa Hermosa",
    "el_poblado": "El Poblado",
    "belen_laureles": "Belén + Laureles Estadio",
}


def asignar_grupo(comuna_codigo: int) -> str:
    try:
        return GRUPO_SIN_FUGA[int(comuna_codigo)]
    except KeyError as exc:
        raise KeyError(
            f"comuna_codigo={comuna_codigo} no pertenece al panel de cinco comunas "
            f"({sorted(GRUPO_SIN_FUGA)})."
        ) from exc


def splits_sin_fuga(frame: pd.DataFrame) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Cuatro pliegues. Cada uno deja fuera un grupo completo."""
    if "comuna_codigo" not in frame.columns:
        raise ValueError("El marco no tiene comuna_codigo.")
    grupos = frame["comuna_codigo"].map(lambda c: asignar_grupo(int(c)))
    presentes = [g for g in ORDEN_SIN_FUGA if (grupos == g).any()]
    if len(presentes) < 2:
        raise ValueError(
            f"La partición sin fuga necesita al menos 2 grupos; hay {len(presentes)}."
        )
    out: list[tuple[str, np.ndarray, np.ndarray]] = []
    posiciones = np.arange(len(frame))
    for grupo in presentes:
        test = posiciones[grupos.to_numpy() == grupo]
        train = posiciones[grupos.to_numpy() != grupo]
        if test.size == 0 or train.size == 0:
            continue
        out.append((grupo, train, test))
    return out


def splits_una_comuna(frame: pd.DataFrame) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Referencia: un pliegue por comuna (la partición que filtra la serie gemela)."""
    codigos = [int(c) for c in pd.unique(frame["comuna_codigo"])]
    posiciones = np.arange(len(frame))
    codigos_arr = frame["comuna_codigo"].to_numpy(dtype=int)
    out = []
    for codigo in sorted(codigos):
        test = posiciones[codigos_arr == codigo]
        train = posiciones[codigos_arr != codigo]
        if test.size and train.size:
            out.append((str(codigo), train, test))
    return out
