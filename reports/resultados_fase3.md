# Resultados fase 3 (correcciones post fase 2 + decisiones metodológicas)

Fecha del corrido: 2026-09-22. Cada cifra cita archivo o columna. El estándar es el de `reports/qa_pipeline.md` y `reports/resultados_fase2.md`. No se inventó geometría ni se fusionó o excluyó nada del Bloque C.

Fuentes leídas / escritas en esta corrida:

- `src/spatial/corredores_comuna_pesos.csv` (54 filas, 25 ejes, columna `fuente_geometria`)
- `data/interim/corredores_sin_geometria.csv` (8 filas: 7 OSM fallidos + Calle 54)
- `data/processed/comuna_mes_integrado.parquet` / `dataset_modelo.parquet` / `features_log.csv` / `join_log.csv`
- `reports/tables/qa_anomalias_geometria.csv` (172 segmentos)
- `reports/tables/ridge_debug_timeseries.csv` / `ridge_alpha_grid_timeseries.csv`
- `reports/tables/metricas_modelo.csv` / `shap_por_comuna.csv` / `perfil_variables_sospechosas.csv`
- `docs/supuestos_y_limitaciones.md`

---

## BLOQUE A — Geometría faltante (7 ejes)

Se buscó fallback OSM por nombre (osmnx + Overpass, tres espejos, timeout 180 s) y luego Nominatim (`ox.geocode_to_gdf`) con variantes con/sin “Avenida”, con/sin tilde. **No se inventaron coordenadas.**

| eje | Overpass | Nominatim | resultado |
|---|---|---|---|
| Autopista Sur | timeout / no disponible | TypeError / sin LineString | sin geometría |
| Av Primero de Mayo | idem | InsufficientResponseError | sin geometría |
| Avenida Regional Paralela | idem | InsufficientResponseError | sin geometría |
| Calle 46 - Bombona | idem | 1 hit, tipo **Polygon** (barrio Bombona) — descartado | sin geometría |
| Calle 52 Av La Playa | idem | TypeError / sin LineString | sin geometría |
| Calle 53 Avenida de Greiff | idem | InsufficientResponseError | sin geometría |
| Calle 58 Av Oriental | idem | InsufficientResponseError | sin geometría |

Los 7 quedan en `corredores_sin_geometria.csv` con
`motivo=sin_nombre_candidato; osm_overpass_timeout; nominatim_sin_linea`.

Los 25 ejes que ya tenían SIGMOV llevan `fuente_geometria=SIGMOV`. Ninguna fila nueva `fuente_geometria=OSM`.

---

## BLOQUE B — Calle 54 fuera del acoplamiento

“Calle 54” se retiró de `corredores_comuna_pesos.csv` y se añadió a `corredores_sin_geometria.csv` con
`motivo=coleccion_nomenclatura_no_representa_tramo_monitoreado`.

`src/spatial/join.py` se reejecutó: 54 filas de pesos, 25 ejes. El panel sigue con 3 278 filas (21 unidades × meses).

Efecto sobre el target:

| | fase 2 | fase 3 (sin Calle 54) |
|---|---:|---:|
| comunas con y no nulo | 14 | **12** |
| filas etiquetadas | 392 | **336** |
| periodos | 28 | 28 |

San Javier (13) y San Cristóbal (60) pierden todo el y: su único `length_share` ≥ 0.05 venía de la nomenclatura completa de Calle 54. Eso confirma el diagnóstico de fase 2 (el TV es un tramo de centro; SIGMOV es la calle entera).

Corredores TV que no entran al promedio ponderado: los 7 del Bloque A + Calle 54 (calzadas N/S de Playa y Calle 58 cuentan como dos nombres crudos cada uno; `join_log.csv` `eje_sin_length_share=308`).

---

## BLOQUE C — QA de anomalías (solo evidencia)

Exportado: `reports/tables/qa_anomalias_geometria.csv` (172 filas). No se excluyó ni se fusionó nada.

### C.1 Bug de normalización: Av Oriental / Avenida Oriental

