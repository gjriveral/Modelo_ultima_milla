from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from src.etl.tiempos_viaje import (
    aggregate_corredor_sentido_mes,
    canonicalize_corredor,
    classify_row,
    classify_schema,
    compute_indice_congestion,
    drop_invalid_indice,
    map_headers,
    suggest_canonical,
)


def test_parquet_indice_agregado_nunca_negativo_o_nulo():
    path = Path(__file__).resolve().parents[1] / "data" / "interim" / "tiempos_viaje_clean.parquet"
    if not path.exists():
        pytest.skip("Aun no existe data/interim/tiempos_viaje_clean.parquet")
    table = pq.read_table(path)
    for col in (
        "indice_congestion_media",
        "indice_congestion_mediana",
        "indice_congestion_p85",
    ):
        values = np.asarray(table[col].to_pylist(), dtype=float)
        finitos = values[np.isfinite(values)]
        assert finitos.size > 0, col
        assert (finitos >= 0).all(), col
        # Noviembre 2025 anula el tiempo típico inválido: el agregado queda NaN, no cero.


def test_indice_congestion_nunca_es_negativo_o_nulo():
    indice = compute_indice_congestion(
        [100.0, 250.0, 80.0, 10.0],
        [200.0, 250.0, 40.0, 10.0],
    )
    assert not np.isnan(indice).any()
    assert (indice >= 0).all()
    assert np.allclose(indice, [0.5, 1.0, 2.0, 1.0])


def test_indice_congestion_invalido_queda_fuera_del_resultado():
    records = [
        {"tv_segundos": 100.0, "tv_tipico_seg": 200.0},
        {"tv_segundos": None, "tv_tipico_seg": 100.0},
        {"tv_segundos": -5.0, "tv_tipico_seg": 40.0},
        {"tv_segundos": 80.0, "tv_tipico_seg": 0.0},
        {"tv_segundos": 50.0, "tv_tipico_seg": None},
    ]
    clean = drop_invalid_indice(records)
    valores = np.asarray([row["indice_congestion"] for row in clean], dtype=float)
    assert valores.size == 1
    assert not np.isnan(valores).any()
    assert (valores >= 0).all()
    assert float(valores[0]) == 0.5


def test_agregado_indice_congestion_nunca_negativo_o_nulo():
    out = aggregate_corredor_sentido_mes(
        [
            {
                "corredor": "Avenida 80",
                "sentido": "NS",
                "anio": 2024,
                "mes": 1,
                "indice_congestion": 0.8,
            },
            {
                "corredor": "Avenida 80",
                "sentido": "NS",
                "anio": 2024,
                "mes": 1,
                "indice_congestion": 1.2,
            },
            {
                "corredor": "Avenida 80",
                "sentido": "SN",
                "anio": 2024,
                "mes": 1,
                "indice_congestion": 1.5,
            },
        ]
    )
    for row in out:
        for col in (
            "indice_congestion_media",
            "indice_congestion_mediana",
            "indice_congestion_p85",
        ):
            assert row[col] is not None
            assert row[col] >= 0


def test_esquemas_reales_no_son_identicos():
    familia_sin_tipico = (
        "ID",
        "Fecha Hora",
        "TV segundos",
        "ID Corredor",
        "Correo",
        "Día",
        "Mes",
        "Semana",
        "Año",
        "Hora",
        "Fecha",
        "Corredor",
        "Sentido",
    )
    familia_reordenada = (
        "Fecha Hora",
        "TV segundos",
        "ID Corredor",
        "TV Típico (seg)",
        "Fecha",
        "Hora",
        "Día",
        "Mes",
        "Año",
        "Corredor",
        "Sentido",
    )
    familia_canonica = (
        "ID",
        "Fecha Hora",
        "TV segundos",
        "ID Corredor",
        "TV Típico (seg)",
        "Día",
        "Mes",
        "Año",
        "Corredor",
        "Sentido",
    )
    schemas = [
        classify_schema(map_headers(familia_sin_tipico)),
        classify_schema(map_headers(familia_reordenada)),
        classify_schema(map_headers(familia_canonica)),
    ]
    assert schemas == ["tdv_sin_tipico", "tdv_columnas_reordenadas", "tdv_con_tipico"]


def test_clasifica_fila_sin_tipico_y_normaliza_typo():
    mapping = {"Carrrera 53 - Cundinamarca": "Carrera 53 - Cundinamarca"}
    header = (
        "Fecha Hora",
        "TV segundos",
        "ID Corredor",
        "TV Típico (seg)",
        "Mes",
        "Año",
        "Corredor",
        "Sentido",
    )
    mapped = map_headers(header)
    record, reason = classify_row(
        (None, 400, 53, 200, "08", "2023", "Carrrera 53 - Cundinamarca", "ns"),
        mapped,
        mapping,
    )
    assert reason is None
    assert record is not None
    assert record["corredor"] == "Carrera 53 - Cundinamarca"
    assert record["sentido"] == "NS"
    assert record["mes"] == 8
    assert record["indice_congestion"] == 2.0

    missing, missing_reason = classify_row(
        (None, 400, 53, None, 5, 2023, "Avenida 80", "NS"),
        map_headers(("TV segundos", "Correo", "Mes", "Año", "Corredor", "Sentido")),
        mapping,
    )
    assert missing is None
    assert missing_reason == "tv_tipico_ausente"


def test_canonical_typo_y_espacios():
    assert suggest_canonical("Carrera 45 -  El Palo") == "Carrera 45 - El Palo"
    assert suggest_canonical("Carrrera 53 - Cundinamarca") == "Carrera 53 - Cundinamarca"
    assert (
        canonicalize_corredor(
            "Carrera 45 -  El Palo",
            {"Carrera 45 -  El Palo": "Carrera 45 - El Palo"},
        )
        == "Carrera 45 - El Palo"
    )
