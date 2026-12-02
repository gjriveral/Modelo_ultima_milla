# Resultados fase 2

Fecha del corrido reportado: 2026-09-22. Este archivo **no reejecuta** el pipeline: consolida salidas ya escritas. Cada cifra cita archivo o columna. El estándar es el de `reports/qa_pipeline.md`.

Fuentes leídas:

- `data/interim/fuente_geometria_corredores.txt`
- `src/etl/corredores_normalizados.csv` (40 filas)
- `src/spatial/corredores_comuna_pesos.csv` (58 filas)
- `data/interim/corredores_sin_geometria.csv` (7 filas)
- `data/interim/corredores_match_geometria.csv`
- `reports/tables/qa_pesos_vs_manual.csv` (18 filas)
- `data/processed/comuna_mes_integrado.parquet` / `dataset_modelo.parquet` / `features_log.csv` / `diccionario_variables.csv` / `esda_log.csv`
- `reports/tables/metricas_modelo.csv` / `shap_por_comuna.csv`
- `reports/qa_pipeline_v2.md`

---

## SECCIÓN 1 — Geometría vial y pesos corredor→comuna

### 1.1 Fuente de geometría

**Geoportal oficial de Medellín**, no OSM/osmnx.

Evidencia (`data/interim/fuente_geometria_corredores.txt`):

```
fuente=Geomedellin Segmento Vial - Flujo (VA_SIGMOV_Segmentovial/1)
url=https://www.medellin.gov.co/servidormapas/rest/services/transporte/VA_SIGMOV_Segmentovial/MapServer/1
alternativa_descartada=Eje de nomenclatura (VM_Transporte/0); OSM/osmnx no se uso
crs_nativo=EPSG:9377
```

Por qué: la capa REST respondió (conteo ArcGIS 35 442 segmentos; 30 679 con `nombre` no nulo en el parquet cacheado) y el campo `nombre` coincide con los corredores de TV (`Av. El Poblado >(S)`, `Calle 48 / Pichincha`). El Eje de nomenclatura se descartó porque `name` es tramo catastral (`43A-CL 14 SUR`). OSM no se usó: la oficial era descargable.

### 1.2 Cobertura de geometría

`corredores_normalizados.csv`: **40** filas, **40** `canonical_name` distintos. Tras agrupar calzadas N/S o E/O del mismo eje físico: **33** ejes.

| estado | ejes físicos | nombres canónicos cubiertos |
|---|---:|---:|
| Con geometría en `corredores_comuna_pesos.csv` | **26** | **31** |
| En `data/interim/corredores_sin_geometria.csv` | **7** | **9** |
| **Total** | **33** | **40** |

Los 26 ejes con peso producen **58** filas comuna–eje (`length_share ≥ 0.05`).

Los 7 ejes (y 9 canónicos) **sin geometría**, tal como están en `corredores_sin_geometria.csv` (`motivo=sin_nombre_candidato` en todos):

| corredor_canonico | miembros del diccionario |
|---|---|
| Autopista Sur | Autopista Sur |
| Av Primero de Mayo | Av Primero de Mayo |
| Avenida Regional Paralela | Avenida Regional Paralela |
| Calle 46 - Bombona | Calle 46 - Bombona |
| Calle 52 Av La Playa | Calle 52 Av La Playa Calzada norte; Calle 52 Av La Playa Calzada sur |
| Calle 53 Avenida de Greiff | Calle 53 Avenida de Greiff |
| Calle 58 Av Oriental | Calle 58 Av Oriental Calzada norte; Calle 58 Av Oriental Calzada sur |

En SIGMOV no hay `nombre` con Bombona, Playa, Greiff, Mayo ni Paralela. Autopista Sur solo aparece como “Salida a Autopista Sur” (excluida como nudo). No se inventó geometría ni se cayó a OSM por corredor.

### 1.3 Histograma de longitud (share dominante)

Unidad: los **26** ejes con al menos una fila en `corredores_comuna_pesos.csv`. Dominante = máximo `length_share` del eje.

| clase | criterio | n ejes | % de 26 |
|---|---|---:|---:|
| Una sola comuna dominante | max `length_share` ≥ 0.9 | **9** | 34.6 |
| Repartidos en 2+ comunas (o resto fuera / &lt;5%) | max `length_share` &lt; 0.9 | **17** | 65.4 |

