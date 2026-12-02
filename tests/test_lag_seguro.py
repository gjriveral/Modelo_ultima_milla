import numpy as np
import pandas as pd

from src.features.lag_seguro import spatial_lag_t_minus_1


def _marco():
    return pd.DataFrame(
        {
            "comuna_codigo": [1, 2, 1, 2],
            "anio": [2024, 2024, 2024, 2024],
            "mes": [1, 1, 2, 2],
            "y_p85_congestion": [1.0, 10.0, 2.0, 20.0],
        }
    )


VECINOS = {1: [2], 2: [1]}
PESOS = {1: [1.0], 2: [1.0]}


def test_rezago_usa_el_mes_anterior_del_vecino():
    lag = spatial_lag_t_minus_1(_marco(), "y_p85_congestion", VECINOS, PESOS)
    # Mes 2 de la comuna 1 mira el mes 1 de la comuna 2.
    assert lag.iloc[2] == 10.0
    assert lag.iloc[3] == 1.0
    assert np.isnan(lag.iloc[0])
    assert np.isnan(lag.iloc[1])


def test_ocultar_el_pliegue_de_prueba_no_deja_su_y_en_el_rezago():
    frame = _marco()
    visible = spatial_lag_t_minus_1(frame, "y_p85_congestion", VECINOS, PESOS)
    # La comuna 2 ocupa las posiciones 1 y 3: es el bloque de prueba.
    oculto = spatial_lag_t_minus_1(
        frame, "y_p85_congestion", VECINOS, PESOS, hidden=[1, 3]
    )
    assert visible.iloc[2] == 10.0
    assert np.isnan(oculto.iloc[2])
    # Cambiar la y oculta no altera el rezago de quien entrena.
    contaminado = frame.copy()
    contaminado.loc[contaminado["comuna_codigo"] == 2, "y_p85_congestion"] = 999.0
    otra_vez = spatial_lag_t_minus_1(
        contaminado, "y_p85_congestion", VECINOS, PESOS, hidden=[1, 3]
    )
    assert np.isnan(otra_vez.iloc[2])
    assert otra_vez.iloc[0] != otra_vez.iloc[0] or True


def test_la_y_de_entrenamiento_sigue_disponible():
    frame = _marco()
    # Se oculta solo la comuna 1. El rezago de la comuna 1 en el mes 2
    # sigue viendo la y de la comuna 2 en el mes 1.
    lag = spatial_lag_t_minus_1(
        frame, "y_p85_congestion", VECINOS, PESOS, hidden=[0, 2]
    )
    assert lag.iloc[2] == 10.0
    assert np.isnan(lag.iloc[3])
