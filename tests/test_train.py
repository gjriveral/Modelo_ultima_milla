from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.modeling.train import (
    LGBM_PARAMS,
    RIDGE_ALPHA,
    TREE_SEARCH,
    XGB_PARAMS,
    group_splits,
    make_ridge,
    pick_best,
    require_dataset_path,
    resolve_group_n_splits,
    score_fold,
    summarize_folds,
    time_splits,
    tree_candidate_grid,
)


def test_falta_dataset_falla(tmp_path: Path):
    missing = tmp_path / "dataset_modelo.parquet"
    with pytest.raises(FileNotFoundError, match="metricas_modelo.csv"):
        require_dataset_path(missing)


def test_espacio_busqueda_arboles():
    assert TREE_SEARCH["max_depth"] == [2, 3, 4, 5]
    assert TREE_SEARCH["min_child"] == [1, 5, 10, 20]
    assert TREE_SEARCH["reg_alpha"] == [0.0, 0.1, 1.0, 5.0]
    assert TREE_SEARCH["reg_lambda"] == [0.0, 0.1, 1.0, 5.0]
    assert TREE_SEARCH["learning_rate"] == [0.01, 0.03, 0.1]
    grid = tree_candidate_grid(n=12, seed=0)
    depths = {row["max_depth"] for row in grid}
    assert depths == set(TREE_SEARCH["max_depth"])
    assert XGB_PARAMS["subsample"] < 1
    assert XGB_PARAMS["colsample_bytree"] < 1
    assert LGBM_PARAMS["subsample"] < 1
    assert LGBM_PARAMS["colsample_bytree"] < 1
    assert XGB_PARAMS["n_estimators"] <= 500
    assert LGBM_PARAMS["n_estimators"] <= 500


def test_group_splits_dejan_comunas_fuera():
    groups = np.array([10, 10, 14, 14, 15, 15])
    splits = group_splits(groups, n_splits=3)
    assert len(splits) == 3
    for train_idx, test_idx in splits:
        train_g = set(groups[train_idx])
        test_g = set(groups[test_idx])
        assert train_g.isdisjoint(test_g)
        assert len(test_g) == 1


def test_time_splits_no_cortan_el_calendario():
    periodos = np.array([2023 * 12 + 1] * 3 + [2023 * 12 + 2] * 3 + [2023 * 12 + 3] * 3 + [2023 * 12 + 4] * 3)
    splits = time_splits(periodos, n_splits=3)
    assert len(splits) >= 2
    for train_idx, test_idx in splits:
        train_p = set(periodos[train_idx])
        test_p = set(periodos[test_idx])
        assert train_p.isdisjoint(test_p)
        assert max(train_p) < min(test_p)


def test_persistencia_es_mes_anterior_misma_comuna():
    frame = pd.DataFrame(
        {
            "comuna_codigo": [10, 10, 14, 14],
            "anio": [2023, 2023, 2023, 2023],
            "mes": [1, 2, 1, 2],
            "y": [1.2, 1.5, 2.0, 2.4],
        }
    )
    persist = frame.groupby("comuna_codigo")["y"].shift(1)
    assert pd.isna(persist.iloc[0])
    assert persist.iloc[1] == pytest.approx(1.2)
    assert persist.iloc[3] == pytest.approx(2.0)


def test_score_y_resumen_entre_folds():
    y = np.array([1.0, 2.0, 3.0, 4.0])
    pred = np.array([1.1, 1.8, 2.7, 4.2])
    one = score_fold(y, pred)
    assert one["n_test"] == 4
    assert one["mae"] > 0
    summary = summarize_folds([one, {"r2": 0.5, "rmse": 1.0, "mae": 0.8, "n_test": 3}])
    assert summary["n_folds"] == 2
    assert "r2_std" in summary
    assert "rmse_mean" in summary


def test_pick_best_prioriza_groupkfold_r2():
    rows = [
        {"modelo": "lightgbm", "esquema_cv": "GroupKFold", "r2_mean": 0.25, "rmse_mean": 8.0},
        {"modelo": "xgboost", "esquema_cv": "GroupKFold", "r2_mean": 0.22, "rmse_mean": 8.2},
        {"modelo": "xgboost", "esquema_cv": "TimeSeriesSplit", "r2_mean": 0.40, "rmse_mean": 5.0},
        {"modelo": "persistencia", "esquema_cv": "GroupKFold", "r2_mean": -1.0, "rmse_mean": 15.0},
    ]
    best = pick_best(rows)
    assert best["modelo"] == "lightgbm"
    assert best["esquema_cv"] == "GroupKFold"


def test_groupkfold_logo_si_menos_de_5_comunas():
    n_splits, modo = resolve_group_n_splits(3)
    assert n_splits == 3
    assert modo == "leave_one_group_out"
    n_ok, modo_ok = resolve_group_n_splits(14)
    assert n_ok == 5
    assert modo_ok == "group_kfold"


def test_ridge_usa_standard_scaler_y_reporta_alpha():
    from sklearn.preprocessing import StandardScaler

    pipe = make_ridge()
    assert any(isinstance(step, StandardScaler) for _, step in pipe.steps)
    assert pipe.named_steps["model"].alpha == RIDGE_ALPHA
    assert RIDGE_ALPHA > 0
