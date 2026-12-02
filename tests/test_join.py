from pathlib import Path

import pandas as pd
import pytest

from src.spatial.join import (
    _weighted_mean,
    aggregate_tiempos,
    load_comunas,
    load_corredor_pesos,
    map_corredor_to_eje,
    report_corredores_sin_peso,
    sjoin_points,
)


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "comunas_min.geojson"


def test_sjoin_punto_a_poligono():
    comunas = load_comunas(FIXTURE)
    points = pd.DataFrame(
        {
            "id": [1, 2, 3],
            "lon": [-75.57, -75.57, -75.50],
            "lat": [6.25, 6.21, 6.25],
        }
    )
    joined = sjoin_points(points, "lon", "lat", comunas)
    by_id = joined.set_index("id")["comuna_codigo"].to_dict()
    assert by_id[1] == 10
    assert by_id[2] == 14
    assert pd.isna(by_id[3])


def test_pesos_reemplazan_incluir_binario():
    table = load_corredor_pesos()
    assert "length_share" in table.columns
    assert "incluir" not in table.columns
    assert table["length_share"].min() >= 0.05
    assert table["corredor_canonico"].nunique() >= 1
    assert 10 in set(table["comuna_codigo"].astype(int))


def test_promedio_ponderado_excluye_mes_sin_dato_sin_reescalar():
    tv = pd.DataFrame(
        {
            "corredor": ["Avenida El Poblado", "Avenida Guayabal", "Avenida El Poblado"],
            "sentido": ["N", "S", "N"],
            "anio": [2024, 2024, 2024],
            "mes": [1, 1, 2],
            "indice_congestion_media": [2.0, 4.0, 2.0],
            "indice_congestion_p85": [2.0, 4.0, 2.0],
        }
    )
    pesos = pd.DataFrame(
        {
            "corredor_canonico": ["Avenida El Poblado", "Avenida Guayabal"],
            "comuna_codigo": [10, 10],
            "comuna_nombre": ["La Candelaria", "La Candelaria"],
            "length_share": [0.7, 0.3],
        }
    )
    grouped, _log = aggregate_tiempos(tv, pesos)
    by_mes = grouped.set_index("mes")
    assert by_mes.loc[1, "indice_congestion_p85_media"] == pytest.approx(0.7 * 2.0 + 0.3 * 4.0)
    # Mes 2: solo Poblado. No se infla su 0.7 a 1 a priori; w*x/w = 2.0
    assert by_mes.loc[2, "indice_congestion_p85_media"] == pytest.approx(2.0)
    assert int(by_mes.loc[1, "n_corredores_tv"]) == 2
    assert int(by_mes.loc[2, "n_corredores_tv"]) == 1


def test_eje_sin_peso_no_entra_y_se_lista():
    tv = pd.DataFrame(
        {
            "corredor": ["Calle 46 - Bombona", "Avenida El Poblado"],
            "sentido": ["E", "N"],
            "anio": [2024, 2024],
            "mes": [1, 1],
            "indice_congestion_media": [9.0, 2.0],
            "indice_congestion_p85": [9.0, 2.0],
        }
    )
    pesos = pd.DataFrame(
        {
            "corredor_canonico": ["Avenida El Poblado"],
            "comuna_codigo": [14],
            "comuna_nombre": ["El Poblado"],
            "length_share": [0.66],
        }
    )
    grouped, _log = aggregate_tiempos(tv, pesos)
    assert grouped["indice_congestion_p85_media"].iloc[0] == pytest.approx(2.0)
    assert set(grouped["comuna_codigo"]) == {14}
    sin_peso = report_corredores_sin_peso(tv, pesos)
    assert "Calle 46 - Bombona" in set(sin_peso["corredor"])
    assert "Avenida El Poblado" not in set(sin_peso["corredor"])


def test_calzadas_del_mismo_eje_comparten_peso():
    assert map_corredor_to_eje("Calle 44 - San Juan Calzada Norte") == map_corredor_to_eje(
        "Avenida San Juan"
    )
    tv = pd.DataFrame(
        {
            "corredor": ["Calle 44 - San Juan Calzada Norte", "Avenida San Juan"],
            "sentido": ["E", "O"],
            "anio": [2024, 2024],
            "mes": [1, 1],
            "indice_congestion_media": [1.0, 3.0],
            "indice_congestion_p85": [1.0, 3.0],
        }
    )
    pesos = pd.DataFrame(
        {
            "corredor_canonico": ["Avenida San Juan / Calle 44"],
            "comuna_codigo": [10],
            "comuna_nombre": ["La Candelaria"],
            "length_share": [0.34],
        }
    )
    grouped, _log = aggregate_tiempos(tv, pesos)
    assert grouped["indice_congestion_p85_media"].iloc[0] == pytest.approx(2.0)
    assert int(grouped["n_corredores_tv"].iloc[0]) == 1


def test_weighted_mean_divide_por_pesos_presentes():
    values = pd.Series([10.0, None, 20.0])
    weights = pd.Series([0.5, 0.3, 0.2])
    assert _weighted_mean(values, weights) == pytest.approx((0.5 * 10 + 0.2 * 20) / 0.7)
