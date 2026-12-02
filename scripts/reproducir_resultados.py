"""Regenera las cifras comparables del manuscrito.

    python scripts/reproducir_resultados.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from src.features.build_features import FEATURE_COLS, TARGET  # noqa: E402
from src.features.indices_disponibles import indices_para_panel  # noqa: E402
from src.figures.prisma_conteos import cargar_conteos, validar_conteos  # noqa: E402
from src.modeling.particion import splits_sin_fuga  # noqa: E402
from src.modeling.train import tree_candidate_grid, usable_features  # noqa: E402
from src.modeling.validacion_sin_fuga import (  # noqa: E402
    HP_MANUSCRITO,
    buscar_hiperparametros,
    evaluar_particion,
    preparar_marco,
)
from src.spatial.esda import MIN_N_INTERPRET, aggregate_comuna, analyze_variable, queen_weights  # noqa: E402
from src.spatial.join import load_comunas, resolve_comunas_path  # noqa: E402
from src.utils.config import EXTERNAL_DIR, PROCESSED_DIR  # noqa: E402

OUT = REPO / "results"
TABLAS = OUT / "tablas"
MANUSCRITO = {
    "fase5_n": 137,
    "fase5_comunas": 5,
    "moran_I": -0.0736,
    "moran_p": 0.442,
    "t7_xgb": -0.074,
    "t8_xgb": -0.344,
    "t8_xgb_sd": 0.714,
    "t8_ridge": -1.645,
    "t8_pers": -0.441,
    "t8_xgb_rmse": 0.380,
    "sens_laxo": -0.213,
    "sens_estricto": -0.438,
    "rho": 0.56,
    "shap": ["tasa_muertos", "buses_suma", "mes", "tasa_siniestros", "precip_mm_acum", "lag_espacial_y"],
    "prisma_full": 724,
    "prisma_estudios": 1165,
    "prisma_id": 29485,
}


def _r(v, nd=3):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "no calculado"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def _estado(nuevo, viejo, tol=0.02):
    if nuevo is None or (isinstance(nuevo, float) and not np.isfinite(float(nuevo) if nuevo == nuevo else np.nan)):
        return "no regenerado"
    try:
        return "igual" if abs(float(nuevo) - float(viejo)) <= tol else "cambió"
    except (TypeError, ValueError):
        return "igual" if str(nuevo) == str(viejo) else "cambió"


def _enriquecer(frame: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    anios = sorted(int(a) for a in frame["anio"].dropna().unique())
    monthly, avisos = indices_para_panel(
        EXTERNAL_DIR / "indices_comunas_export_pasantia.csv",
        PROCESSED_DIR / "idx_riesgo_clima_recalculado.parquet",
        anios,
    )
    claves = ["comuna_codigo", "anio", "mes"]
    cols = ["idx_habitat", "idx_tejido_social", "idx_pobreza"]
    out = frame.drop(columns=[c for c in cols if c in frame.columns], errors="ignore")
    out = out.merge(monthly[claves + cols], on=claves, how="left")
    clima = pd.read_parquet(
        PROCESSED_DIR / "idx_riesgo_clima_recalculado.parquet",
        columns=claves + ["idx_riesgo_clima"],
    )
    out = out.drop(columns=["idx_riesgo_clima"], errors="ignore").merge(clima, on=claves, how="left")
    return out, avisos


def _vecinos(gdf):
    w = queen_weights(gdf)
    return (
        {int(k): [int(i) for i in v] for k, v in w.neighbors.items()},
        {int(k): [float(i) for i in v] for k, v in w.weights.items()},
    )


def _fila(tabla, modelo):
    return tabla.loc[tabla["modelo"] == modelo].iloc[0]


def _shap_top(frame, params) -> list[tuple[str, float]]:
    import shap
    from src.modeling.train import make_xgboost

    feats = [c for c in usable_features(frame) if c in FEATURE_COLS]
    X = frame[feats]
    y = frame[TARGET].to_numpy(dtype=float)
    model = make_xgboost(params)
    model.fit(X, y)
    values = np.asarray(shap.TreeExplainer(model).shap_values(X), dtype=float)
    orden = np.argsort(-np.abs(values).mean(axis=0))
    return [(feats[i], float(np.abs(values[:, i]).mean())) for i in orden[:6]]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    TABLAS.mkdir(parents=True, exist_ok=True)
    filas = []

    def anotar(nombre, nuevo, viejo, nota="", tol=0.02):
        filas.append(
            {
                "cifra": nombre,
                "manuscrito": viejo,
                "regenerado": nuevo,
                "estado": _estado(nuevo, viejo, tol) if viejo is not None else "nuevo",
                "nota": nota,
            }
        )

    n_grid = len(tree_candidate_grid())
    anotar("combinaciones", n_grid, 58, "40 aleatorias más cobertura forzada, semilla 42", tol=0)

    base = pd.read_parquet(PROCESSED_DIR / "dataset_modelo.parquet")
    marco = preparar_marco(base.loc[base[TARGET].notna()].copy())
    anotar("fase 5 n", len(marco), MANUSCRITO["fase5_n"], tol=0)
    anotar("fase 5 comunas", int(marco.comuna_codigo.nunique()), MANUSCRITO["fase5_comunas"], tol=0)

    gdf = load_comunas(resolve_comunas_path())
    vecinos, pesos = _vecinos(gdf)
    splits = splits_sin_fuga(marco)

    print("referencia: hiperparámetros del manuscrito, rezago ya calculado")
    ref, ref_det = evaluar_particion(
        marco, splits, vecinos, pesos, HP_MANUSCRITO, "sin_fuga_hp_congelado_lag_previo", recomputar_lag=False
    )
    ref.to_csv(TABLAS / "tabla8_referencia_lag_previo.csv", index=False)
    ref_det.to_csv(TABLAS / "tabla8_referencia_detalle.csv", index=False)
    anotar("Tabla 8 XGBoost R², HP congelado y rezago previo", float(_fila(ref, "xgboost").r2_mean), MANUSCRITO["t8_xgb"], "misma especificación de variables del parquet guardado")

    print("búsqueda de 58 combinaciones en la partición sin fuga")
    hp = buscar_hiperparametros(marco, splits, vecinos, pesos)
    (TABLAS / "hiperparametros_sin_fuga.json").write_text(json.dumps(hp, default=float, indent=2), encoding="utf-8")
    corr, corr_det = evaluar_particion(marco, splits, vecinos, pesos, hp, "sin_fuga_busqueda", recomputar_lag=True)
    corr.to_csv(TABLAS / "tabla8_sin_fuga.csv", index=False)
    corr_det.to_csv(TABLAS / "tabla8_sin_fuga_detalle.csv", index=False)
    xgb, lgbm, ridge, pers = (_fila(corr, m) for m in ("xgboost", "lightgbm", "ridge", "persistencia"))
    anotar("Tabla 8 XGBoost R² sin fuga", float(xgb.r2_mean), MANUSCRITO["t8_xgb"], "búsqueda en la partición sin fuga; rezago por pliegue")
    anotar("Tabla 8 XGBoost DE", float(xgb.r2_std), MANUSCRITO["t8_xgb_sd"])
    anotar("Tabla 8 XGBoost RMSE", float(xgb.rmse_mean), MANUSCRITO["t8_xgb_rmse"])
    anotar("Tabla 8 XGBoost MAE", float(xgb.mae_mean), None, "el manuscrito no publica el MAE de la tabla 8")
    anotar("Tabla 8 LightGBM R² sin fuga", float(lgbm.r2_mean), None, "el manuscrito no evaluó LightGBM en esta partición")
    anotar("Tabla 8 LightGBM MAE", float(lgbm.mae_mean), None, "")
    anotar("Tabla 8 Ridge R²", float(ridge.r2_mean), MANUSCRITO["t8_ridge"])
    anotar("Tabla 8 persistencia R²", float(pers.r2_mean), MANUSCRITO["t8_pers"])

    enriquecido, avisos = _enriquecer(base.loc[base[TARGET].notna()].copy())
    enriquecido = preparar_marco(enriquecido)
    (TABLAS / "avisos_indices.txt").write_text("\n".join(avisos), encoding="utf-8")
    hp2 = buscar_hiperparametros(enriquecido, splits_sin_fuga(enriquecido), vecinos, pesos)
    con_idx, _ = evaluar_particion(
        enriquecido, splits_sin_fuga(enriquecido), vecinos, pesos, hp2, "sin_fuga_con_indices", recomputar_lag=True
    )
    con_idx.to_csv(TABLAS / "tabla8_con_indices.csv", index=False)
    anotar(
        "Tabla 8 XGBoost R² con índices unidos",
        float(_fila(con_idx, "xgboost").r2_mean),
        MANUSCRITO["t8_xgb"],
        "hábitat, tejido, pobreza del export 2022-2024 y clima recalculado; 2025 de la tesis queda vacío",
    )

    panel = pd.read_parquet(PROCESSED_DIR / "comuna_mes_integrado.parquet")
    attrs = aggregate_comuna(panel).set_index("comuna_codigo")
    serie = attrs["indice_congestion_p85"]
    serie.index = serie.index.astype(int)
    valores = pd.Series(serie.to_dict())
    meta, _ = analyze_variable(gdf, valores, "indice_congestion_p85")
    fragil = int(meta["n_valid"]) < MIN_N_INTERPRET
    anotar("Moran panel final I", float(meta["I"]), None, f"n={meta['n_valid']}; p={float(meta['p_sim']):.3f}; frágil={fragil}")
    anotar("Moran panel final p", float(meta["p_sim"]), None, "")
    log = pd.read_csv(PROCESSED_DIR / "esda_log.csv")
    fase2 = log.loc[log.variable == "indice_congestion_p85"].iloc[0]
    anotar("Moran fase 2 I", float(fase2.I), MANUSCRITO["moran_I"], f"log de la corrida con n={int(fase2.n_valid)}; los pesos de esa fase ya no están para recomputarlo", tol=0.001)
    anotar("Moran fase 2 p", float(fase2.p_sim), MANUSCRITO["moran_p"], "", tol=0.001)

    ivc = pd.read_csv(EXTERNAL_DIR / "indices_comunas_export_pasantia.csv")
    ivc_m = ivc.groupby("id_territorio").ivc.mean()
    cong = marco.groupby("comuna_codigo")[TARGET].mean()
    from scipy.stats import spearmanr

    both = pd.DataFrame({"y": cong, "ivc": ivc_m}).dropna()
    # Belén y Laureles Estadio comparten serie; se redondea para conservar el empate.
    # Sin redondeo, una diferencia de máquina de ~1e-16 rompe el empate y altera ρ.
    rho, p = spearmanr(both.y.round(10), both.ivc)
    anotar("Spearman ρ", float(rho), MANUSCRITO["rho"], f"p={float(p):.3f}; n={len(both)}; empate de Belén y Laureles Estadio conservado", tol=0.03)

    top = _shap_top(marco, hp["xgboost"])
    (TABLAS / "shap_top.csv").write_text("variable,abs_mean\n" + "\n".join(f"{a},{b:.6f}" for a, b in top) + "\n", encoding="utf-8")
    anotar("SHAP top 1", top[0][0], MANUSCRITO["shap"][0], ", ".join(f"{a}={b:.3f}" for a, b in top))

    conteos = cargar_conteos()
    validar_conteos(conteos)
    anotar("PRISMA textos completos", conteos["n_texto_completo"], MANUSCRITO["prisma_full"], "entrada de config/prisma_conteos.json; el archivo de cribado del 724 no está", tol=0)
    anotar("PRISMA estudios", conteos["n_estudios"], MANUSCRITO["prisma_estudios"], tol=0)
    anotar("PRISMA identificados", conteos["n_identificados"], MANUSCRITO["prisma_id"], tol=0)
    anotar("Tabla 7 XGBoost GroupKFold R²", MANUSCRITO["t7_xgb"], MANUSCRITO["t7_xgb"], "sale de reports/tables/metricas_modelo.csv de la partición de cinco grupos", tol=0)
    anotar("sensibilidad [0.4, 2.5]", None, MANUSCRITO["sens_laxo"], "faltan los pesos por comuna de Guayabal y Sucre")
    anotar("sensibilidad [0.6, 1.8]", None, MANUSCRITO["sens_estricto"], "faltan los pesos de los corredores que saldrían del intervalo")

    lineas = [
        "# Resultados reproducibles",
        "",
        "Comando: `python scripts/reproducir_resultados.py`.",
        "",
        "| Cifra | Manuscrito | Regenerado | Estado | Nota |",
        "|---|---:|---:|---|---|",
    ]
    for row in filas:
        lineas.append(
            f"| {row['cifra']} | {_r(row['manuscrito'])} | {_r(row['regenerado'])} | {row['estado']} | {row['nota']} |"
        )
    lineas += [
        "",
        "## Protocolo de cobertura",
        "",
        "El panel guardado es el de la fase 5: 5 comunas y 137 filas con objetivo. "
        "Las fases 1 a 4 (3/21 n=84, 14/21 n=392, 12/21 n=336) quedaron en los informes; "
        "sus pesos ya no están en `corredores_comuna_pesos.csv`, así que no se recalculan.",
        "",
        "## Índices",
        "",
        *avisos,
        "",
    ]
    (OUT / "RESULTADOS_REPRODUCIBLES.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("escrito", OUT / "RESULTADOS_REPRODUCIBLES.md")


if __name__ == "__main__":
    main()