**≥ 0.9 (9):** Av Oriental 0.916 (Candelaria); Avenida Oriental 0.916 (Candelaria); Avenida Ferrocarril 0.973 (Candelaria); Avenida Guayabal 0.977 (Guayabal); Avenida Nutibara 0.952 (Laureles; longitud total solo 0.052 km); Carrera 43 - Girardot 0.902 (Candelaria); Carrera 47 - Sucre 1.000 (Candelaria); Carrera 54 - Cucuta 1.000 (Candelaria); Girardot 1.000 (Candelaria; longitud total 0.079 km).

**&lt; 0.9 (17):** Avenida 33 (0.423 Laureles); Avenida 80 (0.287 Belén); Avenida Colombia (0.617 Laureles); Avenida El Poblado (0.666 Poblado); Avenida Las Palmas (0.357 Santa Elena); Avenida Las Vegas (0.316 Poblado; una sola comuna ≥5%); Avenida Regional (0.370 Poblado); Avenida San Juan / Calle 44 (0.412 Laureles); Calle 30 (0.540 Belén); Calle 48 - Pichincha (0.608 Candelaria); Calle 54 (0.169 Laureles); Carrera 45 - El Palo (0.889 Candelaria); Carrera 50 - Palace (0.844 Candelaria); Carrera 51 - Bolivar (0.823 Candelaria); Carrera 53 - Cundinamarca (0.526 Candelaria); Carrera 64C (0.658 Castilla); Carrera 65 (0.338 Castilla).

### 1.4 Contraste vs asignación manual (`incluir=1`, n=18)

Fuente: `reports/tables/qa_pesos_vs_manual.csv`. Columna `coincide`: **12** = 1, **6** = 0.

**Coinciden (12):** Calle 48 - Pichincha; Carrera 43 - Girardot; Carrera 45 - El Palo; Carrera 47 - Sucre; Carrera 50 - Palace; Carrera 51 - Bolivar; Carrera 53 - Cundinamarca; Carrera 54 - Cucuta; Girardot; Avenida Oriental; Avenida Guayabal; Avenida El Poblado. En todos la comuna dominante por longitud es la asignada a mano (Candelaria 10, Guayabal 15 o Poblado 14).

**Discrepancias (6), lado a lado:**

| corredor_manual | comuna manual (código) | comuna dominante por longitud (código, share) |
|---|---|---|
| Calle 46 - Bombona | La Candelaria (10) | *(sin geometría)* |
| Calle 52 Av La Playa Calzada norte | La Candelaria (10) | *(sin geometría)* |
| Calle 52 Av La Playa Calzada sur | La Candelaria (10) | *(sin geometría)* |
| Calle 53 Avenida de Greiff | La Candelaria (10) | *(sin geometría)* |
| Calle 54 | La Candelaria (10) | Laureles Estadio (11, 0.1689). Candelaria no entra: su share de la Calle 54 oficial es &lt; 0.05 |
| Autopista Sur | Guayabal (15) | *(sin geometría)* |

No se resolvieron en el pipeline. Cinco de seis son ausencia de `nombre` SIGMOV; Calle 54 es un choque de definición (toda la nomenclatura vs. el tramo centro de TV).

---

## SECCIÓN 2 — Acoplamiento espacial reconstruido

El join de TV dejó de usar `incluir=1` y pasó a promedio ponderado por `length_share` (`src/spatial/join.py`, `aggregate_tiempos`). Aforo y pluviometría no se tocaron (siguen en sjoin puntual).

### 2.1 Unidades con `indice_congestion` no nulo en ≥1 mes

| | n / 21 | códigos |
|---|---:|---|
| **Antes** (binario `incluir=1`) | **3** | 10 Candelaria, 14 Poblado, 15 Guayabal |
| **Después** (pesos) | **14** | 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 60, 90 |

Siguen en cero: 1 Popular, 2 Santa Cruz, 3 Manrique, 6 Doce de Octubre, 50 Palmitas, 70 Altavista, 80 San Antonio de Prado (7/21). Cada una de las 14 cubiertas tiene 12 meses con dato, en más de un año (392 / 14 = 28 periodos-comuna).

Evidencia: `esda_log.csv` `n_valid=14` en `indice_congestion_p85`; `features_log.csv` `filas_con_target=392`.

### 2.2 Filas del dataset y comunas representadas

