# Auditoría del pipeline v2 (bloques 4, 5 y 6 recalculados)

Fecha: 2026-09-22. Panel reconstruido con `corredores_comuna_pesos.csv` (promedio ponderado por `length_share`). Muestra etiquetada: **392** filas, **14** comunas, **28** periodos (antes: 84 / 3). `indices_comunas.csv` sigue ausente. Cada ítem tiene veredicto PASS / WARNING / FAIL.

Corrección de diccionario (fuera de estos bloques, pedida en este turno): se **renombró** `n_eventos_lluvia_intensa` → `n_minutos_lluvia_intensa`. No se agregó `n_dias_lluvia_intensa`: el parquet mensual no permite reconstruir días-estación sin releer la serie minutaria.

---

## BLOQUE 4 — ESDA

### 4.1 I de Moran global con p-valor

**PASS.** `data/processed/esda_log.csv` guarda **siempre** `I` y `p_sim` para las dos variables (columnas propias, no solo `n`). n congestión = **14 ≥ 8**: el estadístico es interpretable (no se emite el aviso de fragilidad).

| variable | n unidades | n sin dato | I | p_sim | EI | motivo | en `esda_log.csv` |
|---|---:|---:|---:|---:|---:|---|---|
| `indice_congestion_p85` | 14 | 7 | −0.073602 | 0.442 | −0.076923 | ok | sí |
| `tasa_siniestralidad` | 16 | 5 | 0.181851 | 0.052 | −0.066667 | ok | sí |

Congestión: I ≈ esperanza bajo aleatoriedad; **no hay autocorrelación espacial** (p=0.442). Tasa de siniestros: I=0.182, p=0.052 (borde de 0.05; misma cifra que en v1). Queen completa: n=21, 59 aristas.

Unidades sin congestión (no entran a Moran): 1, 2, 3, 6, 50, 70, 80.

### 4.2 Categorías LISA y mapa a 300 dpi

**PASS.**

Congestión p85 (14 comunas; 7 Sin dato en el mapa):

| HH | LL | HL | LH | NS | Sin dato |
|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 1 | 0 | 13 | 7 |

HL = comuna 12 (La América), `p_sim=0.048`.

Tasa de siniestralidad (16 comunas; 5 Sin dato: 1, 2, 6, 50, 70):

| HH | LL | HL | LH | NS | Sin dato |
|---:|---:|---:|---:|---:|---:|
| 0 | 2 | 0 | 0 | 14 | 5 |

LL = 14 El Poblado (`p_sim=0.048`) y 16 Belén (`p_sim=0.033`).

`reports/figures/lisa_map.png`: 3 690 × 1 914 px, DPI PNG **299.9994 ≈ 300**. `esda_log.csv` `mapa_dpi=300`.

---

## BLOQUE 5 — Modelado

### 5.1 Cuatro modelos

**PASS.** `reports/tables/metricas_modelo.csv` tiene 8 filas: `xgboost`, `lightgbm`, `ridge`, `persistencia` × `GroupKFold` y `TimeSeriesSplit`. Ninguno falta. GroupKFold usa `n_splits=5` (`groupkfold_modo=group_kfold`): hay 14 comunas (≥ 5; no se activó leave-one-group-out). Ridge `alpha=100` queda en la columna `ridge_alpha`. Pipeline Ridge: `SimpleImputer` + **`StandardScaler`** + `Ridge`.

### 5.2 R², RMSE, MAE fuera y dentro de muestra, ambos CV

**PASS.** La tabla ahora trae `r2_in_*`, `rmse_in_*`, `mae_in_*`, `n_train_promedio` junto a las métricas fuera de muestra. `train.py` puntúa el fold de entrenamiento y el de test en los cuatro modelos y ambos CV.

Muestra: n=392, 14 comunas, 28 periodos. Ganador `seleccionado=1`: **xgboost / TimeSeriesSplit**.

**GroupKFold** (5 folds, n_test medio 78.4; persistencia 75.6):

| modelo | R² out | R² in | RMSE out | MAE out |
|---|---|---|---|---|
| xgboost | 0.226 ± 0.284 | 0.769 ± 0.051 | 8.200 | 2.620 |
| lightgbm | 0.255 ± 0.316 | 0.798 ± 0.051 | 7.928 | 2.402 |
| ridge | 0.074 ± 0.068 | 0.144 ± 0.009 | 9.785 | 3.838 |
| persistencia | −1.043 ± 0.017 | −1.038 ± 0.004 | 14.978 | 3.523 |

**TimeSeriesSplit** (5 folds, n_test medio 56):

