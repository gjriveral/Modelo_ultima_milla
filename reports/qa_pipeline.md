# Auditoría del pipeline (pasantia-ultima-milla)

Fecha de verificación: 2026-09-22. El pipeline **no se modificó**. Cada ítem tiene veredicto PASS / WARNING / FAIL con evidencia numérica o cita de código.

---

## BLOQUE 1 — Integridad de los intermedios

### 1.1 Existencia y forma de los cuatro parquet

**PASS.** Los cuatro archivos existen en `data/interim/`.

| archivo | existe | filas | columnas | bytes |
|---|---|---:|---:|---:|
| `tiempos_viaje_clean.parquet` | sí | 1 510 | 8 | 45 352 |
| `aforo_clean.parquet` | sí | 16 772 | 16 | 535 253 |
| `siniestralidad_clean.parquet` | sí | 2 989 | 8 | 15 717 |
| `pluviometria_clean.parquet` | sí | 17 678 | 8 | 169 772 |

Columnas:

- tiempos: `corredor, sentido, anio, mes, n_observaciones, indice_congestion_media, indice_congestion_mediana, indice_congestion_p85`
- aforo: `id_lpr, direccion, anio, mes, tpd, autos, motos, buses, camiones, otros, dias_validos, location, lon, lat, dias_validos_insuficientes, location_valida`
- siniestralidad: `comuna, comuna_codigo, comuna_tipo, anio, mes, n_siniestros, n_heridos, n_muertos`
- pluviometria: `codigo_estacion, anio, mes, precip_mm, n_eventos_intensos, n_minutos_validos, n_minutos_lluvia, umbral_intenso_mm`

### 1.2 Comunas no normalizadas (siniestralidad)

**PASS.** 605 / 467 519 filas leídas no se normalizaron = **0.1294%** (< 1%).

Evidencia (`data/interim/siniestralidad_comuna_no_normalizada.csv` y `siniestralidad_log.csv`):

| comuna_raw | n | % sobre leídas |
|---|---:|---:|
| `<None>` | 565 | 0.1209 |
| `no encontrado` | 40 | 0.0086 |
| **total** | **605** | **0.1294** |

El parquet limpio ya está agregado por comuna-mes y tiene **0** nulos en `comuna_codigo` (2 989 filas). Las 605 nunca entraron al agregado.

### 1.3 Nulos por columna (>5% sin justificación en el log)

**PASS.**

- `tiempos_viaje_clean.parquet`: 0% nulos en las 8 columnas.
- `siniestralidad_clean.parquet`: 0% nulos en las 8 columnas.
- `pluviometria_clean.parquet`: 0% nulos en las 8 columnas.
- `aforo_clean.parquet`: `lon` = `lat` = **6.636%** (1 113 / 16 772). Justificado en `aforo_log.csv`: motivo `marcado_location_invalida`, n=1 113 (filas `SIN DATO` conservadas, no descartadas; `filas_descartadas=0`). El resto de columnas de aforo: 0% nulos.

### 1.4 Logs de cada módulo

**PASS.** Los cuatro logs existen, son CSV UTF-8 con el esquema `archivo, hoja, schema, filas_leidas, filas_validas, filas_descartadas, motivo, n`.

| log | filas | filas_leidas (_TOTAL) | filas_validas | filas_descartadas | motivos principales |
|---|---:|---:|---:|---:|---|
| `tiempos_viaje_log.csv` | 53 | 958 752 | 730 266 | 228 486 | `tv_tipico_ausente` 199 616; `fila_vacia` 28 870 |
| `aforo_log.csv` | 3 | 16 772 | 16 772 | 0 | `marcado_dias_validos_lt_20` 2 703; `marcado_location_invalida` 1 113 |
| `siniestralidad_log.csv` | 4 | 467 519 | 466 914 | 605 | `comuna_no_normalizada` 605 |
| `pluviometria_log.csv` | 553 | 746 880 769 | 691 437 770 | 55 442 999 | `calidad_distinta_de_1` 55 442 996 |

---

## BLOQUE 2 — Acoplamiento espacial

### 2.1 Una fila por comuna-mes

