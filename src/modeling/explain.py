"""SHAP (TreeExplainer) sobre el modelo ganador de train.py.

Salidas (nunca bajo RAW_DATA_DIR):
  reports/figures/shap_summary.png
  reports/figures/shap_dependence_idx_habitat.png
  reports/figures/shap_dependence_idx_tejido_social.png
  reports/figures/shap_dependence_idx_pobreza.png
  reports/tables/shap_por_comuna.csv
  reports/tables/shap_valores_completos.csv

idx_habitat / idx_tejido_social / idx_pobreza se piden siempre.
Si no entraron al modelo (hoy: 100% NaN, falta Tesis/indices_comunas.csv)
se genera el PNG con la razon y no se inventan valores SHAP.
"""

from __future__ import annotations

import sys
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.modeling.train import DATASET_PATH, OUT_MODEL, StandardScalerFloorClip, load_labeled

# joblib necesita la clase del scaler en este modulo si el pickle se guardo
# como __main__.StandardScalerFloorClip (python -m src.modeling.train).
__all_scaler__ = StandardScalerFloorClip
from src.utils.config import FIGURES_DIR, TABLES_DIR, assert_not_raw_output

OUT_SUMMARY = FIGURES_DIR / "shap_summary.png"
OUT_TABLE = TABLES_DIR / "shap_por_comuna.csv"
OUT_SHAP_LONG = TABLES_DIR / "shap_valores_completos.csv"
DEPENDENCE_VARS = ("idx_habitat", "idx_tejido_social", "idx_pobreza")
FIG_DPI = 300
TREE_MARKERS = ("xgb", "lgbm", "lightgbm", "booster", "forest", "tree", "gbm")

MISSING_MODEL_MSG = (
    "No existe {path}. Ejecuta primero src/modeling/train.py. "
    "No se escriben figuras SHAP ni shap_por_comuna.csv."
)
NOT_TREE_MSG = (
    "El modelo ganador es '{name}', no un arbol. "
    "shap.TreeExplainer no aplica. Reentrena o elige XGBoost/LightGBM."
)


def require_model_path(path: Path | None = None) -> Path:
    target = path or OUT_MODEL
    if not target.exists():
        raise FileNotFoundError(MISSING_MODEL_MSG.format(path=target))
    return target


def is_tree_estimator(estimator: object) -> bool:
    if estimator is None:
        return False
    name = type(estimator).__name__.lower()
    if any(marker in name for marker in TREE_MARKERS):
        return True
    if hasattr(estimator, "named_steps"):
        inner = estimator.named_steps.get("model", None)
        if inner is not None:
            return is_tree_estimator(inner)
    return False


def is_linear_pipeline(estimator: object) -> bool:
    if estimator is None or not hasattr(estimator, "named_steps"):
        return False
    inner = estimator.named_steps.get("model")
    return inner is not None and hasattr(inner, "coef_")


def dependence_path(variable: str) -> Path:
    return FIGURES_DIR / f"shap_dependence_{variable}.png"


def shap_matrix(explanation) -> np.ndarray:
    values = getattr(explanation, "values", explanation)
    arr = np.asarray(values, dtype=float)
    if arr.ndim == 3:
        arr = arr[:, :, 0]
    return arr


def shap_by_comuna(
    labeled: pd.DataFrame,
    shap_values: np.ndarray,
    features: list[str],
) -> pd.DataFrame:
    work = pd.DataFrame(shap_values, columns=features)
    work["comuna"] = labeled["comuna"].to_numpy()
    work["comuna_codigo"] = labeled["comuna_codigo"].to_numpy()
    long = work.melt(
        id_vars=["comuna", "comuna_codigo"],
        value_vars=features,
        var_name="variable",
        value_name="shap",
    )
    grouped = (
        long.groupby(["comuna", "comuna_codigo", "variable"], as_index=False)
        .agg(shap_mean=("shap", "mean"), shap_abs_mean=("shap", lambda s: float(np.mean(np.abs(s)))), n=("shap", "size"))
    )
    return grouped.sort_values(["comuna_codigo", "shap_abs_mean"], ascending=[True, False]).reset_index(drop=True)


def shap_valores_largos(
    labeled: pd.DataFrame,
    shap_values: np.ndarray,
    features: list[str],
) -> pd.DataFrame:
    """Matriz SHAP ya obtenida, en formato largo. No vuelve a llamar al explainer."""
    if "anio" not in labeled.columns or "mes" not in labeled.columns:
        raise KeyError("El dataset etiquetado no trae anio y mes para armar periodo")
    periodo = (
        labeled["anio"].astype(int).astype(str).str.zfill(4)
        + "-"
        + labeled["mes"].astype(int).astype(str).str.zfill(2)
    )
    pieces: list[pd.DataFrame] = []
    for index, variable in enumerate(features):
        pieces.append(
            pd.DataFrame(
                {
                    "comuna": labeled["comuna"].to_numpy(),
                    "periodo": periodo.to_numpy(),
                    "variable": variable,
                    "valor_shap": shap_values[:, index],
                    "valor_variable": labeled[variable].to_numpy(dtype=float),
                }
            )
        )
    long = pd.concat(pieces, ignore_index=True)
    return long.sort_values(["comuna", "periodo", "variable"]).reset_index(drop=True)