`dataset_modelo.parquet` conserva **todas** las filas del panel (no filtra por y). El “84” de la auditoría v1 era el conteo con target no nulo, no el tamaño del parquet (entonces también 3 278).

| | filas parquet | filas con `y_p85_congestion` no nulo | comunas distintas con y |
|---|---:|---:|---:|
| **Antes** | 3 278 | **84** | **3** |
| **Después** | 3 278 | **392** | **14** |

Evidencia: `features_log.csv` `filas_panel=3278`, `filas_con_target=392`; `metricas_modelo.csv` `n_filas=392`, `n_comunas=14`, `n_periodos=28`.

### 2.3 Fórmula de `y_p85_congestion`

Texto literal de `data/processed/diccionario_variables.csv`, columna `formula`, fila `y_p85_congestion`:

> y_{i,t} = sum_{c in C_{i,t}} w_{c,i} * Q_{0.85}(TV_{c,s,t} / TV_tipico_{c,s,t}) / sum_{c in C_{i,t}} w_{c,i}; w_{c,i} = length_share del eje fisico c en la comuna i (corredores_comuna_pesos.csv). C_{i,t} = ejes con peso en i y p85 observado en t (sin dato ese mes: se excluye; no se reescalan los demas pesos salvo dividir por la suma de los presentes). Equivalente a indice_congestion_p85_media del panel. NO entra n_siniestros, n_heridos ni n_muertos.

`fuente` = `tiempos_viaje + corredores_comuna_pesos`. El p85 sigue calculándose en corredor-sentido-mes (`src/etl/tiempos_viaje.py`); el cambio es el agregador comunal (ponderado, no media simple de `incluir=1`).

---

## SECCIÓN 3 — ESDA, modelado y explicabilidad reconstruidos

### 3.1 Moran de congestión

`data/processed/esda_log.csv`, fila `indice_congestion_p85`:

- I = **−0.0736017152216929**
- p_sim = **0.442**
- n_valid = **14** (n_sin_dato = 7)
- motivo = `ok`
- EI = −0.076923 (≈ −1/(14−1))

n = 14 ≥ 8: **no** se emitió la advertencia de fragilidad (`MIN_N_INTERPRET=8` en `src/spatial/esda.py`; el print de aviso solo corre si `n_valid < 8`). I ≈ EI: no hay autocorrelación espacial de la congestión p85.

Tasa de siniestralidad (misma corrida, no pedida aquí): I = 0.181851, p_sim = 0.052, n = 16.

### 3.2 Métricas completas y brecha del ganador

`reports/tables/metricas_modelo.csv`: 8 filas. Ganador `seleccionado=1`: **xgboost / TimeSeriesSplit**. Ridge `alpha=100` en `ridge_alpha`. GroupKFold `n_splits=5` (`groupkfold_modo=group_kfold`; 14 comunas ≥ 5, no LOGO).

**GroupKFold** (n_test medio 78.4; persistencia 75.6; n_train medio 313.6):

| modelo | R² out | R² in | RMSE out | RMSE in | MAE out | MAE in |
|---|---:|---:|---:|---:|---:|---:|
| xgboost | 0.2256 ± 0.2841 | 0.7688 ± 0.0505 | 8.200 | 5.101 | 2.620 | 1.656 |
| lightgbm | 0.2552 ± 0.3158 | 0.7978 ± 0.0514 | 7.928 | 4.771 | 2.402 | 1.486 |
| ridge | 0.0742 ± 0.0680 | 0.1441 ± 0.0091 | 9.785 | 9.891 | 3.838 | 3.598 |
| persistencia | −1.0430 ± 0.0168 | −1.0380 ± 0.0043 | 14.978 | 15.544 | 3.523 | 3.306 |

**TimeSeriesSplit** (n_test medio 56; n_train medio 224; persistencia train 210):

| modelo | R² out | R² in | RMSE out | RMSE in | MAE out | MAE in |
|---|---:|---:|---:|---:|---:|---:|
| xgboost | **0.2069 ± 0.3009** | 0.7796 ± 0.0463 | 5.808 | 0.068 | 2.258 | 0.048 |
| lightgbm | −0.4969 ± 1.6089 | 0.7610 ± 0.0544 | 5.837 | 0.070 | 2.287 | 0.051 |
| ridge | −9 581 389 ± 21 424 636 | 0.2847 ± 0.0391 | 159.8 | 0.122 | 144.4 | 0.092 |
| persistencia | 0.1083 ± 0.8999 | 0.1409 ± 0.1919 | 8.162 | 0.124 | 4.408 | 0.094 |