**PASS.** `comuna_mes_integrado.parquet`: 3 278 filas, 3 278 claves únicas `(comuna_codigo, anio, mes)`, **duplicados = 0**.

### 2.2 21 unidades territoriales

**PASS.** 21 códigos presentes, 0 faltantes: `1–16, 50, 60, 70, 80, 90` (Popular … Belén + Palmitas, San Cristóbal, Altavista, San Antonio de Prado, Santa Elena).

### 2.3 Corredores ambiguos

**PASS.** El archivo `data/processed/corredores_comuna_revisar.csv` existe (54 filas, 2 965 bytes).

En `src/spatial/corredores_comuna.csv` (72 filas): `confianza=revisar` e `incluir=0` en **54** filas = **22 corredores únicos** ambiguos: Av Oriental (este/oeste), Av Primero de Mayo, Avenida 33, Avenida 80, Avenida Colombia, Avenida Ferrocarril (+ calzadas), Avenida Las Palmas, Avenida Las Vegas, Avenida Nutibara, Avenida Regional (+ Paralela), Avenida San Juan, Calle 30, Calle 44 San Juan (N/S), Calle 58 Av Oriental (N/S), Carrera 64C, Carrera 65.

Incluidos (`incluir=1`): **18** corredores, solo Candelaria / Poblado / Guayabal.

### 2.4 Join de `indices_comunas.csv` (IVC tesis)

**FAIL.** El join no se ejecutó.

- `RAW_DATA_DIR/Tesis/indices_comunas.csv` **no existe**.
- `data/processed/vulnerabilidad_log.csv` **no existe**.
- `comuna_mes_integrado.parquet` **no tiene** columnas `idx_habitat`, `idx_tejido_social`, `idx_pobreza` ni `ivc` (23 columnas; lista verificada).
- Filas con esos índices no nulos: **0** (las columnas no están).
- Filas nulas por falta de año de referencia 2025–2026: **no evaluable** — no hubo cruce. `src/etl/vulnerabilidad.py` aborta con `FileNotFoundError` si falta el CSV y no toca el panel.

---

## BLOQUE 3 — Variable objetivo y features

### 3.1 Fórmula real de `indice_congestion`

**FAIL.** El p85 se calcula a nivel corredor-sentido-mes; el target comunal es un **promedio** de esos p85, no el p85 de `TV/TV_típico` sobre la comuna-mes.

Citas:

```223:233:src/etl/tiempos_viaje.py
def compute_indice_congestion(
    tv_segundos: np.ndarray | list[float],
    tv_tipico_seg: np.ndarray | list[float],
) -> np.ndarray:
    """TV segundos / TV tipico. Invalidos quedan NaN; validos nunca son negativos."""
    ...
    out[valid] = tv[valid] / tipico[valid]
```

```330:330:src/etl/tiempos_viaje.py
                "indice_congestion_p85": float(np.quantile(arr, 0.85)),
```

```284:285:src/spatial/join.py
            indice_congestion_media=("indice_congestion_media", "mean"),
            indice_congestion_p85_media=("indice_congestion_p85", "mean"),
```

```143:145:src/features/build_features.py
            "y_{i,t} = (1/|C_{i,t}|) * sum_{c in C_{i,t}} Q_{0.85}(TV_{c,s,t} / TV_tipico_{c,s,t}); "
            ...
            "Equivalente a indice_congestion_p85_media del panel. "
```

El chequeo pedía percentil 85 mensual, **no un promedio**. `y_p85_congestion` = media comunal de p85 de corredor.

### 3.2 Diccionario de variables

**PASS.** `data/processed/diccionario_variables.csv` existe (28 filas × 7 columnas: `variable, rol, formula, fuente, unidad, rezago, nota`). Fórmulas vacías: **0**. Todas las 23 predictoras de `FEATURE_COLS` más el target e ids tienen fórmula (no solo el nombre).

### 3.3 Fuga / circularidad

**PASS.** En `dataset_modelo.parquet` el target es solo `y_p85_congestion`. No están en X: `indice_congestion_*`, `n_corredores_tv`, `n_siniestros`, `n_heridos`, `n_muertos` (crudos).

