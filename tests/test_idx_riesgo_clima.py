from pathlib import Path

import pandas as pd
import pytest

from src.spatial.idx_riesgo_clima import (
    MISSING_PLUVIO_MSG,
    assign_nearest_centroid,
    compose_index,
    expand_annual_to_months,
    filter_coverage,
    haversine_km,
    minmax,
    require_pluvio_path,
    station_year_stats,
)
from src.spatial.join import load_comunas


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "comunas_min.geojson"


def test_falta_parquet_falla_con_mensaje_claro(tmp_path: Path):
    missing = tmp_path / "pluviometria_clean.parquet"
    with pytest.raises(FileNotFoundError, match="pluviometria") as exc:
        require_pluvio_path(missing)
    assert str(missing) in str(exc.value)
    assert "idx_riesgo_clima_recalculado.parquet" in str(exc.value)
    assert "{path}" not in str(exc.value)
    assert "pluviometria.py" in MISSING_PLUVIO_MSG


def test_haversine_distancia_conocida():
    # ~2.2 km entre centro aproximado Candelaria y Poblado (fixture)
    dist = haversine_km(6.25, -75.57, 6.21, -75.57)
    assert 4.0 < dist < 5.0


def test_asignacion_centroide_mas_cercano():
    from src.spatial.idx_riesgo_clima import centroids_from_comunas

    comunas = load_comunas(FIXTURE)
    centroids = centroids_from_comunas(comunas)
    estaciones = pd.DataFrame(
        {
            "codigo_estacion": [101, 102, 103],
            "lon": [-75.57, -75.57, None],
            "lat": [6.25, 6.21, None],
        }
    )
    assigned = assign_nearest_centroid(estaciones, centroids)
    by_code = assigned.set_index("codigo_estacion")["comuna_codigo"].to_dict()
    assert by_code[101] == 10
    assert by_code[102] == 14
    assert 103 not in by_code
    assert assigned["distancia_haversine_km"].min() >= 0


def test_station_year_stats_media_std_p10_p90():
    pluvio = pd.DataFrame(
        {
            "codigo_estacion": [1] * 4,
            "anio": [2023] * 4,
            "mes": [1, 2, 3, 4],
            "precip_mm": [10.0, 20.0, 30.0, 40.0],
            "n_eventos_intensos": [1, 2, 3, 4],
        }
    )
    stats = station_year_stats(pluvio)
    assert len(stats) == 1
    assert stats["precip_media_mm"].iloc[0] == pytest.approx(25.0)
    assert stats["precip_p10_mm"].iloc[0] == pytest.approx(13.0)
    assert stats["precip_p90_mm"].iloc[0] == pytest.approx(37.0)
    assert stats["precip_std_mm"].iloc[0] > 0
    assert stats["n_meses"].iloc[0] == 4


def test_indice_varia_entre_unidades_y_queda_en_0_1():
    frame = pd.DataFrame(
        {
            "precip_media_mm": [10.0, 80.0, 40.0],
            "precip_p90_mm": [20.0, 120.0, 50.0],
            "precip_std_mm": [1.0, 15.0, 5.0],
            "intensos_media": [2.0, 20.0, 8.0],
        }
    )
    idx = compose_index(frame)
    assert idx.min() >= 0
    assert idx.max() <= 1
    assert idx.nunique() == 3
    assert idx.iloc[1] > idx.iloc[2] > idx.iloc[0]


def test_minmax_constante_es_cero_no_nan():
    scaled = minmax(pd.Series([0.5, 0.5, 0.5]))
    assert list(scaled) == [0.0, 0.0, 0.0]


def test_expande_anual_a_12_meses():
    annual = pd.DataFrame({"comuna_codigo": [10], "anio": [2023], "idx_riesgo_clima": [0.7]})
    monthly = expand_annual_to_months(annual)
    assert len(monthly) == 12
    assert monthly["idx_riesgo_clima"].nunique() == 1


def test_filtra_meses_con_poca_cobertura():
    pluvio = pd.DataFrame(
        {
            "codigo_estacion": [1, 1],
            "anio": [2012, 2014],
            "mes": [1, 3],
            "precip_mm": [0.0, 3.0],
            "n_eventos_intensos": [0, 2],
            "n_minutos_validos": [4, 20_000],
        }
    )
    kept, discarded = filter_coverage(pluvio, min_minutos=10_000)
    assert discarded == 1
    assert len(kept) == 1
    assert kept["anio"].iloc[0] == 2014
