"""Entrena XGBoost, LightGBM, Ridge y persistencia ingenua.

Validacion (por separado, no anidada):
  - GroupKFold por comuna: generalizacion a comunas no vistas.
  - TimeSeriesSplit por periodo (anio-mes): estabilidad temporal.
    Se parte el calendario, no las filas, para no cortar un mes a la mitad.

Hiperparametros de arboles: busqueda sobre GroupKFold
  (max_depth, min_child_*, reg_alpha, reg_lambda, learning_rate)
  con n_estimators<=500 y early stopping en el 20% final de periodos
  del fold de entrenamiento (no del test).
  Ridge alpha=100 + StandardScalerFloorClip (piso de escala 1e-3, clip |z|<=8).
  Si hay <5 comunas con y, GroupKFold = leave-one-group-out.
  metricas_modelo.csv reporta R2/RMSE/MAE dentro y fuera de muestra.

Persistencia: yhat_{i,t} = y_{i,t-1} (misma comuna). No usa X.

El mejor modelo es el de mayor R2 medio fuera de muestra en GroupKFold.
Se reentrena en toda la muestra etiquetada (salvo persistencia) y se
guarda con joblib.

Salidas (nunca bajo RAW_DATA_DIR):
  reports/tables/metricas_modelo.csv
  data/processed/modelo_mejor.joblib
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.features.build_features import FEATURE_COLS, TARGET
from src.utils.config import PROCESSED_DIR, TABLES_DIR, assert_not_raw_output

DATASET_PATH = PROCESSED_DIR / "dataset_modelo.parquet"
OUT_METRICS = TABLES_DIR / "metricas_modelo.csv"
OUT_MODEL = PROCESSED_DIR / "modelo_mejor.joblib"
OUT_RIDGE_DEBUG = TABLES_DIR / "ridge_debug_timeseries.csv"
OUT_RIDGE_ALPHA = TABLES_DIR / "ridge_alpha_grid_timeseries.csv"
OUT_HP_SEARCH = TABLES_DIR / "hp_search_arboles.csv"

RANDOM_STATE = 42
N_SPLITS_GROUP = 5
N_SPLITS_TIME = 5
MIN_COMUNAS_GROUPKFOLD = 5
RIDGE_ALPHA = 100.0
N_SEARCH = 40

TREE_SEARCH = {
    "max_depth": [2, 3, 4, 5],
    "min_child": [1, 5, 10, 20],
    "reg_alpha": [0.0, 0.1, 1.0, 5.0],
    "reg_lambda": [0.0, 0.1, 1.0, 5.0],
    "learning_rate": [0.01, 0.03, 0.1],
}

XGB_PARAMS = {
    "max_depth": 3,
    "min_child_weight": 5,
    "subsample": 0.8,
    "colsample_bytree": 0.7,
    "n_estimators": 500,
    "learning_rate": 0.03,
    "reg_alpha": 0.0,
    "reg_lambda": 1.0,
    "objective": "reg:squarederror",
    "n_jobs": 1,
    "random_state": RANDOM_STATE,
    "tree_method": "hist",
}
LGBM_PARAMS = {
    "max_depth": 3,
    "min_child_weight": 5,
    "min_child_samples": 5,
    "subsample": 0.8,
    "colsample_bytree": 0.7,
    "n_estimators": 500,
    "learning_rate": 0.03,
    "reg_alpha": 0.0,
    "reg_lambda": 1.0,
    "n_jobs": 1,
    "random_state": RANDOM_STATE,
    "verbose": -1,
}
RIDGE_ALPHA_GRID = (1.0, 10.0, 100.0, 1000.0, 10000.0)
EARLY_STOP_VAL_FRAC = 0.2
ZERO_VAR_EPS = 1e-8
SCALER_MIN_SCALE = 1e-3
SCALER_Z_CLIP = 8.0


class StandardScalerFloorClip(StandardScaler):
    """StandardScaler que no divide por escala ~0 ni deja z-scores de regimen-shift.

    Diagnostico TimeSeriesSplit: share_otros tenia scale_~2e-5 en el fold 4
    (casi constante en train) y en test saltaba a ~1; otros_suma pasaba de
    miles a decenas de millones. El z-score llegaba a 5e4 y Ridge predecia
    300-1400 contra y~1.3. El Pipeline se reajusta en cada fold (sin fuga).
    """

    def fit(self, X, y=None):
        super().fit(X, y)
        self.scale_ = np.maximum(np.asarray(self.scale_, dtype=float), SCALER_MIN_SCALE)
        return self

    def transform(self, X, copy=None):
        z = super().transform(X, copy=copy)
        return np.clip(z, -SCALER_Z_CLIP, SCALER_Z_CLIP)

MISSING_DATASET_MSG = (
    "No existe {path}. Ejecuta primero src/features/build_features.py. "
    "No se entrena ni se escribe metricas_modelo.csv."
)


def require_dataset_path(path: Path | None = None) -> Path:
    target = path or DATASET_PATH
    if not target.exists():
        raise FileNotFoundError(MISSING_DATASET_MSG.format(path=target))
    return target


def usable_features(frame: pd.DataFrame) -> list[str]:
    cols = [col for col in FEATURE_COLS if col in frame.columns]
    return [col for col in cols if frame[col].notna().any()]


def load_labeled(path: Path | None = None) -> pd.DataFrame:
    frame = pd.read_parquet(require_dataset_path(path))
    labeled = frame.loc[pd.to_numeric(frame[TARGET], errors="coerce").notna()].copy()
    if labeled.empty:
        raise ValueError("No hay filas con y_p85_congestion. Revisa cobertura de tiempos de viaje.")
    labeled["comuna_codigo"] = pd.to_numeric(labeled["comuna_codigo"], errors="coerce").astype(int)
    labeled["anio"] = pd.to_numeric(labeled["anio"], errors="coerce").astype(int)
    labeled["mes"] = pd.to_numeric(labeled["mes"], errors="coerce").astype(int)
    labeled = labeled.sort_values(["anio", "mes", "comuna_codigo"]).reset_index(drop=True)
    labeled["periodo"] = labeled["anio"] * 12 + labeled["mes"]
    labeled["y_persist"] = labeled.groupby("comuna_codigo")[TARGET].shift(1)
    return labeled


def score_fold(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    yt = y_true[mask]
    yp = y_pred[mask]
    if yt.size < 2:
        return {"r2": np.nan, "rmse": np.nan, "mae": np.nan, "n_test": float(yt.size)}
    return {
        "r2": float(r2_score(yt, yp)),
        "rmse": float(np.sqrt(mean_squared_error(yt, yp))),
        "mae": float(mean_absolute_error(yt, yp)),
        "n_test": float(yt.size),
    }


def summarize_folds(fold_scores: list[dict[str, float]]) -> dict[str, float]:
    table = pd.DataFrame(fold_scores)
    out: dict[str, float] = {"n_folds": float(len(table))}
    for metric in ("r2", "rmse", "mae", "r2_in", "rmse_in", "mae_in"):
        if metric not in table.columns:
            out[f"{metric}_mean"] = float("nan")
            out[f"{metric}_std"] = float("nan")
            continue
        vals = pd.to_numeric(table[metric], errors="coerce")
        out[f"{metric}_mean"] = float(vals.mean()) if vals.notna().any() else float("nan")
        out[f"{metric}_std"] = float(vals.std(ddof=1)) if vals.notna().sum() > 1 else 0.0
    out["n_test_promedio"] = (
        float(pd.to_numeric(table["n_test"], errors="coerce").mean()) if "n_test" in table else float("nan")
    )
    out["n_train_promedio"] = (
        float(pd.to_numeric(table["n_train"], errors="coerce").mean()) if "n_train" in table else float("nan")
    )
    return out


def resolve_group_n_splits(n_groups: int, default: int = N_SPLITS_GROUP) -> tuple[int, str]:
    if n_groups < 2:
        raise ValueError(
            f"GroupKFold necesita al menos 2 comunas; hay {n_groups}. "
            "Amplia cobertura de corredores_comuna_pesos.csv."
        )
    if n_groups < MIN_COMUNAS_GROUPKFOLD:
        return n_groups, "leave_one_group_out"
    return min(default, n_groups), "group_kfold"


def group_splits(groups: np.ndarray, n_splits: int = N_SPLITS_GROUP) -> list[tuple[np.ndarray, np.ndarray]]:
    n_groups = int(pd.Series(groups).nunique())
    splits = min(n_splits, n_groups)
    if splits < 2:
        raise ValueError(
            f"GroupKFold necesita al menos 2 comunas; hay {n_groups}. "
            "Amplia cobertura de corredores_comuna_pesos.csv."
        )
    cv = GroupKFold(n_splits=splits)
    dummy = np.zeros(len(groups))
    return list(cv.split(dummy, dummy, groups))


def time_splits(periodos: np.ndarray, n_splits: int = N_SPLITS_TIME) -> list[tuple[np.ndarray, np.ndarray]]:
    unique = np.sort(np.unique(periodos))
    splits = min(n_splits, max(1, len(unique) - 1))
    if splits < 2 or len(unique) < 3:
        raise ValueError(
            f"TimeSeriesSplit necesita al menos 3 periodos; hay {len(unique)}."
        )
    cv = TimeSeriesSplit(n_splits=splits)
    out: list[tuple[np.ndarray, np.ndarray]] = []
    for train_p, test_p in cv.split(unique):
        train_set = set(unique[train_p].tolist())
        test_set = set(unique[test_p].tolist())
        train_idx = np.flatnonzero(np.isin(periodos, list(train_set)))
        test_idx = np.flatnonzero(np.isin(periodos, list(test_set)))
        if train_idx.size == 0 or test_idx.size == 0:
            continue
        out.append((train_idx, test_idx))
    return out


def make_ridge() -> Pipeline:
    return Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScalerFloorClip()),
            ("model", Ridge(alpha=RIDGE_ALPHA)),
        ]
    )


def make_xgboost(overrides: dict[str, object] | None = None):
    from xgboost import XGBRegressor

    params = dict(XGB_PARAMS)
    if overrides:
        params.update(overrides)
    return XGBRegressor(**params)


def make_lightgbm(overrides: dict[str, object] | None = None):
    from lightgbm import LGBMRegressor

    params = dict(LGBM_PARAMS)
    if overrides:
        params.update(overrides)
    return LGBMRegressor(**params)


def tree_candidate_grid(n: int = N_SEARCH, seed: int = RANDOM_STATE) -> list[dict[str, object]]:
    """Muestra del producto cartesiano que cubre todos los valores pedidos."""
    keys = ("max_depth", "min_child", "reg_alpha", "reg_lambda", "learning_rate")
    full = list(
        itertools.product(
            TREE_SEARCH["max_depth"],
            TREE_SEARCH["min_child"],
            TREE_SEARCH["reg_alpha"],
            TREE_SEARCH["reg_lambda"],
            TREE_SEARCH["learning_rate"],
        )
    )
    rng = np.random.default_rng(seed)
    take = min(n, len(full))
    chosen_idx = rng.choice(len(full), size=take, replace=False)
    # Fuerza al menos una combinacion con cada valor de cada eje.
    forced = []
    for axis, values in TREE_SEARCH.items():
        pos = keys.index("min_child" if axis == "min_child" else axis)
        for val in values:
            matches = [i for i, row in enumerate(full) if row[pos] == val]
            forced.append(int(rng.choice(matches)))
    idx = np.unique(np.concatenate([chosen_idx, np.asarray(forced, dtype=int)]))
    out = []
    for i in idx:
        depth, child, a, lam, lr = full[int(i)]
        out.append(
            {
                "max_depth": int(depth),
                "min_child_weight": int(child),
                "min_child_samples": int(child),
                "reg_alpha": float(a),
                "reg_lambda": float(lam),
                "learning_rate": float(lr),
                "n_estimators": 500,
            }
        )
    return out


def _factory_with(name: str, overrides: dict[str, object]):
    if name == "xgboost":
        return lambda: make_xgboost(overrides)
    return lambda: make_lightgbm(overrides)


def search_tree_params(
    X: pd.DataFrame,
    y: np.ndarray,
    splits: list[tuple[np.ndarray, np.ndarray]],
    periodos: np.ndarray,
) -> tuple[dict[str, dict[str, object]], pd.DataFrame]:
    candidates = tree_candidate_grid()
    rows: list[dict[str, object]] = []
    best: dict[str, dict[str, object]] = {}
    for name in ("xgboost", "lightgbm"):
        print(f"Busqueda {name}: {len(candidates)} combinaciones sobre GroupKFold")
        winner = None
        for i, combo in enumerate(candidates, start=1):
            factory = _factory_with(name, combo)
            summary = summarize_folds(
                eval_estimator(factory, X, y, splits, periodos=periodos, use_early_stopping=True)
            )
            rec = {
                "modelo": name,
                **combo,
                "r2_out": summary["r2_mean"],
                "r2_out_std": summary["r2_std"],
                "r2_in": summary["r2_in_mean"],
                "rmse_out": summary["rmse_mean"],
            }
            rows.append(rec)
            if winner is None or float(rec["r2_out"]) > float(winner["r2_out"]):
                winner = rec
            if i == 1 or i == len(candidates) or i % 10 == 0:
                print(
                    f"  {name} {i}/{len(candidates)} "
                    f"depth={combo['max_depth']} child={combo['min_child_weight']} "
                    f"a={combo['reg_alpha']} l={combo['reg_lambda']} lr={combo['learning_rate']} "
                    f"R2_out={summary['r2_mean']:.3f}"
                )
        assert winner is not None
        best[name] = {k: winner[k] for k in combo}
        print(
            f"  ganador {name}: depth={winner['max_depth']} child={winner['min_child_weight']} "
            f"alpha={winner['reg_alpha']} lambda={winner['reg_lambda']} lr={winner['learning_rate']} "
            f"R2_out={winner['r2_out']:.3f} R2_in={winner['r2_in']:.3f} "
            f"brecha={float(winner['r2_in']) - float(winner['r2_out']):.3f}"
        )
    table = pd.DataFrame(rows)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(assert_not_raw_output(OUT_HP_SEARCH), index=False, encoding="utf-8-sig")
    print(f"Escrito {OUT_HP_SEARCH} ({len(table)} filas)")
    return best, table


def _merge_in_out(out_s: dict[str, float], in_s: dict[str, float]) -> dict[str, float]:
    return {
        "r2": out_s["r2"],
        "rmse": out_s["rmse"],
        "mae": out_s["mae"],
        "n_test": out_s["n_test"],
        "r2_in": in_s["r2"],
        "rmse_in": in_s["rmse"],
        "mae_in": in_s["mae"],
        "n_train": in_s["n_test"],
    }


def validation_from_train(
    train_idx: np.ndarray,
    periodos: np.ndarray,
    frac: float = EARLY_STOP_VAL_FRAC,
    y: np.ndarray | None = None,
):
    """Ultimos periodos CON y finito del fold de train. No usa el fold de test
    ni meses que quedaron vacios tras la limpieza de TV tipico."""
    train_idx = np.asarray(train_idx)
    if train_idx.size < 8:
        return train_idx, np.array([], dtype=int)
    if y is not None:
        finite = np.isfinite(y[train_idx])
        if not finite.any():
            return train_idx, np.array([], dtype=int)
        usable_periods = np.sort(np.unique(periodos[train_idx][finite]))
    else:
        usable_periods = np.sort(np.unique(periodos[train_idx]))
    if usable_periods.size < 2:
        return train_idx, np.array([], dtype=int)
    n_val = max(1, int(round(len(usable_periods) * frac)))
    val_set = set(usable_periods[-n_val:].tolist())
    fit_set = set(usable_periods[:-n_val].tolist())
    if not fit_set:
        return train_idx, np.array([], dtype=int)
    fit_idx = train_idx[np.isin(periodos[train_idx], list(fit_set))]
    val_idx = train_idx[np.isin(periodos[train_idx], list(val_set))]
    if y is not None:
        fit_idx = fit_idx[np.isfinite(y[fit_idx])]
        val_idx = val_idx[np.isfinite(y[val_idx])]
    if fit_idx.size == 0 or val_idx.size == 0:
        return train_idx, np.array([], dtype=int)
    return fit_idx, val_idx


def _fit_tree(factory, X: pd.DataFrame, y: np.ndarray, fit_idx: np.ndarray, val_idx: np.ndarray):
    model = factory()
    name = type(model).__name__.lower()
    if val_idx.size < 2:
        model.fit(X.iloc[fit_idx], y[fit_idx])
        return model
    if "xgb" in name:
        model.set_params(early_stopping_rounds=30)
        model.fit(
            X.iloc[fit_idx],
            y[fit_idx],
            eval_set=[(X.iloc[val_idx], y[val_idx])],
            verbose=False,
        )
        return model
    if "lgbm" in name or "lightgbm" in name:
        model.fit(
            X.iloc[fit_idx],
            y[fit_idx],
            eval_set=[(X.iloc[val_idx], y[val_idx])],
            callbacks=[__import__("lightgbm").early_stopping(30, verbose=False)],
        )
        return model
    model.fit(X.iloc[fit_idx], y[fit_idx])
    return model


def eval_estimator(
    factory,
    X: pd.DataFrame,
    y: np.ndarray,
    splits: list[tuple[np.ndarray, np.ndarray]],
    periodos: np.ndarray | None = None,
    use_early_stopping: bool = False,
) -> list[dict[str, float]]:
    scores = []
    for train_idx, test_idx in splits:
        model = factory()
        if use_early_stopping and periodos is not None:
            fit_idx, val_idx = validation_from_train(train_idx, periodos, y=y)
            model = _fit_tree(factory, X, y, fit_idx, val_idx)
        else:
            model.fit(X.iloc[train_idx], y[train_idx])
        pred_te = np.asarray(model.predict(X.iloc[test_idx]), dtype=float)
        pred_tr = np.asarray(model.predict(X.iloc[train_idx]), dtype=float)
        scores.append(_merge_in_out(score_fold(y[test_idx], pred_te), score_fold(y[train_idx], pred_tr)))
    return scores


def eval_persistencia(
    y: np.ndarray,
    persist: np.ndarray,
    splits: list[tuple[np.ndarray, np.ndarray]],
) -> list[dict[str, float]]:
    scores = []
    for train_idx, test_idx in splits:
        scores.append(
            _merge_in_out(score_fold(y[test_idx], persist[test_idx]), score_fold(y[train_idx], persist[train_idx]))
        )
    return scores


def metrics_row(
    modelo: str,
    esquema: str,
    summary: dict[str, float],
    n_filas: int,
    n_comunas: int,
    n_periodos: int,
    ridge_alpha: float | None = None,
    groupkfold_modo: str = "",
) -> dict[str, object]:
    return {
        "modelo": modelo,
        "esquema_cv": esquema,
        "r2_mean": summary["r2_mean"],
        "r2_std": summary["r2_std"],
        "rmse_mean": summary["rmse_mean"],
        "rmse_std": summary["rmse_std"],
        "mae_mean": summary["mae_mean"],
        "mae_std": summary["mae_std"],
        "r2_in_mean": summary.get("r2_in_mean", float("nan")),
        "r2_in_std": summary.get("r2_in_std", float("nan")),
        "rmse_in_mean": summary.get("rmse_in_mean", float("nan")),
        "rmse_in_std": summary.get("rmse_in_std", float("nan")),
        "mae_in_mean": summary.get("mae_in_mean", float("nan")),
        "mae_in_std": summary.get("mae_in_std", float("nan")),
        "n_folds": int(summary["n_folds"]),
        "n_test_promedio": summary["n_test_promedio"],
        "n_train_promedio": summary.get("n_train_promedio", float("nan")),
        "n_filas": n_filas,
        "n_comunas": n_comunas,
        "n_periodos": n_periodos,
        "ridge_alpha": ridge_alpha if modelo == "ridge" else pd.NA,
        "groupkfold_modo": groupkfold_modo if esquema == "GroupKFold" else "",
    }


def pick_best(rows: list[dict[str, object]]) -> dict[str, object]:
    group_rows = [row for row in rows if row["esquema_cv"] == "GroupKFold"]
    pool = group_rows or rows
    return max(pool, key=lambda row: (float(row["r2_mean"]), -float(row["rmse_mean"])))


def fit_full(name: str, X: pd.DataFrame, y: np.ndarray, periodos: np.ndarray | None = None):
    factories = {
        "xgboost": make_xgboost,
        "lightgbm": make_lightgbm,
        "ridge": make_ridge,
    }
    if name == "persistencia":
        return None
    if name in {"xgboost", "lightgbm"} and periodos is not None:
        idx = np.arange(len(y))
        fit_idx, val_idx = validation_from_train(idx, periodos, y=y)
        return _fit_tree(factories[name], X, y, fit_idx, val_idx)
    model = factories[name]()
    model.fit(X, y)
    return model


def debug_ridge_timeseries(
    X: pd.DataFrame,
    y: np.ndarray,
    splits: list[tuple[np.ndarray, np.ndarray]],
    labeled: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Diagnostico del fold TimeSeriesSplit con peor R2 de Ridge.

    El Pipeline se instancia y se ajusta DENTRO de cada fold (sin fuga global).
    """
    fold_rows = []
    per_fold_preds: list[pd.DataFrame] = []
    for fold_i, (train_idx, test_idx) in enumerate(splits, start=1):
        pipe = make_ridge()
        pipe.fit(X.iloc[train_idx], y[train_idx])
        pred = np.asarray(pipe.predict(X.iloc[test_idx]), dtype=float)
        scores = score_fold(y[test_idx], pred)
        x_train = X.iloc[train_idx]
        variances = x_train.var(ddof=0)
        n_zero = int((variances.fillna(0) <= ZERO_VAR_EPS).sum())
        scaler = pipe.named_steps["scaler"]
        scale = getattr(scaler, "scale_", None)
        min_scale = float(np.min(scale)) if scale is not None else float("nan")
        min_scale_feat = ""
        if scale is not None and len(scale) == X.shape[1]:
            min_scale_feat = str(X.columns[int(np.argmin(scale))])
        fold_rows.append(
            {
                "fold": fold_i,
                "r2_out": scores["r2"],
                "rmse_out": scores["rmse"],
                "n_train": int(len(train_idx)),
                "n_test": int(len(test_idx)),
                "y_test_min": float(np.nanmin(y[test_idx])),
                "y_test_max": float(np.nanmax(y[test_idx])),
                "yhat_min": float(np.nanmin(pred)),
                "yhat_max": float(np.nanmax(pred)),
                "n_features_var_casi_cero": n_zero,
                "scaler_scale_min": min_scale,
                "scaler_feature_min": min_scale_feat,
                "pipeline_refit_por_fold": 1,
                "features_var_casi_cero": "; ".join(
                    variances.index[variances.fillna(0) <= ZERO_VAR_EPS].tolist()
                ),
            }
        )
        detail = labeled.iloc[test_idx][["comuna", "comuna_codigo", "anio", "mes"]].copy()
        detail["fold"] = fold_i
        detail["y_test"] = y[test_idx]
        detail["yhat_ridge"] = pred
        per_fold_preds.append(detail)

    folds = pd.DataFrame(fold_rows)
    worst_fold = int(folds.loc[folds["r2_out"].idxmin(), "fold"])
    detail_all = pd.concat(per_fold_preds, ignore_index=True)
    worst = detail_all.loc[detail_all["fold"] == worst_fold].copy()
    meta = folds.loc[folds["fold"] == worst_fold].iloc[0]
    worst["n_features_var_casi_cero"] = int(meta["n_features_var_casi_cero"])
    worst["features_var_casi_cero"] = meta["features_var_casi_cero"]
    worst["scaler_scale_min"] = meta["scaler_scale_min"]
    worst["scaler_feature_min"] = meta["scaler_feature_min"]
    worst["pipeline_refit_por_fold"] = 1
    worst["r2_fold"] = meta["r2_out"]
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    worst.to_csv(assert_not_raw_output(OUT_RIDGE_DEBUG), index=False, encoding="utf-8-sig")
    print(
        f"Ridge debug: peor fold TimeSeries={worst_fold} R2={float(meta['r2_out']):.3f} "
        f"yhat=[{meta['yhat_min']:.3f}, {meta['yhat_max']:.3f}] "
        f"var_casi_cero={int(meta['n_features_var_casi_cero'])} "
        f"scale_min={float(meta['scaler_scale_min']):.6g}"
    )
    return folds, worst


