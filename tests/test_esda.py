from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Polygon

from src.spatial.esda import (
    LISA_LABELS,
    MAP_DPI,
    TASA_ESCALA,
    aggregate_comuna,
    analyze_variable,
    classify_lisa,
    plot_lisa_map,
    queen_weights,
    require_panel_path,
    write_esda_log,
)


def test_falta_panel_falla_con_mensaje_claro(tmp_path: Path):
    missing = tmp_path / "comuna_mes_integrado.parquet"
    with pytest.raises(FileNotFoundError, match="lisa_map.png") as exc:
        require_panel_path(missing)
    assert str(missing) in str(exc.value)


def test_tasa_siniestralidad_es_siniestros_sobre_tpd():
    panel = pd.DataFrame(
        {
            "comuna_codigo": [10, 10, 14],
            "comuna": ["La Candelaria", "La Candelaria", "El Poblado"],
            "comuna_tipo": ["comuna", "comuna", "comuna"],
            "anio": [2023, 2023, 2023],
            "mes": [1, 2, 1],
            "n_siniestros": [10, 30, 5],
            "tpd_suma": [1000.0, 3000.0, 10000.0],
            "indice_congestion_p85_media": [1.2, 1.6, 3.0],
        }
    )
    out = aggregate_comuna(panel).set_index("comuna_codigo")
    assert out.loc[10, "tasa_siniestralidad"] == pytest.approx(TASA_ESCALA * 40 / 4000)
    assert out.loc[14, "tasa_siniestralidad"] == pytest.approx(TASA_ESCALA * 5 / 10000)
    assert out.loc[10, "indice_congestion_p85"] == pytest.approx(1.4)


def test_tasa_sin_tpd_queda_nan():
    panel = pd.DataFrame(
        {
            "comuna_codigo": [1],
            "comuna": ["Popular"],
            "comuna_tipo": ["comuna"],
            "anio": [2023],
            "mes": [1],
            "n_siniestros": [20],
            "tpd_suma": [pd.NA],
            "indice_congestion_p85_media": [pd.NA],
        }
    )
    out = aggregate_comuna(panel)
    assert pd.isna(out.loc[0, "tasa_siniestralidad"])
    assert pd.isna(out.loc[0, "indice_congestion_p85"])


def test_classify_lisa_cuadrantes():
    assert classify_lisa(1, 0.01) == "HH"
    assert classify_lisa(3, 0.01) == "LL"
    assert classify_lisa(4, 0.01) == "HL"
    assert classify_lisa(2, 0.01) == "LH"
    assert classify_lisa(1, 0.20) == "NS"
    assert set(LISA_LABELS.values()) == {"HH", "LH", "LL", "HL"}


def test_queen_conecta_poligonos_adyacentes():
    gdf = gpd.GeoDataFrame(
        {
            "comuna_codigo": [10, 14, 15],
            "geometry": [
                Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
                Polygon([(1, 0), (2, 0), (2, 1), (1, 1)]),
                Polygon([(2, 0), (3, 0), (3, 1), (2, 1)]),
            ],
        },
        crs="EPSG:4326",
    )
    w = queen_weights(gdf)
    assert w.n == 3
    neigh = {int(k): sorted(int(i) for i in v) for k, v in w.neighbors.items()}
    assert neigh[10] == [14]
    assert neigh[14] == [10, 15]
    assert neigh[15] == [14]


def test_lisa_map_se_escribe_a_300_dpi(tmp_path: Path):
    gdf = gpd.GeoDataFrame(
        {
            "comuna_codigo": [10, 14],
            "comuna": ["La Candelaria", "El Poblado"],
            "cluster": ["HH", "LL"],
            "geometry": [
                Polygon([(-75.58, 6.24), (-75.56, 6.24), (-75.56, 6.26), (-75.58, 6.26)]),
                Polygon([(-75.58, 6.20), (-75.56, 6.20), (-75.56, 6.22), (-75.58, 6.22)]),
            ],
        },
        crs="EPSG:4326",
    )
    out = tmp_path / "lisa_map.png"
    plot_lisa_map(
        gdf,
        {"tasa_siniestralidad": gdf},
        {"tasa_siniestralidad": "Tasa"},
        out,
        dpi=MAP_DPI,
    )
    assert out.exists()
    assert out.stat().st_size > 1000
    from PIL import Image

    with Image.open(out) as img:
        dpi = img.info.get("dpi")
        assert dpi is not None
        assert abs(float(dpi[0]) - MAP_DPI) < 1


def test_esda_log_siempre_guarda_I_y_p_sim(tmp_path: Path):
    path = tmp_path / "esda_log.csv"
    write_esda_log(
        path,
        panel_path=Path("comuna_mes_integrado.parquet"),
        n_panel=100,
        n_unidades=21,
        queen_n=21,
        queen_aristas=40,
        metas={
            "indice_congestion_p85": {
                "variable": "indice_congestion_p85",
                "I": 0.2,
                "p_sim": 0.04,
                "n_valid": 14,
                "n_sin_dato": 7,
                "motivo": "ok",
            },
            "tasa_siniestralidad": {
                "variable": "tasa_siniestralidad",
                "I": float("nan"),
                "p_sim": float("nan"),
                "n_valid": 3,
                "n_sin_dato": 18,
                "motivo": "n_insuficiente_para_moran",
            },
        },
    )
    log = pd.read_csv(path)
    assert set(log["variable"]) == {"indice_congestion_p85", "tasa_siniestralidad"}
    assert "I" in log.columns and "p_sim" in log.columns
    cong = log.loc[log["variable"] == "indice_congestion_p85"].iloc[0]
    assert cong["I"] == pytest.approx(0.2)
    assert cong["p_sim"] == pytest.approx(0.04)
    tasa = log.loc[log["variable"] == "tasa_siniestralidad"].iloc[0]
    assert pd.isna(tasa["I"])
    assert pd.isna(tasa["p_sim"])


def test_moran_con_cinco_unidades_se_calcula_y_se_marca_fragil():
    gdf = gpd.GeoDataFrame(
        {
            "comuna_codigo": [1, 2, 3, 4, 5],
            "geometry": [
                Polygon([(i, 0), (i + 1, 0), (i + 1, 1), (i, 1)]) for i in range(5)
            ],
        },
        crs="EPSG:4326",
    )
    values = pd.Series([1.0, 1.2, 0.8, 1.5, 0.9], index=[1, 2, 3, 4, 5])
    meta, local = analyze_variable(gdf, values, "indice_congestion_p85")
    assert meta["n_valid"] == 5
    assert meta["fragil"] is True
    assert meta["motivo"] == "n_menor_a_8_moran_fragil"
    assert pd.notna(meta["I"])
    assert pd.notna(meta["p_sim"])
    assert len(local) == 5


def test_analyze_variable_con_n_bajo_persiste_nan():
    gdf = gpd.GeoDataFrame(
        {
            "comuna_codigo": [10, 14],
            "geometry": [
                Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]),
                Polygon([(1, 0), (2, 0), (2, 1), (1, 1)]),
            ],
        },
        crs="EPSG:4326",
    )
    values = pd.Series([1.2, float("nan")], index=[10, 14])
    meta, _local = analyze_variable(gdf, values, "indice_congestion_p85")
    assert "I" in meta and "p_sim" in meta
    assert pd.isna(meta["I"])
    assert meta["n_valid"] == 1