| modelo | R² out | R² in | RMSE out | MAE out |
|---|---|---|---|---|
| xgboost | 0.207 ± 0.301 | 0.780 ± 0.046 | 5.808 | 2.258 |
| lightgbm | −0.497 ± 1.609 | 0.761 ± 0.054 | 5.837 | 2.287 |
| ridge | −9 581 389 ± 21 424 636 | 0.285 ± 0.039 | 159.8 | 144.4 |
| persistencia | 0.108 ± 0.900 | 0.141 ± 0.192 | 8.162 | 4.408 |

**WARNING (no bloquea 5.2):** Ridge en TimeSeriesSplit sigue explotando (R² −9.6e6) **con** `StandardScaler`. En GroupKFold el mismo Ridge es finito (0.074). No se tocaron hiperparámetros para maquillarlo.

### 5.3 Brecha R² dentro vs fuera (umbral 0.05)

**FAIL.** Ganador xgboost / TimeSeriesSplit: R² in = **0.780**, R² out = **0.207**, brecha = **0.573** ≫ 0.05 (tesis: 0.051). Hay sobreajuste temporal. En GroupKFold la brecha xgboost es 0.769 − 0.226 = 0.543, del mismo orden. No se imputó ni se regularizó extra para cerrar la brecha.

### 5.4 ¿El ganador supera a Ridge y persistencia en GroupKFold?

**PASS.** Ganador = `xgboost`. GroupKFold R² medio: xgboost **0.226** vs ridge **0.074** vs persistencia **−1.043**. XGBoost supera a ambos baselines en el esquema espacial. LightGBM espacial es aún más alto (0.255) pero la regla de selección sigue siendo TimeSeriesSplit; no se cambió para favorecer a LightGBM.

---

## BLOQUE 6 — Explicabilidad

### 6.1 TreeExplainer sobre el ganador del bloque 5

**PASS.** `explain.py` carga `data/processed/modelo_mejor.joblib` (`modelo='xgboost'`, `XGBRegressor`, 20 features, n=392). `explain_model()` usa `shap.TreeExplainer`. Coincide con `seleccionado=1`. `reports/figures/shap_summary.png` se reescribió.

### 6.2 Dependence plots de los tres idx

**FAIL.** `RAW_DATA_DIR/Tesis/indices_comunas.csv` **no existe**. `idx_habitat` / `idx_tejido_social` / `idx_pobreza` no entran al modelo (100% NaN; `indices_tesis=0` en `features_log.csv`). Los tres PNG se regeneraron como **placeholder explícito** (`plot_variable_ausente`); no se borraron:

- `reports/figures/shap_dependence_idx_habitat.png`
- `reports/figures/shap_dependence_idx_tejido_social.png`
- `reports/figures/shap_dependence_idx_pobreza.png`

Pendientes hasta que exista el CSV de tesis, se recojan features y se reentrene.

### 6.3 Top 5 |SHAP| medio (promedio entre comunas)

**PASS.** Fuente: `reports/tables/shap_por_comuna.csv` (280 filas = 14 comunas × 20 variables). Media de `shap_abs_mean` entre comunas:

| rank | variable | \|SHAP\| medio |
|---:|---|---:|
| 1 | `mes` | 2.557 |
| 2 | `otros_suma` | 1.269 |
| 3 | `lag_espacial_y` | 1.103 |
| 4 | `precip_mm_acum` | 0.933 |
| 5 | `share_otros` | 0.579 |

`idx_pobreza` / `idx_habitat` / `idx_tejido_social` no aparecen. Sigue sin poder contrastarse el hallazgo de la tesis (pobreza como determinante dominante).

---

## Resumen bloques 4–6

| bloque | PASS | WARNING | FAIL |
|---|---:|---:|---:|
| 4 ESDA | 2 | 0 | 0 |
| 5 Modelado | 3 | 0 | 1 |
| 6 Explicabilidad | 2 | 0 | 1 |
| **Total 4–6** | **7** | **0** | **2** |

(El Ridge TimeSeriesSplit se documentó como WARNING narrativo dentro de 5.2; no se contó como ítem extra.)

### FAIL / pendientes que siguen bloqueando el artículo

1. **5.3** — Brecha in/out del ganador = 0.57. No se puede afirmar generalización temporal comparable a la tesis.
2. **6.2** — Sin `indices_comunas.csv` no hay SHAP de vulnerabilidad. Los dependence de `idx_*` son placeholders a propósito.

Lo que desbloqueó v1: Moran de congestión ahora existe y está en el log (n=14); hay métricas in-sample; XGBoost sí gana a Ridge y persistencia en GroupKFold. Ridge en TimeSeriesSplit sigue numéricamente inútil pese a `StandardScaler(alpha=100)`.
