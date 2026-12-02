import math

import numpy as np
import pandas as pd
import pytest

from src.features.build_features import (
    CIRCULAR_FORBIDDEN,
    DICTIONARY,
    FEATURE_COLS,
    TARGET,
    TASA_ESCALA,
    aforo_features,
    assert_features_not_circular,
    previous_month,
    require_panel_path,
    siniestralidad_features,
    spatial_lag_previous,
)


def test_falta_panel_falla(tmp_path):
    missing = tmp_path / "comuna_mes_integrado.parquet"
    with pytest.raises(FileNotFoundError, match="dataset_modelo.parquet"):
        require_panel_path(missing)


def test_target_no_mezcla_siniestralidad():
    target_doc = next(row for row in DICTIONARY if row["variable"] == TARGET)
    assert target_doc["rol"] == "target"
    assert "n_siniestros" not in target_doc["formula"] or "NO entra" in target_doc["formula"]
    assert TARGET not in FEATURE_COLS
    assert "n_siniestros" not in FEATURE_COLS
    assert "tasa_siniestros" in FEATURE_COLS


def test_diccionario_cubre_todas_las_derivadas():
    names = {row["variable"] for row in DICTIONARY}
    assert TARGET in names
    assert set(FEATURE_COLS).issubset(names)
    for row in DICTIONARY:
        assert row["formula"].strip()
        assert row["rol"] in {"id", "target", "predictor"}


def test_tasas_normalizadas_por_aforo():
    panel = pd.DataFrame(
        {
            "tpd_suma": [1000.0, 0.0, np.nan],
            "n_siniestros": [10, 5, 7],
            "n_heridos": [4, 1, 2],
            "n_muertos": [1, 0, 0],
        }
    )
    feats = siniestralidad_features(panel)
    assert feats.loc[0, "tasa_siniestros"] == pytest.approx(TASA_ESCALA * 10 / 1000)
    assert feats.loc[0, "tasa_heridos"] == pytest.approx(TASA_ESCALA * 4 / 1000)
    assert feats.loc[0, "tasa_muertos"] == pytest.approx(TASA_ESCALA * 1 / 1000)
    assert pd.isna(feats.loc[1, "tasa_siniestros"])
    assert pd.isna(feats.loc[2, "tasa_siniestros"])


def test_shares_suman_uno():
    panel = pd.DataFrame(
        {
            "tpd_suma": [100.0],
            "autos_suma": [40.0],
            "motos_suma": [30.0],
            "buses_suma": [10.0],
            "camiones_suma": [15.0],
            "otros_suma": [5.0],
        }
    )
    feats = aforo_features(panel)
    total = (
        feats["share_autos"]
        + feats["share_motos"]
        + feats["share_buses"]
        + feats["share_camiones"]
        + feats["share_otros"]
    )
    assert total.iloc[0] == pytest.approx(1.0)


def test_rezago_espacial_usa_mes_anterior_no_contemporaneo():
    assert previous_month(2023, 1) == (2022, 12)
    assert previous_month(2023, 4) == (2023, 3)
    frame = pd.DataFrame(
        {
            "comuna_codigo": [10, 14, 15, 10, 14, 15],
            "anio": [2023, 2023, 2023, 2023, 2023, 2023],
            "mes": [1, 1, 1, 2, 2, 2],
            TARGET: [1.0, 2.0, 3.0, 10.0, 20.0, 30.0],
        }
    )
    neighbors = {10: [14], 14: [10, 15], 15: [14]}
    weights = {10: [1.0], 14: [1.0, 1.0], 15: [1.0]}
    lag = spatial_lag_previous(frame, TARGET, neighbors, weights)
    jan = lag.iloc[:3]
    feb = lag.iloc[3:]
    assert jan.isna().all()
    assert feb.iloc[0] == pytest.approx(2.0)
    assert feb.iloc[1] == pytest.approx((1.0 + 3.0) / 2)
    assert feb.iloc[2] == pytest.approx(2.0)
    assert feb.iloc[1] != pytest.approx((10.0 + 30.0) / 2)


def test_assert_circular_detecta_tv_en_x(monkeypatch):
    from src.features import build_features as mod

    frame = pd.DataFrame({col: [1.0] for col in FEATURE_COLS})
    frame[TARGET] = [2.0]
    assert_features_not_circular(frame)

    leaked = frame.copy()
    leaked["indice_congestion_p85_media"] = [3.0]
    monkeypatch.setattr(mod, "FEATURE_COLS", (*FEATURE_COLS, "indice_congestion_p85_media"))
    with pytest.raises(ValueError, match="circulares"):
        mod.assert_features_not_circular(leaked)


def test_estacionalidad_mes_1():
    from src.features.build_features import seasonality_features

    feats = seasonality_features(pd.DataFrame({"mes": [1, 4, 7]}))
    assert feats.loc[0, "mes_sin"] == pytest.approx(math.sin(2 * math.pi / 12))
    assert feats.loc[0, "mes_cos"] == pytest.approx(math.cos(2 * math.pi / 12))


def test_forbidden_set_cubre_tv():
    assert "indice_congestion_p85_media" in CIRCULAR_FORBIDDEN
    assert "n_corredores_tv" in CIRCULAR_FORBIDDEN