Siniestralidad entra como `tasa_siniestros`, `tasa_heridos`, `tasa_muertos` = `10000 * conteo / tpd_suma` (predictor, no parte de y). `lag_espacial_y` usa `y_{j,t-1}` (Queen). `features_log.csv` registra `target_sin_siniestralidad=1` y `lag_espacial_usa_t_menos_1=1`.

Columnas contemporáneas (mismo mes-comuna) que **no** son función de y: `tpd_suma`, `share_*`, `tasa_*`, `precip_mm_acum`, `n_eventos_lluvia_intensa`. No se reportan como fuga circular.

---

## BLOQUE 4 — ESDA

### 4.1 I de Moran global con p-valor

**FAIL.**

| variable | n unidades | I | p_sim | persistido en `esda_log.csv` |
|---|---:|---:|---:|---|
| `indice_congestion_p85` | 3 | **NaN** | **NaN** | no (solo `congestion_n=3`) |
| `tasa_siniestralidad` | 16 | 0.1818505132247779 | 0.052 | no (solo `tasa_n=16`) |

`analyze_variable` omite Moran si `n < 4` (`motivo=n_insuficiente_para_moran`). El I y el p de congestión **no se calcularon**. El log ESDA no guarda I ni p de ninguna variable. Recalculado en esta auditoría (misma función, semilla 42).

### 4.2 Categorías LISA y mapa a 300 dpi

**PASS.**

Tasa de siniestralidad (16 comunas con TPD; 5 Sin dato: códigos 1, 2, 6, 50, 70):

| HH | LL | HL | LH | NS | Sin dato |
|---:|---:|---:|---:|---:|---:|
| 0 | 2 | 0 | 0 | 14 | 5 |

LL = comuna 14 (El Poblado) y 16 (Belén). `p_sim`: 0.048 y 0.033.

Congestión: LISA no se estimó (3 comunas). Tabla local: 3 filas `Sin dato`.

`reports/figures/lisa_map.png`: existe, 3 690 × 1 914 px, DPI PNG **299.9994 ≈ 300**, 455 822 bytes. `esda_log.csv` `mapa_dpi=300`.

---

## BLOQUE 5 — Modelado

### 5.1 Cuatro modelos

**PASS.** `reports/tables/metricas_modelo.csv` tiene 8 filas: `xgboost`, `lightgbm`, `ridge`, `persistencia` × `GroupKFold` y `TimeSeriesSplit`. Ninguno falta.

### 5.2 R², RMSE, MAE fuera y dentro de muestra, ambos CV

**FAIL.** La tabla solo tiene métricas **fuera de muestra** (`r2_mean/std`, `rmse_*`, `mae_*` entre folds). No hay columnas ni archivo de R²/RMSE/MAE **dentro de muestra**. `src/modeling/train.py` solo llama `score_fold` sobre el fold de test (`eval_estimator` / `eval_persistencia`). El chequeo no es evaluable para in-sample.

Fuera de muestra (tal como está en el CSV):

**GroupKFold** (3 folds, n_test medio 28; persistencia 27):

| modelo | R² | RMSE | MAE |
|---|---|---|---|
| xgboost | −37.967 ± 65.934 | 14.335 ± 8.365 | 6.184 ± 1.313 |
| lightgbm | −18.870 ± 32.806 | 13.578 ± 9.181 | 5.027 ± 0.802 |
| ridge | −16.198 ± 28.187 | 13.275 ± 8.820 | 4.730 ± 0.590 |
| persistencia | −1.025 ± 0.073 | 17.407 ± 16.390 | 4.803 ± 4.486 |

**TimeSeriesSplit** (5 folds, n_test medio 12):

| modelo | R² | RMSE | MAE |
|---|---|---|---|
| xgboost | −0.098 ± 0.136 | 8.166 ± 18.024 | 3.294 ± 7.175 |
| lightgbm | −0.247 ± 0.157 | 8.172 ± 18.019 | 3.300 ± 7.173 |
| ridge | −4 934 712 ± 11 034 350 | 59.906 ± 112.495 | 55.062 ± 113.985 |
| persistencia | −0.196 ± 0.998 | 11.472 ± 25.476 | 6.449 ± 14.287 |