def ridge_alpha_grid(
    X: pd.DataFrame,
    y: np.ndarray,
    splits: list[tuple[np.ndarray, np.ndarray]],
) -> pd.DataFrame:
    rows = []
    for alpha in RIDGE_ALPHA_GRID:
        scores = []
        for train_idx, test_idx in splits:
            pipe = Pipeline(
                [
                    ("imputer", SimpleImputer(strategy="median")),
                    ("scaler", StandardScalerFloorClip()),
                    ("model", Ridge(alpha=alpha)),
                ]
            )
            pipe.fit(X.iloc[train_idx], y[train_idx])
            pred = np.asarray(pipe.predict(X.iloc[test_idx]), dtype=float)
            scores.append(score_fold(y[test_idx], pred))
        summary = summarize_folds(scores)
        rows.append({"alpha": alpha, "r2_mean": summary["r2_mean"], "r2_std": summary["r2_std"]})
        print(f"  Ridge alpha={alpha:<7} TimeSeries R2={summary['r2_mean']:.3f}±{summary['r2_std']:.3f}")
    table = pd.DataFrame(rows)
    table.to_csv(assert_not_raw_output(OUT_RIDGE_ALPHA), index=False, encoding="utf-8-sig")
    return table


def run() -> pd.DataFrame:
    labeled = load_labeled()
    features = usable_features(labeled)
    X = labeled[features]
    y = labeled[TARGET].to_numpy(dtype=float)
    groups = labeled["comuna_codigo"].to_numpy()
    periodos = labeled["periodo"].to_numpy()
    persist = labeled["y_persist"].to_numpy(dtype=float)

    n_filas = int(len(labeled))
    n_comunas = int(labeled["comuna_codigo"].nunique())
    n_periodos = int(labeled["periodo"].nunique())
    print(
        f"Muestra etiquetada: {n_filas} filas, {n_comunas} comunas, {n_periodos} periodos. "
        f"El diseno asume ~500-600 filas; se usa regularizacion conservadora. "
        f"Predictoras={len(features)} (se omiten columnas 100% NaN)."
    )
    if n_filas < 400:
        print(
            "AVISO: n << 500. GroupKFold queda limitado por el numero de comunas con TV. "
            "Activa mas corredores para acercarte al tamano disenado."
        )

    n_group_splits, group_modo = resolve_group_n_splits(n_comunas)
    if group_modo == "leave_one_group_out":
        print(
            f"AVISO: {n_comunas} comunas con target no nulo < {MIN_COMUNAS_GROUPKFOLD}. "
            f"GroupKFold usa n_splits={n_group_splits} (leave-one-group-out)."
        )
    g_splits = group_splits(groups, n_splits=n_group_splits)
    t_splits = time_splits(periodos)
    print(
        f"Folds GroupKFold={len(g_splits)} ({group_modo})  "
        f"TimeSeriesSplit={len(t_splits)}  ridge_alpha={RIDGE_ALPHA}"
    )
    ridge_folds, _worst = debug_ridge_timeseries(X, y, t_splits, labeled)
    if float(ridge_folds["r2_out"].min()) < -100:
        print("Ridge TimeSeriesSplit con R2 < -100. Grilla de alpha:")
        ridge_alpha_grid(X, y, t_splits)

    winners, _hp = search_tree_params(X, y, g_splits, periodos)
    XGB_PARAMS.update({k: v for k, v in winners["xgboost"].items() if k in XGB_PARAMS})
    LGBM_PARAMS.update({k: v for k, v in winners["lightgbm"].items() if k in LGBM_PARAMS})

    factories = {
        "xgboost": make_xgboost,
        "lightgbm": make_lightgbm,
        "ridge": make_ridge,
    }
    rows: list[dict[str, object]] = []
    for esquema, splits in (
        ("GroupKFold", g_splits),
        ("TimeSeriesSplit", t_splits),
    ):
        for name, factory in factories.items():
            use_es = name in {"xgboost", "lightgbm"}
            summary = summarize_folds(
                eval_estimator(factory, X, y, splits, periodos=periodos, use_early_stopping=use_es)
            )
            rows.append(
                metrics_row(
                    name,
                    esquema,
                    summary,
                    n_filas,
                    n_comunas,
                    n_periodos,
                    ridge_alpha=RIDGE_ALPHA,
                    groupkfold_modo=group_modo,
                )
            )
            print(
                f"  {name:12s} {esquema:16s} "
                f"R2_out={summary['r2_mean']:.3f}±{summary['r2_std']:.3f} "
                f"R2_in={summary['r2_in_mean']:.3f}±{summary['r2_in_std']:.3f} "
                f"RMSE_out={summary['rmse_mean']:.3f} "
                f"MAE_out={summary['mae_mean']:.3f}"
            )
        pers = summarize_folds(eval_persistencia(y, persist, splits))
        rows.append(
            metrics_row(
                "persistencia",
                esquema,
                pers,
                n_filas,
                n_comunas,
                n_periodos,
                groupkfold_modo=group_modo,
            )
        )
        print(
            f"  {'persistencia':12s} {esquema:16s} "
            f"R2_out={pers['r2_mean']:.3f}±{pers['r2_std']:.3f} "
            f"R2_in={pers['r2_in_mean']:.3f}±{pers['r2_in_std']:.3f} "
            f"RMSE_out={pers['rmse_mean']:.3f} "
            f"MAE_out={pers['mae_mean']:.3f}"
        )

    metrics = pd.DataFrame(rows)
    best = pick_best(rows)
    metrics["seleccionado"] = [
        int(row["modelo"] == best["modelo"] and row["esquema_cv"] == best["esquema_cv"])
        for row in rows
    ]

    fitted = fit_full(str(best["modelo"]), X, y, periodos=periodos)
    bundle = {
        "modelo": best["modelo"],
        "esquema_seleccion": "GroupKFold",
        "r2_mean": best["r2_mean"],
        "rmse_mean": best["rmse_mean"],
        "mae_mean": best["mae_mean"],
        "features": features,
        "target": TARGET,
        "estimator": fitted,
        "n_filas": n_filas,
        "n_comunas": n_comunas,
        "regla_persistencia": "yhat_{i,t} = y_{i,t-1}" if best["modelo"] == "persistencia" else None,
        "hiperparametros": {
            "xgboost": XGB_PARAMS,
            "lightgbm": LGBM_PARAMS,
            "ridge_alpha": RIDGE_ALPHA,
        },
    }

    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    metrics_path = assert_not_raw_output(OUT_METRICS)
    model_path = assert_not_raw_output(OUT_MODEL)
    metrics.to_csv(metrics_path, index=False, encoding="utf-8-sig")
    joblib.dump(bundle, model_path)
    group_rows = {row["modelo"]: row for row in rows if row["esquema_cv"] == "GroupKFold"}
    winner_g = group_rows.get(str(best["modelo"]))
    ridge_g = group_rows.get("ridge")
    pers_g = group_rows.get("persistencia")
    if winner_g and ridge_g and pers_g and best["modelo"] not in {"ridge", "persistencia"}:
        win_r2 = float(winner_g["r2_mean"])
        beat_ridge = win_r2 > float(ridge_g["r2_mean"])
        beat_pers = win_r2 > float(pers_g["r2_mean"])
        if not (beat_ridge and beat_pers):
            print(
                f"AVISO: {best['modelo']} no supera a los baselines en GroupKFold "
                f"(R2 {win_r2:.3f} vs ridge {float(ridge_g['r2_mean']):.3f} "
                f"vs persistencia {float(pers_g['r2_mean']):.3f}). "
                "No se ajustan hiperparametros para forzar un ganador."
            )
        else:
            print(
                f"{best['modelo']} supera a ridge y persistencia en GroupKFold "
                f"(R2 {win_r2:.3f} vs {float(ridge_g['r2_mean']):.3f} / {float(pers_g['r2_mean']):.3f})."
            )

    print(
        f"Mejor: {best['modelo']} (R2 GroupKFold={float(best['r2_mean']):.3f}); "
        f"ridge_alpha={RIDGE_ALPHA}"
    )
    print(f"Escrito {metrics_path}")
    print(f"Escrito {model_path}")
    return metrics


if __name__ == "__main__":
    run()