def plot_summary(shap_values: np.ndarray, frame: pd.DataFrame, path: Path) -> Path:
    import shap

    path.parent.mkdir(parents=True, exist_ok=True)
    plt.figure(figsize=(8.5, 6.5))
    shap.summary_plot(shap_values, frame, show=False, max_display=min(20, frame.shape[1]))
    plt.tight_layout()
    out = assert_not_raw_output(path)
    plt.savefig(out, dpi=FIG_DPI, bbox_inches="tight", facecolor="white")
    plt.close("all")
    return out


def plot_dependence(variable: str, shap_values: np.ndarray, frame: pd.DataFrame, path: Path) -> Path:
    import shap

    path.parent.mkdir(parents=True, exist_ok=True)
    plt.figure(figsize=(7.2, 5.2))
    shap.dependence_plot(variable, shap_values, frame, show=False)
    plt.tight_layout()
    out = assert_not_raw_output(path)
    plt.savefig(out, dpi=FIG_DPI, bbox_inches="tight", facecolor="white")
    plt.close("all")
    return out


def plot_variable_ausente(variable: str, path: Path, reason: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7.2, 5.2), dpi=FIG_DPI)
    ax.set_axis_off()
    ax.text(
        0.5,
        0.5,
        f"Dependencia SHAP no calculable\n\n{variable}\n\n{reason}",
        ha="center",
        va="center",
        fontsize=12,
        wrap=True,
    )
    out = assert_not_raw_output(path)
    fig.savefig(out, dpi=FIG_DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return out


def explain_model(estimator, X: pd.DataFrame) -> np.ndarray:
    import shap

    if is_linear_pipeline(estimator):
        prep_steps = [(n, s) for n, s in estimator.steps if n != "model"]
        from sklearn.pipeline import Pipeline as _Pipe

        Xt = _Pipe(prep_steps).transform(X) if prep_steps else X.to_numpy()
        model = estimator.named_steps["model"]
        explainer = shap.LinearExplainer(model, Xt)
        try:
            explanation = explainer(Xt)
            return shap_matrix(explanation)
        except Exception:
            return shap_matrix(explainer.shap_values(Xt))

    explainer = shap.TreeExplainer(estimator)
    try:
        explanation = explainer(X)
        return shap_matrix(explanation)
    except Exception:
        values = explainer.shap_values(X)
        return shap_matrix(values)


def run() -> pd.DataFrame:
    model_path = require_model_path()
    bundle = joblib.load(model_path)
    estimator = bundle.get("estimator")
    features = list(bundle.get("features") or [])
    name = str(bundle.get("modelo", type(estimator).__name__ if estimator is not None else "desconocido"))
    if not (is_tree_estimator(estimator) or is_linear_pipeline(estimator)):
        raise TypeError(NOT_TREE_MSG.format(name=name))

    labeled = load_labeled(DATASET_PATH)
    missing = [col for col in features if col not in labeled.columns]
    if missing:
        raise KeyError(f"El dataset no tiene las predictoras del modelo: {missing}")
    X = labeled[features]

    idx_presentes = [col for col in DEPENDENCE_VARS if col in features and X[col].notna().sum() >= 2]
    idx_ausentes = [col for col in DEPENDENCE_VARS if col not in idx_presentes]
    print(f"Modelo: {name}  n={len(X)}  p={len(features)}")
    if idx_presentes:
        print(f"idx_* en el modelo (dependence real): {idx_presentes}")
    if idx_ausentes:
        print(
            f"idx_* pendientes (placeholder): {idx_ausentes}. "
            "Falta RAW_DATA_DIR/Tesis/indices_comunas.csv o no hay variacion."
        )
    shap_values = explain_model(estimator, X)
    if shap_values.shape != (len(X), len(features)):
        raise RuntimeError(
            f"SHAP shape {shap_values.shape} no coincide con X {(len(X), len(features))}"
        )

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    summary_path = plot_summary(shap_values, X, OUT_SUMMARY)
    print(f"Escrito {summary_path}")

    for variable in DEPENDENCE_VARS:
        out = dependence_path(variable)
        if variable not in features or X[variable].notna().sum() < 2:
            if out.exists():
                out.unlink()
            print(
                f"Sin figura de dependencia para {variable}: "
                "no está en el modelo o no tiene al menos dos valores. "
                "No se guarda un gráfico vacío."
            )
            continue
        plot_dependence(variable, shap_values, X, out)
        print(f"Escrito {out}")

    table = shap_by_comuna(labeled, shap_values, features)
    table_path = assert_not_raw_output(OUT_TABLE)
    table.to_csv(table_path, index=False, encoding="utf-8-sig")
    print(f"Escrito {table_path} ({len(table)} filas)")

    long = shap_valores_largos(labeled, shap_values, features)
    long_path = assert_not_raw_output(OUT_SHAP_LONG)
    long.to_csv(long_path, index=False, encoding="utf-8-sig")
    print(f"Escrito {long_path} ({len(long)} filas)")
    return table


if __name__ == "__main__":
    run()