Muestra: n=84, 3 comunas, 28 periodos. Ganador marcado `seleccionado=1`: xgboost / TimeSeriesSplit.

### 5.3 Brecha R² dentro vs fuera (umbral 0.05)

**FAIL.** No hay R² dentro de muestra del ganador. No se puede calcular la brecha (tesis: 0.9995 vs 0.9481 ≈ 0.051). No se imputó.

### 5.4 ¿El ganador supera a Ridge y persistencia en GroupKFold?

**FAIL.** Ganador = `xgboost`. GroupKFold R² medio: xgboost **−37.967** vs ridge **−16.198** vs persistencia **−1.025**. XGBoost no supera a ninguno de los dos baselines en el esquema espacial. En GroupKFold la persistencia es la menos mala. El artículo no puede afirmar plusvalía del modelo sobre la heurística `y_{i,t-1}` para comunas no vistas.

---

## BLOQUE 6 — Explicabilidad

### 6.1 TreeExplainer sobre el ganador del bloque 5

**PASS.** `explain.py` importa `OUT_MODEL` de `train.py` (`data/processed/modelo_mejor.joblib`). Bundle cargado: `modelo='xgboost'`, `estimator` tipo `xgboost.sklearn.XGBRegressor`, 20 features (sin idx_*). `explain_model()` instancia `shap.TreeExplainer(estimator)` (línea 147). Coincide con `seleccionado=1` en `metricas_modelo.csv`.

### 6.2 Dependence plots de los tres idx

**FAIL.** Existen los tres paths pedidos a 300 dpi:

- `reports/figures/shap_dependence_idx_habitat.png` (67 289 B)
- `reports/figures/shap_dependence_idx_tejido_social.png` (69 118 B)
- `reports/figures/shap_dependence_idx_pobreza.png` (68 618 B)

No son `shap.dependence_plot`. Son placeholders de `plot_variable_ausente` porque esas columnas no entraron al modelo (100% NaN; `indices_tesis_presentes=0` en `features_log.csv`). No hay nube SHAP de hábitat / tejido / pobreza.

### 6.3 Top 5 |SHAP| medio (promedio entre comunas)

**PASS.** Fuente: `reports/tables/shap_por_comuna.csv` (60 filas = 3 comunas × 20 variables). Media de `shap_abs_mean` entre comunas:

| rank | variable | \|SHAP\| medio |
|---:|---|---:|
| 1 | `otros_suma` | 2.525560 |
| 2 | `mes` | 2.367269 |
| 3 | `share_camiones` | 1.467405 |
| 4 | `tpd_suma` | 1.324053 |
| 5 | `precip_mm_acum` | 1.206206 |

`idx_pobreza` / `idx_habitat` / `idx_tejido_social` no aparecen (no hay SHAP). No se puede contrastar el hallazgo de la tesis (pobreza como determinante dominante) con este modelo.

---

## BLOQUE 7 — Reproducibilidad

### 7.1 pytest

**PASS.** `python -m pytest tests/ --tb=no` → **71 passed, 0 failed** (5.50 s). Ningún test falló.

### 7.2 ¿Se copió RAW al repo?

**PASS.** `data/` tiene 21 archivos generados (parquet/csv/joblib). Nombres en RAW_DATA_DIR: 227. Intersección de nombres: **0**. Copias idénticas (mismo tamaño + MD5): **0**.

### 7.3 Lectura perezosa de siniestros (~135 MB) y pluviometría (~15 GB+)

**PASS.**

Siniestralidad (xlsx) vía `read_excel_lazy` → `openpyxl.load_workbook(..., read_only=True)`:

```19:22:src/utils/io.py
def read_excel_lazy(path: Path | str, *, data_only: bool = True):
    """Abre un Excel en read_only=True. Usar siempre si el archivo supera 50 MB."""
    resolved = _ensure_under_raw_or_repo(Path(path))
    return load_workbook(resolved, read_only=True, data_only=data_only)
```

```282:282:src/etl/siniestralidad.py
    workbook = read_excel_lazy(path)
```

(también línea 394 del mismo archivo.)

