from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.modeling.explain import (
    DEPENDENCE_VARS,
    is_tree_estimator,
    plot_variable_ausente,
    require_model_path,
    shap_by_comuna,
    shap_valores_largos,
)


def test_falta_modelo_falla(tmp_path: Path):
    missing = tmp_path / "modelo_mejor.joblib"
    with pytest.raises(FileNotFoundError, match="shap_por_comuna.csv"):
        require_model_path(missing)


def test_is_tree_estimator():
    class XGBRegressor:
        pass

    class LGBMRegressor:
        pass

    class Ridge:
        pass

    assert is_tree_estimator(XGBRegressor())
    assert is_tree_estimator(LGBMRegressor())
    assert not is_tree_estimator(Ridge())
    assert not is_tree_estimator(None)


def test_shap_promedio_por_comuna():
    labeled = pd.DataFrame(
        {
            "comuna": ["La Candelaria", "La Candelaria", "El Poblado"],
            "comuna_codigo": [10, 10, 14],
        }
    )
    values = np.array([[1.0, -2.0], [3.0, -4.0], [0.5, 0.5]])
    table = shap_by_comuna(labeled, values, ["tpd_suma", "precip_mm_acum"])
    cand = table.loc[(table["comuna_codigo"] == 10) & (table["variable"] == "tpd_suma")].iloc[0]
    assert cand["shap_mean"] == pytest.approx(2.0)
    assert cand["shap_abs_mean"] == pytest.approx(2.0)
    assert cand["n"] == 2


def test_shap_valores_largos_no_recalcula_forma():
    labeled = pd.DataFrame(
        {
            "comuna": ["La Candelaria", "El Poblado"],
            "anio": [2024, 2024],
            "mes": [3, 11],
            "tpd_suma": [10.0, 20.0],
            "precip_mm_acum": [1.5, np.nan],
        }
    )
    values = np.array([[0.1, -0.2], [0.3, 0.4]])
    long = shap_valores_largos(labeled, values, ["tpd_suma", "precip_mm_acum"])
    assert list(long.columns) == ["comuna", "periodo", "variable", "valor_shap", "valor_variable"]
    assert len(long) == 4
    row = long.loc[
        (long["comuna"] == "El Poblado") & (long["variable"] == "precip_mm_acum")
    ].iloc[0]
    assert row["periodo"] == "2024-11"
    assert row["valor_shap"] == pytest.approx(0.4)
    assert np.isnan(row["valor_variable"])


def test_dependence_ausente_escribe_png(tmp_path: Path):
    out = tmp_path / "shap_dependence_idx_habitat.png"
    plot_variable_ausente("idx_habitat", out, "columna 100% NaN")
    assert out.exists()
    assert out.stat().st_size > 500


def test_dependence_vars_son_los_tres_indices():
    assert DEPENDENCE_VARS == ("idx_habitat", "idx_tejido_social", "idx_pobreza")
