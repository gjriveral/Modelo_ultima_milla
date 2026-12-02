from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from src.etl.pluviometria import (
    UMBRAL_INTENSO_MM,
    aggregate_chunk,
    extract_station_code,
    groups_to_records,
    is_intense,
    precip_minuto,
)
from src.utils.etl_log import LOG_FIELDS, flatten_logs


def test_codigo_sale_del_nombre_de_archivo():
    assert (
        extract_station_code("Estacion_pluviometrica_63_2012-04-05_2026-02-28.csv") == 63
    )
    assert extract_station_code("Estacion_pluviometrica_10_2014-07-23_2026-02-28.csv") == 10
    assert extract_station_code("otro.csv") is None


def test_precip_usa_maximo_no_suma():
    precip = precip_minuto([1.778, 0.0, 0.254], [0.0, 2.032, 0.254])
    assert np.allclose(precip, [1.778, 2.032, 0.254])
    assert precip[2] != 0.508


def test_umbral_intenso_documentado():
    assert UMBRAL_INTENSO_MM == 0.508
    flags = is_intense([0.254, 0.508, 0.762])
    assert list(flags) == [False, True, True]


def test_filtra_calidad_antes_de_agregar():
    chunk = pd.DataFrame(
        {
            "codigo": [10, 10, 10, 10],
            "fecha_hora": [
                "2024-03-01 00:00:00",
                "2024-03-01 00:01:00",
                "2024-03-01 00:02:00",
                "2024-03-02 00:00:00",
            ],
            "p1": [0.508, 0.254, 1.016, 0.0],
            "p2": [0.0, 0.0, 0.0, 0.0],
            "calidad": [1, 151, 1, 1],
        }
    )
    groups = defaultdict(lambda: {
        "precip_mm": 0.0,
        "n_eventos_intensos": 0,
        "n_minutos_validos": 0,
        "n_minutos_lluvia": 0,
    })
    reasons = Counter()
    aggregate_chunk(chunk, 10, groups, reasons)
    assert reasons["calidad_distinta_de_1"] == 1
    marzo = groups[(10, 2024, 3)]
    assert marzo["n_minutos_validos"] == 3
    assert marzo["n_eventos_intensos"] == 2
    assert marzo["precip_mm"] == 1.524
    records = groups_to_records(groups)
    assert records[0]["codigo_estacion"] == 10


def test_log_mismo_esquema():
    rows = flatten_logs(
        [
            {
                "archivo": "Estacion_pluviometrica_10_2014-07-23_2026-02-28.csv",
                "hoja": "csv",
                "schema": "pluviometria_minuto",
                "filas_leidas": 10,
                "filas_validas": 8,
                "filas_descartadas": 2,
                "motivos": {"calidad_distinta_de_1": 2},
            }
        ]
    )
    assert list(rows[0].keys()) == LOG_FIELDS
    assert rows[0]["motivo"] == "calidad_distinta_de_1"
    assert rows[-1]["archivo"] == "_TOTAL"
