from pathlib import Path

import pyarrow.parquet as pq
import pytest

from src.etl.aforo import (
    classify_row,
    classify_schema,
    map_headers,
    parse_location,
)
from src.utils.etl_log import LOG_FIELDS, flatten_logs


HEADER = (
    "ID LPR / Nombre",
    "Direccion",
    "Año",
    "Mes",
    "TPD (count total mensual)",
    "Autos",
    "Motos",
    "Buses",
    "Camiones",
    "Otros",
    "Dias validos del mes",
    "Location",
)


def test_parse_location_separa_lon_lat():
    lon, lat, mark = parse_location("-75.5603171,6.237937")
    assert mark is None
    assert lon == pytest.approx(-75.5603171)
    assert lat == pytest.approx(6.237937)


def test_parse_location_sin_dato_no_es_descarte():
    lon, lat, mark = parse_location("SIN DATO")
    assert lon is None and lat is None
    assert mark == "marcado_location_invalida"


def test_parse_location_reescala_decimales_comidos_por_excel():
    lon, lat, mark = parse_location("-75578.0,6194.0")
    assert mark is None
    assert lon == pytest.approx(-75.578)
    assert lat == pytest.approx(6.194)
    lon2, lat2, mark2 = parse_location("-75.57,6235.0")
    assert mark2 is None
    assert lon2 == pytest.approx(-75.57)
    assert lat2 == pytest.approx(6.235)


def test_dias_validos_lt_20_se_marca_y_no_se_descarta():
    mapped = map_headers(HEADER)
    record, discard, marks = classify_row(
        ("LPR-1", "AV 80", 2024, 5, 1000, 700, 200, 50, 40, 10, 6, "-75.56,6.24"),
        mapped,
    )
    assert discard is None
    assert record is not None
    assert record["dias_validos_insuficientes"] is True
    assert "marcado_dias_validos_lt_20" in marks
    assert record["autos"] == 700
    assert record["motos"] == 200
    assert record["buses"] == 50
    assert record["camiones"] == 40
    assert record["otros"] == 10
    assert record["tpd"] == 1000


def test_esquema_hoja_real():
    assert classify_schema(map_headers(HEADER)) == "aforo_mensual_ciudad"


def test_log_mismo_esquema_que_tiempos_viaje():
    rows = flatten_logs(
        [
            {
                "archivo": "Aforo_lpr_medellin.xlsx",
                "hoja": "Aforo_mensual_ciudad",
                "schema": "aforo_mensual_ciudad",
                "filas_leidas": 10,
                "filas_validas": 10,
                "filas_descartadas": 0,
                "motivos": {"marcado_dias_validos_lt_20": 3},
            }
        ]
    )
    assert list(rows[0].keys()) == LOG_FIELDS
    assert rows[0]["motivo"] == "marcado_dias_validos_lt_20"
    assert rows[0]["n"] == 3
    assert rows[0]["filas_validas"] == 10
    assert rows[-1]["archivo"] == "_TOTAL"


def test_parquet_conserva_marcas_y_desglose():
    path = Path(__file__).resolve().parents[1] / "data" / "interim" / "aforo_clean.parquet"
    if not path.exists():
        pytest.skip("Aun no existe data/interim/aforo_clean.parquet")
    table = pq.read_table(path)
    names = set(table.column_names)
    for col in ("autos", "motos", "buses", "camiones", "otros", "lon", "lat", "dias_validos_insuficientes"):
        assert col in names
    flags = table.column("dias_validos_insuficientes").to_pylist()
    assert any(flags)
    assert any(not flag for flag in flags)