Brecha del ganador (xgboost, TimeSeriesSplit):

> R² in − R² out = 0.77961850 − 0.20689569 = **0.5727** ≫ 0.05 (tesis: 0.051).

En GroupKFold la brecha xgboost es 0.7688 − 0.2256 = **0.5432**.

### 3.3 ¿El ganador supera a Ridge y persistencia en GroupKFold?

**Sí.** R² medio GroupKFold, lado a lado:

| | xgboost (ganador) | ridge | persistencia |
|---|---:|---:|---:|
| **Antes** (n=84, 3 comunas) | −37.97 | −16.20 | −1.03 |
| **Después** (n=392, 14 comunas) | **0.2256** | **0.0742** | **−1.0430** |

0.2256 > 0.0742 y 0.2256 > −1.043. LightGBM espacial es más alto (0.2552) pero la regla de selección sigue siendo TimeSeriesSplit; no se cambió.

### 3.4 Ridge en TimeSeriesSplit tras StandardScaler

- R² out **después** = **−9 581 388.51** (`metricas_modelo.csv`)
- R² out **antes** = −4 934 712
- `ridge_alpha` = **100.0**
- Pipeline: `SimpleImputer` + `StandardScaler` + `Ridge(alpha=100)` (`src/modeling/train.py`, `make_ridge`)

El scaler saneó GroupKFold (de −16.20 a +0.074) y **no** saneó TimeSeriesSplit (sigue en 10⁶ negativos). No se ajustó alpha para forzarlo.

### 3.5 Join `indices_comunas.csv` y SHAP

**Gabriel no lo compartió.** Ruta comprobada en el corrido: `RAW_DATA_DIR/Tesis/indices_comunas.csv` **no existe**. `features_log.csv`: `indices_tesis_presentes=0`, `filas_idx_habitat_no_nulo=0`. Las tres `idx_*` no entraron a las 20 predictoras del ganador.

Dependence plots **siguen como placeholder** (regenerados, no borrados):

- `reports/figures/shap_dependence_idx_habitat.png`
- `reports/figures/shap_dependence_idx_tejido_social.png`
- `reports/figures/shap_dependence_idx_pobreza.png`

Top-5 |SHAP| medio entre 14 comunas (`shap_por_comuna.csv`, 280 filas = 14 × 20):

| rank | variable | \|SHAP\| medio |
|---:|---|---:|
| 1 | `mes` | 2.557 |
| 2 | `otros_suma` | 1.269 |
| 3 | `lag_espacial_y` | 1.103 |
| 4 | `precip_mm_acum` | 0.933 |
| 5 | `share_otros` | 0.579 |

`idx_pobreza` / `idx_habitat` / `idx_tejido_social` no aparecen. No hay contraste posible con el hallazgo de pobreza de la tesis.

### 3.6 `n_eventos_lluvia_intensa`

**Se renombró** a `n_minutos_lluvia_intensa` en `FEATURE_COLS`, en `clima_features()` y en `diccionario_variables.csv`. **No** se agregó `n_dias_lluvia_intensa`: `pluviometria_clean.parquet` es estacion–mes y no permite reconstruir días-estación sin releer la serie minutaria (~15 GB).

Unidad en el diccionario: `minutos intensos / mes`. Fórmula: `sum_e #{minutos en t : max(p1_e,p2_e) >= 0.508 mm y calidad==1}`.

### 3.7 Resumen PASS/WARNING/FAIL de `qa_pipeline_v2.md` (bloques 4, 5 y 6)

Copia del recuadro de `reports/qa_pipeline_v2.md`:

| bloque | PASS | WARNING | FAIL |
|---|---:|---:|---:|
| 4 ESDA | 2 | 0 | 0 |
| 5 Modelado | 3 | 0 | 1 |
| 6 Explicabilidad | 2 | 0 | 1 |
| **Total 4–6** | **7** | **0** | **2** |

FAIL que quedan: **5.3** (brecha in/out 0.57) y **6.2** (placeholders de `idx_*`). El Ridge TimeSeriesSplit se anotó como WARNING narrativo dentro de 5.2; no se contó como ítem extra.