**Sí son el mismo eje físico duplicado.** `physical_axis()` deja “Av Oriental Calzada este/oeste” → `Av Oriental` y deja `Avenida Oriental` como otro canónico porque el diccionario `src/etl/corredores_normalizados.csv` los separa a propósito (`No unificar con Avenida Oriental: es una calzada`). El match SIGMOV, sin embargo, es idéntico:

- mismos 54 `segmento_id` (conjunto igual, verificado);
- misma longitud 7.328 km;
- mismos pesos: Candelaria 0.916, Robledo 0.084.

Filas de TV (`tiempos_viaje_clean.parquet`, 1 510 filas totales) bajo cada nombre:

| nombre en TV | filas |
|---|---:|
| Avenida Oriental | **56** |
| Av Oriental Calzada este | **28** |
| Av Oriental Calzada oeste | **28** |
| Calle 58 Av Oriental Calzada norte | 28 (otro eje; sin geometría) |
| Calle 58 Av Oriental Calzada sur | 28 (otro eje; sin geometría) |

No existe el string crudo “Av Oriental”: ese nombre es el eje físico de las dos calzadas. **No se fusionó** — queda como bug de `corredores_normalizados.csv` para decidir con Gabriel.

Tres segmentos SIGMOV “Av. Oriental >(N)/(S)” caen en Robledo (ids 22393, 22731, 22750; 0.619 km = 8.4 %). Candelaria retiene 51 segmentos / 6.709 km. Revisar si esos tres de Robledo son homónimos o un error de la capa.

### C.2 Los otros tres casos, segmento a segmento

| corredor | n segmentos | km total | comunas | lectura (no decidir) |
|---|---:|---:|---|---|
| Girardot | 1 (id 17887, nombre `Girardot`) | 0.079 | Candelaria 100 % | Un único stub; no es Carrera 43 - Girardot (esa tiene 1.86 km y sí está aparte). |
| Avenida Nutibara | 2 (ids 9789, 20971) | **0.052** | Laureles 100 % | El 0.052 km de fase 2 es Nutibara, no Cúcuta. Match exacto `Av. Nutibara >SurOriente/NorOccidente`. |
| Carrera 54 - Cucuta | 19 | 1.619 | Candelaria 100 % | Geometría razonable de centro; no es el 0.052 km. |
| Avenida Ferrocarril | 42 | 3.936 | Candelaria 3.831 km (41 segs); Aranjuez 0.105 km (1 seg, share &lt; 0.05, no entra a pesos) | El match es `Av. del Ferrocarril` + alias; no es el eje metro completo. |

---

## BLOQUE D — Ridge en TimeSeriesSplit

### Diagnóstico (antes de corregir)

El Pipeline **sí se reajusta en cada fold** (`pipeline_refit_por_fold=1`). No hay fuga de un scaler global.

Peor fold = TimeSeriesSplit **4** (train 240, test 48; test = 2025-05 a 2025-08).

Causa concreta, no “Ridge inestable” en abstracto:

1. En el train de ese fold, `share_otros` es casi constante (`mean=3.05e-5`, `scale_=1.94e-5`, varianza 3.76e-10).
2. En el test, `share_otros` llega a 0.995 y `otros_suma` pasa de máximo 1 767 (train) a 17 978 363 (test).
3. StandardScaler produce \(|z|\) de 5e4–7e4. Ridge, con coeficientes pequeños, predice **312–1 404** contra y de test **1.22–1.69**.
4. R² del fold: **−35 851 606**. Media TimeSeriesSplit (alpha=100): **−7 170 321**.

`reports/tables/ridge_debug_timeseries.csv` guarda, para ese fold, `y_test`, `yhat_ridge`, `features_var_casi_cero` y `scaler_feature_min`. Tras el arreglo el CSV se reescribió con las predicciones ya recortadas; la explosión quedó documentada en la corrida previa (yhat 312–1404) y en `ridge_alpha_grid_timeseries.csv` (grilla **antes** del clip):

| alpha | R² medio TimeSeriesSplit |
|---:|---:|
| 1 | −13 507 146 |
| 10 | −12 030 701 |
| 100 | −7 170 321 |
| 1 000 | −1 121 923 |
| 10 000 | −23 869 |

