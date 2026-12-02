"""Tabla 8 y búsqueda de hiperparámetros sin la fuga de la serie gemela.

La evaluación principal usa cuatro grupos (Belén y Laureles Estadio juntos).
El rezago espacial se reconstruye dentro de cada pliegue ocultando la y de
prueba. Los hiperparámetros de XGBoost y LightGBM se eligen sobre esa misma
partición, con 40 combinaciones aleatorias más las forzadas para cubrir cada
valor de cada eje (58 únicas, semilla 42) y parada temprana de 30 rondas
sobre el último 20 % de periodos de entrenamiento con y finita.

Una pasada anidada repite la búsqueda dentro de cada pliegue externo, sobre
los grupos que quedan, y solo entonces evalúa el pliegue externo. Esa es la
cifra que no usa la partición de prueba para elegir el modelo.

Los hiperparámetros del manuscrito (elegidos en la partición de cinco grupos)
se conservan como referencia, no como selección.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.features.build_features import TARGET
from src.features.lag_seguro import spatial_lag_t_minus_1
from src.modeling.particion import ETIQUETA_SIN_FUGA, splits_sin_fuga, splits_una_comuna
from src.modeling.train import (
    EARLY_STOP_VAL_FRAC,
    LGBM_PARAMS,
    RANDOM_STATE,
    RIDGE_ALPHA,
    XGB_PARAMS,
    _fit_tree,
    _merge_in_out,
    make_lightgbm,
    make_ridge,
    make_xgboost,
    score_fold,
    summarize_folds,
    tree_candidate_grid,
    usable_features,
    validation_from_train,
)

HP_MANUSCRITO = {
    "xgboost": {
        "max_depth": 4,
        "min_child_weight": 20,
        "min_child_samples": 20,
        "reg_alpha": 0.1,
        "reg_lambda": 0.1,
        "learning_rate": 0.1,
        "n_estimators": 500,
    },
    "lightgbm": {
        "max_depth": 4,
        "min_child_weight": 1,
        "min_child_samples": 1,
        "reg_alpha": 0.0,
        "reg_lambda": 0.1,
        "learning_rate": 0.1,
        "n_estimators": 500,
    },
}


def matriz_con_lag(
    frame: pd.DataFrame,
    features: list[str],
    neighbors: dict[int, list[int]],
    weights: dict[int, list[float]],
    hidden: np.ndarray,
    recomputar_lag: bool = True,
) -> pd.DataFrame:
    X = frame[features].copy()
    if recomputar_lag and "lag_espacial_y" in X.columns:
        X["lag_espacial_y"] = spatial_lag_t_minus_1(
            frame, TARGET, neighbors, weights, hidden=hidden
        ).to_numpy()
    return X


def _evaluar_modelo(
    nombre: str,
    factory,
    frame: pd.DataFrame,
    features: list[str],
    y: np.ndarray,
    persist: np.ndarray,
    splits: list[tuple[str, np.ndarray, np.ndarray]],
    neighbors: dict[int, list[int]],
    weights: dict[int, list[float]],
    periodos: np.ndarray,
    usar_arbol: bool,
    recomputar_lag: bool = True,
) -> tuple[list[dict[str, float]], list[dict[str, object]]]:
    scores = []
    detalle = []
    for nombre_grupo, train_idx, test_idx in splits:
        X = matriz_con_lag(
            frame,
            features,
            neighbors,
            weights,
            hidden=test_idx,
            recomputar_lag=recomputar_lag,
        )
        if nombre == "persistencia":
            pred_te = persist[test_idx]
            pred_tr = persist[train_idx]
        else:
            if usar_arbol:
                fit_idx, val_idx = validation_from_train(
                    train_idx, periodos, frac=EARLY_STOP_VAL_FRAC, y=y
                )
                model = _fit_tree(factory, X, y, fit_idx, val_idx)
            else:
                model = factory()
                model.fit(X.iloc[train_idx], y[train_idx])
            pred_te = np.asarray(model.predict(X.iloc[test_idx]), dtype=float)
            pred_tr = np.asarray(model.predict(X.iloc[train_idx]), dtype=float)
        out_s = score_fold(y[test_idx], pred_te)
        in_s = score_fold(y[train_idx], pred_tr)
        merged = _merge_in_out(out_s, in_s)
        scores.append(merged)
        detalle.append(
            {
                "grupo": nombre_grupo,
                "etiqueta": ETIQUETA_SIN_FUGA.get(nombre_grupo, nombre_grupo),
                "n_test": int(out_s["n_test"]),
                "r2": out_s["r2"],
                "rmse": out_s["rmse"],
                "mae": out_s["mae"],
                "r2_in": in_s["r2"],
            }
        )
    return scores, detalle


def evaluar_particion(
    frame: pd.DataFrame,
    splits: list[tuple[str, np.ndarray, np.ndarray]],
    neighbors: dict[int, list[int]],
    weights: dict[int, list[float]],
    hiperparametros: dict[str, dict[str, object]] | None = None,
    esquema: str = "sin_fuga",
    recomputar_lag: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """R², RMSE y MAE por pliegue y el resumen media ± desviación."""
    features = usable_features(frame)
    y = frame[TARGET].to_numpy(dtype=float)
    periodos = frame["periodo"].to_numpy()
    persist = frame["y_persist"].to_numpy(dtype=float)
    hp = hiperparametros or {}
    specs = {
        "xgboost": (lambda: make_xgboost(hp.get("xgboost")), True),
        "lightgbm": (lambda: make_lightgbm(hp.get("lightgbm")), True),
        "ridge": (make_ridge, False),
        "persistencia": (None, False),
    }
    resumen_rows = []
    detalle_rows = []
    for nombre, (factory, es_arbol) in specs.items():
        scores, detalle = _evaluar_modelo(
            nombre,
            factory,
            frame,
            features,
            y,
            persist,
            splits,
            neighbors,
            weights,
            periodos,
            usar_arbol=es_arbol,
            recomputar_lag=recomputar_lag,
        )
        summary = summarize_folds(scores)
        resumen_rows.append(
            {
                "modelo": nombre,
                "esquema": esquema,
                "r2_mean": summary["r2_mean"],
                "r2_std": summary["r2_std"],
                "rmse_mean": summary["rmse_mean"],
                "rmse_std": summary["rmse_std"],
                "mae_mean": summary["mae_mean"],
                "mae_std": summary["mae_std"],
                "r2_in_mean": summary["r2_in_mean"],
                "n_folds": int(summary["n_folds"]),
                "ridge_alpha": RIDGE_ALPHA if nombre == "ridge" else pd.NA,
            }
        )
        for row in detalle:
            row["modelo"] = nombre
            row["esquema"] = esquema
            detalle_rows.append(row)
    return pd.DataFrame(resumen_rows), pd.DataFrame(detalle_rows)


def _r2_de_combinacion(
    combo: dict[str, object],
    nombre: str,
    frame: pd.DataFrame,
    features: list[str],
    y: np.ndarray,
    splits: list[tuple[str, np.ndarray, np.ndarray]],
    neighbors,
    weights,
    periodos: np.ndarray,
) -> float:
    factory = (lambda c=combo: make_xgboost(c)) if nombre == "xgboost" else (lambda c=combo: make_lightgbm(c))
    scores, _ = _evaluar_modelo(
        nombre,
        factory,
        frame,
        features,
        y,
        np.full(len(y), np.nan),
        splits,
        neighbors,
        weights,
        periodos,
        usar_arbol=True,
    )
    return float(summarize_folds(scores)["r2_mean"])


def buscar_hiperparametros(
    frame: pd.DataFrame,
    splits: list[tuple[str, np.ndarray, np.ndarray]],
    neighbors,
    weights,
    seed: int = RANDOM_STATE,
) -> dict[str, dict[str, object]]:
    """58 combinaciones, la misma muestra para XGBoost y LightGBM."""
    candidatos = tree_candidate_grid(seed=seed)
    features = usable_features(frame)
    y = frame[TARGET].to_numpy(dtype=float)
    periodos = frame["periodo"].to_numpy()
    elegidos: dict[str, dict[str, object]] = {}
    for nombre in ("xgboost", "lightgbm"):
        mejor = None
        mejor_r2 = -np.inf
        for combo in candidatos:
            r2 = _r2_de_combinacion(
                combo, nombre, frame, features, y, splits, neighbors, weights, periodos
            )
            if np.isfinite(r2) and r2 > mejor_r2:
                mejor_r2 = r2
                mejor = dict(combo)
                mejor["r2_seleccion"] = r2
        if mejor is None:
            base = XGB_PARAMS if nombre == "xgboost" else LGBM_PARAMS
            mejor = {k: base[k] for k in ("max_depth", "min_child_weight", "reg_alpha", "reg_lambda", "learning_rate", "n_estimators") if k in base}
            mejor["min_child_samples"] = mejor.get("min_child_weight", 1)
            mejor["r2_seleccion"] = float("nan")
        elegidos[nombre] = mejor
    return elegidos


def evaluar_anidada(
    frame: pd.DataFrame,
    neighbors,
    weights,
    seed: int = RANDOM_STATE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Cada pliegue externo elige hiperparámetros solo con los otros grupos."""
    splits = splits_sin_fuga(frame)
    features = usable_features(frame)
    y = frame[TARGET].to_numpy(dtype=float)
    periodos = frame["periodo"].to_numpy()
    persist = frame["y_persist"].to_numpy(dtype=float)
    detalle = []
    for nombre_grupo, train_idx, test_idx in splits:
        internos = _splits_sobre_indices(frame, train_idx)
        sub = frame.iloc[train_idx].reset_index(drop=True)
        # Los índices internos quedan relativos a `sub`; la búsqueda usa `sub`.
        hp = buscar_hiperparametros(sub, internos, neighbors, weights, seed=seed)
        for nombre, factory_base, es_arbol in (
            ("xgboost", lambda hp=hp: make_xgboost(hp["xgboost"]), True),
            ("lightgbm", lambda hp=hp: make_lightgbm(hp["lightgbm"]), True),
            ("ridge", make_ridge, False),
            ("persistencia", None, False),
        ):
            scores, rows = _evaluar_modelo(
                nombre,
                factory_base,
                frame,
                features,
                y,
                persist,
                [(nombre_grupo, train_idx, test_idx)],
                neighbors,
                weights,
                periodos,
                usar_arbol=es_arbol,
            )
            row = rows[0]
            row["modelo"] = nombre
            row["esquema"] = "sin_fuga_anidada"
            if nombre in hp:
                row["max_depth"] = hp[nombre].get("max_depth")
                row["learning_rate"] = hp[nombre].get("learning_rate")
            detalle.append(row)
            _ = scores
    detalle_df = pd.DataFrame(detalle)
    resumen = []
    for nombre, bloque in detalle_df.groupby("modelo"):
        resumen.append(
            {
                "modelo": nombre,
                "esquema": "sin_fuga_anidada",
                "r2_mean": float(bloque["r2"].mean()),
                "r2_std": float(bloque["r2"].std(ddof=1)) if len(bloque) > 1 else 0.0,
                "rmse_mean": float(bloque["rmse"].mean()),
                "rmse_std": float(bloque["rmse"].std(ddof=1)) if len(bloque) > 1 else 0.0,
                "mae_mean": float(bloque["mae"].mean()),
                "mae_std": float(bloque["mae"].std(ddof=1)) if len(bloque) > 1 else 0.0,
                "n_folds": int(len(bloque)),
            }
        )
    return pd.DataFrame(resumen), detalle_df