---

## SECCIÓN 4 — Resumen ejecutivo

| indicador | Antes (auditoría v1 / binario) | Después (fase 2) |
|---|---|---|
| Comunas con TV (`indice_congestion` no nulo ≥1 mes) | 3 / 21 | **14 / 21** |
| n del dataset (filas con y no nulo) | 84 | **392** |
| I de Moran congestión (n, I, p) | n=3; I y p = NaN (no estimado) | **n=14; I=−0.0736; p=0.442** |
| R² GroupKFold ganador / Ridge / persistencia | −37.97 / −16.20 / −1.03 | **0.226 / 0.074 / −1.043** |
| R² Ridge TimeSeriesSplit | −4 934 712 | **−9 581 389** (alpha=100, con StandardScaler) |
| IVC tesis (`idx_habitat`, `idx_tejido_social`, `idx_pobreza`) | CSV ausente; 0 filas; dependence placeholder | **Sigue ausente; 0 filas; placeholder regenerado** |

### Lo que sigue sin resolverse (antes de diseñar tablas y figuras del artículo)

1. **Siete ejes de TV sin geometría oficial**, entre ellos tres del centro que la asignación manual daba por cubiertos (Bombona, La Playa, Greiff) y Autopista Sur. El artículo no puede tratar esos corredores como asignados a comuna. Hay que decidir: OSM solo para esos, recorte a tramo de sensor, o excluirlos.
2. **Calle 54:** la nomenclatura SIGMOV es la calle completa (dominante Laureles 16.9%; Candelaria &lt;5%). El TV “Calle 54” es un tramo centro. Mezclarlos en el y comunal de Laureles/San Javier/San Cristóbal es un error de constructo, no un hallazgo espacial.
3. **Longitudes anómalas que ya están en la tabla de pesos:** Girardot 0.079 km; Nutibara 0.052 km; Ferrocarril 3.94 km casi solo en Candelaria (el eje metro no está entero). Publicar esos `length_share` como “reparto real” sería engañoso.
4. **Av Oriental / Avenida Oriental** comparten la misma geometría SIGMOV y un 8.4% en Robledo. Eso no cuadra con el eje oriente del centro; merece revisión de segmentos antes de un mapa.
5. **Siete unidades territoriales siguen sin y** (Popular, Santa Cruz, Manrique, Doce de Octubre, Palmitas, Altavista, San Antonio de Prado). Un “modelo de ciudad” con 14/21 no cubre el norte ni tres corregimientos.
6. **El target sigue sin ser el p85 comunal de TV/TV típico.** Es un promedio ponderado de p85 de corredor-sentido. La auditoría v1 lo marcó FAIL (3.1). Fase 2 cambió los pesos, no la definición del p85. Métodos tienen que decirlo o recalcular.
7. **Sobreajuste:** brecha R² in/out del ganador = 0.57. In-sample TimeSeries de xgboost (R² 0.78, RMSE 0.068) vs out (0.21, RMSE 5.81) no es comparable a la tesis (brecha 0.05). No hay plusvalía temporal que vender sin más regularización o menos predictores.
8. **Ridge TimeSeriesSplit es inutilizable** (−9.6e6) con el scaler que se pidió para arreglarlo. No usar esa celda en una tabla del artículo sin una nota o sin sacar a Ridge de ese esquema.
9. **LightGBM gana a XGBoost en GroupKFold (0.255 vs 0.226)** y pierde en TimeSeriesSplit. La etiqueta “ganador = xgboost” es un artefacto de la regla de selección, no un consenso de los dos CV.
10. **`indices_comunas.csv` no está.** Sin eso no hay SHAP de pobreza/hábitat/tejido y no se puede contrastar la tesis. Los PNG de dependence no son resultados.
11. **n=392 &lt; 500–600** del diseño original. Mejor que 84, insuficiente para el relato de “muestra de ciudad-mes” de la tesis.
12. **Top SHAP (`mes`, `otros_suma`, `lag_espacial_y`)** no es un mecanismo de última milla. `otros_suma` y `share_otros` huelen a artefacto de aforo. Revisar antes de convertirlos en hallazgo.

Hasta que 1–4, 6, 8 y 10 no tengan una decisión explícita (no un ajuste silencioso), las tablas/figuras del artículo van a congelar constructos que la propia corrida ya señaló como rotos.