Ningún alpha de la grilla resolvió el problema: no era falta de regularización lineal, era z-score de régimen-shift.

### Corrección aplicada

`StandardScalerFloorClip`: piso de `scale_` en 1e-3 y clip \(|z|\le 8`. Ridge **sigue en la tabla**.

Después del arreglo, el mismo fold 4: yhat **1.48–1.64**, R² **−1.96**, `features_var_casi_cero=share_otros`. Media TimeSeriesSplit de Ridge: **−0.403** (ya no −10⁷). Persistencia gana ese esquema (R² 0.112). Se declara **limitación**: Ridge bajo TimeSeriesSplit no captura el salto de aforo 2025; el clip evita el artefacto numérico, no convierte a Ridge en un modelo temporal usable.

---

## BLOQUE E — Brecha in/out

Referencia fase 2 (ganador entonces = xgboost por TimeSeriesSplit): R² in 0.780 − R² out 0.207 = **0.573**.

Ajuste pedido sobre árboles (se aplicó a XGBoost y LightGBM, no al ganador final): `max_depth=2`, `min_child_weight=20`, `min_child_samples=25`, `reg_alpha=1`, `reg_lambda=8`, `n_estimators=400`, `learning_rate=0.03`, early stopping 30 rondas con el 20 % final de periodos **del train del fold**.

| modelo | esquema | R² in | R² out | brecha in−out |
|---|---|---:|---:|---:|
| xgboost (fase 2, seleccionado TS) | TimeSeriesSplit | 0.780 | 0.207 | **0.573** |
| lightgbm (fase 2, mejor GroupKFold) | GroupKFold | 0.798 | 0.255 | 0.543 |
| xgboost / lightgbm (fase 3, más regularizados) | GroupKFold | −0.024 | −0.027 | **~0.003** |
| **ridge (fase 3, ganador GroupKFold)** | **GroupKFold** | **0.161** | **0.128** | **0.033** |

Los árboles quedaron subajustados (predicen casi la media; R² ligeramente negativo dentro y fuera). No se relajó la regularización para “ganar” RMSE de test. El ganador bajo el criterio G es Ridge: brecha **0.033**, defendible frente al 0.05 de la tesis, con R² out 0.128 (bajo, pero finito y por encima de persistencia −1.05 y de los árboles −0.027).

---

## BLOQUE F — Perfil de `otros_suma` y `share_otros`

`reports/tables/perfil_variables_sospechosas.csv` (muestra etiquetada con la variable no nula, n=274, 12 comunas). **No se eliminaron del modelo.**

| variable | var intra media | var inter | ratio intra/inter | η² (inter/total) | lectura |
|---|---:|---:|---:|---:|---|
| otros_suma | 1.56e13 | 3.00e12 | 5.19 | 0.155 | `variacion_temporal_relevante` |
| share_otros | 0.234 | 9.26e-5 | 2528 | 0.00035 | `variacion_temporal_relevante` |

La hipótesis “son un ID encubierto de comuna” **no se sostiene**: la varianza intra-comuna (a lo largo del tiempo) es mucho **mayor** que la inter-comuna. El motor es el choque de aforo 2025 (categoría `otros`), el mismo que tumbaba a Ridge en TimeSeriesSplit. Siguen en el top SHAP (`share_otros` #2, `otros_suma` #6) como señal temporal contaminada, no como etiqueta de comuna.

---

## BLOQUE G — Decisiones y supuestos

1. **Ganador = mayor R² out GroupKFold.** `pick_best()` ya no usa TimeSeriesSplit. `seleccionado=1` está en la fila `ridge, GroupKFold`. Ambos esquemas siguen completos en `metricas_modelo.csv`. `explain.py` se reejecutó sobre Ridge (`LinearExplainer` sobre el pipeline; TreeExplainer no aplica).
2. Cobertura 14/21 era la limitación aceptada; tras B es **12/21**. Sin cambio de código adicional. Documentado en `docs/supuestos_y_limitaciones.md`.
3. `y_p85_congestion` **no se recalculó**. La fórmula ponderada del diccionario se mantiene.

SHAP del ganador (media de `|SHAP|` entre 12 comunas; 240 filas = 12 × 20):

| rank | variable | \|SHAP\| medio |
|---:|---|---:|
| 1 | `mes_cos` | 1.989 |
| 2 | `share_otros` | 0.895 |
| 3 | `mes` | 0.866 |
| 4 | `share_autos` | 0.831 |
| 5 | `precip_mm_acum` | 0.652 |

`idx_*` siguen ausentes; dependence plots regenerados como placeholder.

---

## Tabla de métricas (criterio nuevo)

Muestra: **336** filas, **12** comunas, **28** periodos, 20 predictoras (se omiten `idx_*` 100 % NaN). Ridge `alpha=100`.

| modelo | esquema | R² out | sd | RMSE out | MAE out | R² in | seleccionado |
|---|---|---:|---:|---:|---:|---:|---:|
| xgboost | GroupKFold | −0.027 | 0.010 | 11.598 | 1.995 | −0.024 | 0 |
| lightgbm | GroupKFold | −0.027 | 0.010 | 11.599 | 1.995 | −0.024 | 0 |
| **ridge** | **GroupKFold** | **0.128** | 0.081 | **10.644** | 4.233 | **0.161** | **1** |
| persistencia | GroupKFold | −1.052 | 0.020 | 16.684 | 3.981 | −1.046 | 0 |
| xgboost | TimeSeriesSplit | −0.067 | 0.445 | 6.357 | 2.668 | 0.460 | 0 |
| lightgbm | TimeSeriesSplit | −0.060 | 0.428 | 6.357 | 2.668 | 0.440 | 0 |
| ridge | TimeSeriesSplit | −0.403 | 0.891 | 6.373 | 2.680 | 0.278 | 0 |
| persistencia | TimeSeriesSplit | 0.112 | 0.929 | 8.909 | 5.200 | 0.204 | 0 |

Ridge supera a persistencia y a los árboles **en GroupKFold**. En TimeSeriesSplit gana la persistencia. El artículo no puede vender plusvalía temporal.

---

## Sigue sin resolverse

1. **Siete ejes sin geometría** (incluido el centro: Bombona, La Playa, Greiff). OSM/Nominatim no entregó LineString. Decisión pendiente: recorte a tramo de sensor, otra capa, o exclusión permanente del y comunal.
2. **Av Oriental / Avenida Oriental** son un solo eje duplicado por el diccionario de normalización. 56 + 28 + 28 filas de TV. No fusionado. Robledo 8.4 % (3 segmentos) pendiente de revisión con Gabriel.
3. **Girardot 0.079 km y Nutibara 0.052 km**: el matching agarró stubs homónimos, no el corredor completo. Ferrocarril 3.94 km ≈ solo Candelaria. Evidencia en `qa_anomalias_geometria.csv`; sin exclusión.
4. **Ridge TimeSeriesSplit** ya no explota (−0.40, no −10⁷) pero **sigue perdiendo** frente a persistencia. Limitación del esquema lineal ante el régimen-shift de `otros` en 2025, no un bug oculto.
5. **Cobertura 12/21** (antes 14/21). Norte y tres corregimientos + San Javier + San Cristóbal sin y.
6. **`indices_comunas.csv` ausente.** Sin IVC 2013–2024 no hay contraste de vulnerabilidad. El supuesto `ivc_anual_repetido_en_12_meses` está declarado, no aplicado.
7. **Noviembre 2025**: y de 11 a 122 en diez comunas (mediana histórica ~1.37). Contamina RMSE y cualquier lectura de “pico de congestión”.
8. **n=336 &lt; 500–600.** Los árboles regularizados no generalizan; Ridge gana por ser el menos malo en GroupKFold, no por un mecanismo de última milla.
9. **Top SHAP** (`mes_cos`, `share_otros`, `mes`) no es un mecanismo de última milla. `share_otros` / `otros_suma` son choque temporal de aforo, no ID de comuna — y tampoco son hallazgo de movilidad hasta limpiar 2025.