def _splits_sobre_indices(
    frame: pd.DataFrame, indices: np.ndarray
) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """Pliegues sin fuga relativos a un subconjunto (índices 0..n-1 del submarco)."""
    sub = frame.iloc[indices].reset_index(drop=True)
    return splits_sin_fuga(sub)


def preparar_marco(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["comuna_codigo"] = pd.to_numeric(out["comuna_codigo"], errors="coerce").astype(int)
    out["anio"] = pd.to_numeric(out["anio"], errors="coerce").astype(int)
    out["mes"] = pd.to_numeric(out["mes"], errors="coerce").astype(int)
    out = out.sort_values(["anio", "mes", "comuna_codigo"]).reset_index(drop=True)
    out["periodo"] = out["anio"] * 12 + out["mes"]
    out["y_persist"] = out.groupby("comuna_codigo")[TARGET].shift(1)
    return out


def referencia_manuscrito(frame: pd.DataFrame, neighbors, weights) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hiperparámetros congelados del manuscrito, evaluados sin fuga."""
    return evaluar_particion(
        frame,
        splits_sin_fuga(frame),
        neighbors,
        weights,
        hiperparametros=HP_MANUSCRITO,
        esquema="sin_fuga_hp_manuscrito",
    )


def referencia_cinco_grupos(frame: pd.DataFrame, neighbors, weights) -> pd.DataFrame:
    resumen, _ = evaluar_particion(
        frame,
        splits_una_comuna(frame),
        neighbors,
        weights,
        hiperparametros=HP_MANUSCRITO,
        esquema="cinco_grupos_hp_manuscrito",
    )
    return resumen
