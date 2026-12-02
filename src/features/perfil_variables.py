"""Perfil intra vs inter-comuna de variables de aforo sospechosas (Bloque F).

No elimina columnas del modelo. Escribe reports/tables/perfil_variables_sospechosas.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.features.build_features import TARGET
from src.modeling.train import DATASET_PATH, require_dataset_path
from src.utils.config import TABLES_DIR, assert_not_raw_output

OUT_PERFIL = TABLES_DIR / "perfil_variables_sospechosas.csv"
SOSPECHOSAS = ("otros_suma", "share_otros")


def eta_squared(frame: pd.DataFrame, variable: str, group: str = "comuna_codigo") -> dict[str, float]:
    work = frame[[group, variable]].dropna()
    if work.empty or work[group].nunique() < 2:
        return {
            "variable": variable,
            "n": 0,
            "n_comunas": 0,
            "var_total": np.nan,
            "var_intra_media": np.nan,
            "var_inter": np.nan,
            "ratio_intra_inter": np.nan,
            "eta2": np.nan,
            "lectura": "sin_datos",
        }
    y = work[variable].to_numpy(dtype=float)
    grand = float(np.mean(y))
    ss_total = float(np.sum((y - grand) ** 2))
    ss_between = 0.0
    intra_vars = []
    for _, grp in work.groupby(group):
        vals = grp[variable].to_numpy(dtype=float)
        ss_between += len(vals) * (float(np.mean(vals)) - grand) ** 2
        if len(vals) > 1:
            intra_vars.append(float(np.var(vals, ddof=1)))
    ss_within = ss_total - ss_between
    n_g = int(work[group].nunique())
    var_inter = float(np.var(work.groupby(group)[variable].mean().to_numpy(dtype=float), ddof=1))
    var_intra = float(np.mean(intra_vars)) if intra_vars else 0.0
    eta2 = ss_between / ss_total if ss_total > 0 else np.nan
    ratio = var_intra / var_inter if var_inter > 0 else np.nan
    if np.isfinite(ratio) and ratio < 0.25 and np.isfinite(eta2) and eta2 > 0.5:
        lectura = "parece_identificador_de_comuna"
    elif np.isfinite(eta2) and eta2 > 0.3:
        lectura = "dominio_inter_comuna"
    else:
        lectura = "variacion_temporal_relevante"
    return {
        "variable": variable,
        "n": int(len(work)),
        "n_comunas": n_g,
        "var_total": float(np.var(y, ddof=1)) if len(y) > 1 else 0.0,
        "var_intra_media": var_intra,
        "var_inter": var_inter,
        "ratio_intra_inter": ratio,
        "eta2": eta2,
        "ss_between": ss_between,
        "ss_within": ss_within,
        "lectura": lectura,
    }


def run() -> pd.DataFrame:
    frame = pd.read_parquet(require_dataset_path(DATASET_PATH))
    labeled = frame.loc[pd.to_numeric(frame[TARGET], errors="coerce").notna()].copy()
    rows = [eta_squared(labeled, col) for col in SOSPECHOSAS if col in labeled.columns]
    table = pd.DataFrame(rows)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(assert_not_raw_output(OUT_PERFIL), index=False, encoding="utf-8-sig")
    print(table.to_string(index=False))
    print(f"Escrito {OUT_PERFIL}")
    return table


if __name__ == "__main__":
    run()