Pluviometría vía `pandas.read_csv(chunksize=...)`:

```25:30:src/utils/io.py
def read_csv_chunks(path: Path | str, *, chunksize: int = 100_000, **kwargs):
    ...
    return pd.read_csv(resolved, chunksize=chunksize, **kwargs)
```

```210:212:src/etl/pluviometria.py
    chunks = read_csv_chunks(
        path,
        chunksize=CHUNKSIZE,
```

`CHUNKSIZE = 100_000` en `pluviometria.py` línea 52.

---

## Supuestos del pipeline que no están en la lista de chequeo

Estos no se “arreglan”: se registran como FAIL, según la instrucción de no omitirlos.

### A1. “Días de lluvia intensa” sustituidos por minutos intensos

**FAIL.** `n_eventos_lluvia_intensa` = conteo de minutos con `max(p1,p2) ≥ 0.508`. El diccionario lo declara. No hay `n_dias_lluvia_intensa`. El agregado mensual no permite reconstruir días.

### A2. n etiquetado = 84, no ~500–600

**FAIL.** Target no nulo: **84** filas (3 comunas × 28 meses). `features_log.csv` `filas_con_target=84`. El diseño de regularización y el enunciado de modelado asumían 500–600. GroupKFold queda en 3 folds (una comuna fuera). Un y máximo de 126.54 (vs mediana 1.35) distorsiona RMSE.

### A3. `idx_riesgo_clima` de la tesis no entra al modelo

**FAIL.** El 0.5 de la tesis nunca se unió al panel. Existe `data/processed/idx_riesgo_clima_recalculado.parquet` (aparte, por decisión previa) y no es predictora de `dataset_modelo.parquet`. SHAP no lo ve.

---

## Resumen

| bloque | PASS | WARNING | FAIL |
|---|---:|---:|---:|
| 1 Integridad intermedios | 4 | 0 | 0 |
| 2 Acoplamiento espacial | 3 | 0 | 1 |
| 3 Target y features | 2 | 0 | 1 |
| 4 ESDA | 1 | 0 | 1 |
| 5 Modelado | 1 | 0 | 3 |
| 6 Explicabilidad | 2 | 0 | 1 |
| 7 Reproducibilidad | 3 | 0 | 0 |
| A Supuestos no listados | 0 | 0 | 3 |
| **Total** | **16** | **0** | **10** |

### FAIL ordenados por bloqueo para redactar el artículo

1. **5.4 (bloqueante de resultados)** — XGBoost no gana a persistencia ni a Ridge en GroupKFold (R² −37.97 vs −1.03 vs −16.20). No hay plusvalía espacial que reportar como hallazgo.
2. **5.2 / 5.3 (bloqueante de validez)** — No hay métricas in-sample; no se puede discutir sobreajuste frente a la tesis (brecha 0.05).
3. **2.4 + 6.2 + A3 (bloqueante de narrativa de vulnerabilidad)** — El IVC de la tesis no está en el panel. Los dependence plots de `idx_*` son placeholders. No se puede contrastar pobreza/hábitat/tejido con SHAP.
4. **3.1 (bloqueante de definición del y)** — El target comunal es un promedio de p85 de corredor, no el p85 comunal de `TV/TV_típico`. Hay que declararlo o recalcular antes de escribir métodos.
5. **4.1 (bloqueante de ESDA de congestión)** — Moran de congestión no existe (n=3 comunas con TV). Solo hay I=0.182, p=0.052 para la tasa de siniestros, y no quedó en el log.
6. **A2 (bloqueante de potencia)** — 84 filas / 3 comunas. Cualquier afirmación de generalización o de “modelo de ciudad” es insostenible hasta activar corredores `incluir=1`.
7. **A1 (menor, métodos)** — El artículo no puede hablar de “días de lluvia intensa”; el dato es minutos intensos.

ETL crudo, unicidad comuna-mes, 21 unidades, logs, pytest (71/71) y la regla de no copiar RAW están en orden. El cuello de botella para el artículo no es la ingeniería de lectura: es cobertura de TV, ausencia del CSV de tesis, y un modelo que pierde contra la persistencia cuando se deja una comuna fuera.