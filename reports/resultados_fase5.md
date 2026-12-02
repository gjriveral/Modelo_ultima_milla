# Resultados fase 5

Fecha del corrido: 2026-09-22. Cada cifra cita archivo o columna. El estándar es el de `reports/resultados_fase3.md` y `reports/resultados_fase4.md`.

Fuentes leídas / escritas en esta corrida:

- catálogo de tramo: `Datos/anexoTDV-.../2025/SIMM_PM_2.3.1_GRAL_INF10_Tiempos de viaje Entrega 10_04112025.xlsx`, hoja `Octubre 2025`, columnas `ID Corredor`, `Corredor`, `Inicio`, `Fin`, `longitud km` (verificado idéntico en Dic 2025, `n_diff=0`)
- `data/interim/tv_catalogo_tramos.csv`
- `reports/tables/longitud_declarada_vs_matcheada.csv`
- `src/spatial/corredores_comuna_pesos.csv` (10 filas, 5 ejes)
- `data/interim/corredores_sin_geometria.csv` (29 filas)
- `data/interim/tv_nov2025_tipico_invalido.csv` (26/54 inválidos)
- `reports/tables/aforo_otros_rango_roto.csv`
- `data/processed/comuna_mes_integrado.parquet` / `dataset_modelo.parquet`
- `reports/tables/hp_search_arboles.csv` / `metricas_modelo.csv` / `shap_por_comuna.csv`

No se cambió el umbral [0.5, 2.0]. No se inventó recorte de Oriental. No se borró la serie de TV de Avenida Oriental: solo salió del panel de pesos.

---

## BLOQUE A — Longitud declarada vs geometría matcheada

### De dónde salió Inicio / Fin / longitud

No hay un catálogo aparte. Cada xlsx TDV trae, en la hoja del mes, las columnas `ID Corredor`, `Corredor`, `Inicio`, `Fin` y `longitud km` (aliases en `src/etl/tiempos_viaje.py`). El dato de Avenida Oriental (San Juan ↔ Villanueva, 1.6 km, ids 25/26) y el de las calzadas (Calle 44 ↔ Calle 58, 1.4 km, ids 137/138) sale de ahí, no de un metadato SIGMOV.

Se usó Octubre 2025 como catálogo y se contrastó con Diciembre 2025: mismas longitudes e Inicio/Fin (`n_diff=0`).

Agregación al eje físico (`src/spatial/auditar_longitudes.py`):

- dos sentidos del mismo tramo (mismo `{Inicio, Fin}` y misma longitud) cuentan **una** vez;
- calzadas / `id_corredor` con tramo distinto se **suman**.

Comparación: `longitud_km_declarada` vs `length_km_total` SIGMOV ya asignado. Razón = declarada / matcheada. `geometria_no_confiable` si la razón está fuera de **[0.5, 2.0]**. Ese umbral no se movió: Avenida Guayabal queda en 0.459 y sale; Avenida Regional (0.509) y Carrera 45 - El Palo (0.508) se quedan.

### Tabla completa

| eje | tramos (catálogo) | decl. km | SIGMOV km | razón | marca |
|---|---|---:|---:|---:|---|
| Autopista Sur | CTI↔Calle 10 (6.5) | 6.5 | — | — | sin_comparacion |
| Av Oriental | Calle 44↔Calle 58 este+oeste (1.4+1.4) | 2.8 | 7.328 | 0.382 | geometria_no_confiable |
| Av Primero de Mayo | Palace↔Bolívar (0.2) | 0.2 | — | — | sin_comparacion |
| Avenida 33 | Av 80↔Autopista Sur (2.6+2.5) | 5.1 | 8.891 | 0.574 | ok |
| Avenida 80 | Calle 65↔Calle 30 (5.1) | 5.1 | 22.646 | 0.225 | geometria_no_confiable |
| Avenida Colombia | Ferrocarril↔Av 80 (2.7) | 2.7 | 8.196 | 0.329 | geometria_no_confiable |
| Avenida El Poblado | Calle 30↔Calle 12Sur (3.8) | 3.8 | 14.778 | 0.257 | geometria_no_confiable |
| Avenida Ferrocarril | San Juan↔Barranquilla + calzadas Greiff↔San Juan (2.3+1.2+1.2) | 4.7 | 3.936 | 1.194 | ok |
| Avenida Guayabal | Calle 12Sur↔Calle 30 (4.1) | 4.1 | 8.923 | 0.459 | geometria_no_confiable |
| Avenida Las Palmas | Chuscalito↔Sandiego (6.0+5.9) | 11.9 | 32.459 | 0.367 | geometria_no_confiable |
| Avenida Las Vegas | Calle 4 Sur↔12 Sur + Calle 10↔18 Sur (1.0+2.9) | 3.9 | 18.375 | 0.212 | geometria_no_confiable |
| Avenida Nutibara | Av 33↔San Juan (1.5) | 1.5 | 0.052 | 28.625 | geometria_no_confiable |
| Avenida Oriental | Villanueva↔San Juan (1.6) | 1.6 | 7.328 | 0.218 | geometria_no_confiable |
| Avenida Regional | Tugo↔San Juan (6.6) | 6.6 | 12.974 | 0.509 | ok |
| Avenida Regional Paralela | Solla↔Punto Cero (5.6) | 5.6 | — | — | sin_comparacion |
| Avenida San Juan / Calle 44 | Av 80↔Regional + tramos centro (2.5+0.7+0.8) | 4.0 | 10.300 | 0.388 | geometria_no_confiable |
| Calle 30 | Industriales↔Av 80 (2.9) | 2.9 | 9.127 | 0.318 | geometria_no_confiable |
| Calle 46 - Bombona | Ferrocarril↔Cra 43 (1.3) | 1.3 | — | — | sin_comparacion |
| Calle 48 - Pichincha | Cra 53↔Ferrocarril + Cra 47↔Bolívar (0.4+0.3) | 0.7 | 3.746 | 0.187 | geometria_no_confiable |
| Calle 52 Av La Playa | Oriental↔Cra 43 + Cra 43↔Palace (0.3+0.65) | 0.95 | — | — | sin_comparacion |
| Calle 53 Avenida de Greiff | Bolívar↔Ferrocarril (0.75) | 0.75 | — | — | sin_comparacion |
| Calle 54 | Cra 43↔Bolívar (0.75) | 0.75 | — | — | sin_comparacion (ya excluida en fase 3) |
| Calle 58 Av Oriental | Cra 47↔Ferrocarril (1.0+1.0) | 2.0 | — | — | sin_comparacion |
| Carrera 43 - Girardot | Calle 58↔San Juan (1.3) | 1.3 | 1.857 | 0.700 | ok |
| Carrera 45 - El Palo | San Juan↔Calle 58 (1.3) | 1.3 | 2.558 | 0.508 | ok |
| Carrera 47 - Sucre | Calle 57↔Calle 48 (0.85) | 0.85 | 1.899 | 0.448 | geometria_no_confiable |
| Carrera 50 - Palace | San Juan↔Greiff (0.75) | 0.75 | 2.792 | 0.269 | geometria_no_confiable |
| Carrera 51 - Bolivar | Calle 57 B↔Greiff (0.5) | 0.5 | 6.865 | 0.073 | geometria_no_confiable |
| Carrera 53 - Cundinamarca | Greiff↔Calle 58 (0.45) | 0.45 | 3.622 | 0.124 | geometria_no_confiable |
| Carrera 54 - Cucuta | Calle 58↔Greiff (0.4) | 0.4 | 1.619 | 0.247 | geometria_no_confiable |
| Carrera 64C | Punto Cero↔Solla (5.3) | 5.3 | 1.219 | 4.347 | geometria_no_confiable |
| Carrera 65 | San Juan↔Barranquilla (2.2) | 2.2 | 25.626 | 0.086 | geometria_no_confiable |
| Girardot | La Playa↔Calle 48 (0.35) | 0.35 | 0.079 | 4.422 | geometria_no_confiable |

CSV: `reports/tables/longitud_declarada_vs_matcheada.csv`. `sin_comparacion` = sin geometría SIGMOV previa (los 7 OSM fallidos + Calle 54). No se les inventó match.

### Qué se excluyó y por qué

19 ejes con geometría previa quedaron `geometria_no_confiable` y salieron de `corredores_comuna_pesos.csv` hacia `corredores_sin_geometria.csv` con `motivo=longitud_declarada_no_coincide` y ambas longitudes como evidencia. El patrón es el de siempre: SIGMOV entrega la avenida completa; el TDV mide un tramo corto. No se dejó ninguno de esos 19 en el panel con un `length_share` que ya se sabe incorrecto.

**Fe de erratas (2 de octubre de 2026).** El conteo correcto es 20 ejes `geometria_no_confiable`, según la tabla de este informe (líneas 40-72) y `longitud_declarada_vs_matcheada.csv`.

Quedan **5 ejes / 10 filas** en pesos:

| eje | razón | comunas (length_share ≥ 0.05) |
|---|---:|---|
| Avenida 33 | 0.574 | Laureles 0.423, Belén 0.283, Candelaria 0.206 |
| Avenida Ferrocarril | 1.194 | Candelaria 0.973 |
| Avenida Regional | 0.509 | El Poblado 0.370, Candelaria 0.086 |
| Carrera 43 - Girardot | 0.700 | Candelaria 0.902, Villa Hermosa 0.098 |
| Carrera 45 - El Palo | 0.508 | Candelaria 0.889, Villa Hermosa 0.111 |

### Recorte Oriental (San Juan↔Villanueva y Calle 44↔Calle 58)

Se intentó recortar la línea SIGMOV disuelta de “Oriental” con puntos de corte buscados por nombre en la misma capa (más 253 segmentos extra de Calle 58 / Calle 44 / San Juan vía ArcGIS). Villanueva **no aparece** en los nombres SIGMOV. Calle 44 y Calle 58 sí; el `substring` entre los puntos proyectados sobre la avenida dio **0.000 km** (los nearest-points colapsan al mismo sitio). Razón indefinida / fuera de [0.5, 2.0]. Mensaje: `recorte_fuera_de_tolerancia_0.5_2.0`.

Sin recorte confiable, **ambos** ejes (Avenida Oriental 1.6 km y Av Oriental calzadas 2.8 km) salen del panel. No se sigue usando la geometría de la avenida completa para ninguno de los dos. Las series de TV **no** se borraron: siguen siendo tramos distintos (fase 4).

---

## BLOQUE B — Dos anomalías de calidad

### Noviembre 2025 (TV típico)

Regla: corredor-sentido con típico de nov-2025 &lt; 20 % de la mediana del mismo par en los demás meses → inválido (NaN, no cero). `data/interim/tv_nov2025_tipico_invalido.csv`: **26 / 54** series. Ejemplos: Regional SN 2 s vs 406; Autopista Sur 4 vs 533; Av 80 7–9 vs ~780; Av 33 17–18 vs ~370. Ejes cortos de centro (Girardot, El Palo, Bolívar, calzadas Oriental) quedan por encima del umbral.

En `tiempos_viaje_clean.parquet` se anularon media / mediana / p85 de esas 26 filas (`p85` no nulo 1510 → 1484). El join omite p85 NaN del promedio ponderado. El lag espacial ya usa solo `y_{j,t-1}` finito, así que noviembre inválido no entra al acoplamiento de diciembre.

**Comuna-mes sin y por esta exclusión** (entre las 5 comunas que aún tienen geometría fiable):

| comuna | oct-2025 | nov-2025 | motivo |
|---|---|---|---|
| Villa Hermosa | sí | sí | Girardot + El Palo válidos |
| La Candelaria | sí | sí | Girardot + El Palo (Ferrocarril típico caído) |
| Laureles Estadio | sí | **sin y** | solo Av 33, típico inválido |
| El Poblado | sí | **sin y** | solo Regional, típico inválido |
| Belén | sí | **sin y** | solo Av 33, típico inválido |

**3 comuna-mes** quedan sin dato (Laureles, El Poblado, Belén en nov-2025). Las otras 16 unidades ya no tenían y por el Bloque A.

### Aforo “otros”

Se revisó **cada mes** desde mayo 2025 hasta agosto 2026 (`reports/tables/aforo_otros_rango_roto.csv`, hoja `Aforo_mensual_ciudad`):

| mes | autos / motos / buses | share_otros | estado |
|---|---|---:|---|
| 2025-04 | &gt; 0 | 0.0027 % | normal |
| 2025-05 … 2026-04 (12 meses) | **0 / 0 / 0** | **99.1 %** | clasificador roto |
| 2026-05 | vuelven | 11.9 % | clasificación de vuelta; otros aún altos pero &lt; 50 % |
| 2026-06 … 2026-08 | &gt; 0 | ~0 | recuperado |

El problema **sí se recupera**: no en 2025, sino en **mayo 2026** (parcial, 11.9 %) y de forma limpia en **junio 2026**. El rango inválido real es mayo 2025–abril 2026, no una suposición de “hasta el último mes”.

Tratamiento solo en ese rango (`src/features/build_features.py`):

- `otros_suma` y `share_otros` → NaN;
- `share_autos/motos/buses/camiones` → NaN (autos+motos+buses = 0: no hay composición usable; dejar `share_autos=0` sería mentir);
- `tpd_suma` se **conserva** como volumen (los vehículos se contaron; mayo 2025 ya viene bajo en la fuente, `dias_validos` mediano 11);
- la fila no se tira.

Mayo 2026 no entra al rango roto (`share_otros` 12.5 % en el panel, autos presentes). No se tocó.

### Cobertura y n tras reprocesar

| | fase 4 | fase 5 (A + B) |
|---|---:|---:|
| ejes en pesos | 25 (12 comunas) | **5** |
| comunas con y no nulo | 12 | **5** (8, 10, 11, 14, 16) |
| filas etiquetadas | 336 | **137** |
| periodos con al menos un y | 28 | 28 (nov-2025: solo 2 comunas) |
| panel total | 3 278 | 3 278 |
| `indices_tesis` | 0 | 0 |

5 × 28 = 140 celdas posibles; 3 NaN de noviembre → 137. `dataset_modelo.parquet` y `comuna_mes_integrado.parquet` reescritos. `docs/supuestos_y_limitaciones.md` sigue citando 12/21 y 336: esas cifras quedaron viejas.

---

## BLOQUE C — Retuning sobre datos limpios

Misma grilla que fase 4: `max_depth ∈ {2,3,4,5}`, `min_child ∈ {1,5,10,20}`, `reg_alpha,reg_lambda ∈ {0,0.1,1,5}`, `lr ∈ {0.01,0.03,0.1}`, `n_estimators=500`, early stopping 30. 58 combinaciones × 2 modelos = 116 filas en `hp_search_arboles.csv`.

`validation_from_train` ahora toma solo periodos con **y finito** dentro del train del fold. Noviembre vacío (Laureles / Poblado / Belén) no entra a la reserva del 20 %. GroupKFold: 5 folds (`n_comunas=5` = `MIN_COMUNAS_GROUPKFOLD`).

| modelo | max_depth | min_child | α | λ | lr | R² out | R² in | brecha |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| xgboost (mejor de 58) | 4 | 20 | 0.1 | 0.1 | 0.1 | −0.074 | 0.186 | 0.260 |
| lightgbm (mejor de 58) | 4 | 1 | 0 | 0.1 | 0.1 | −0.161 | 0.168 | 0.329 |

Rango xgboost R² out: [−0.570, −0.074]. Ningún árbol queda en positivo.

Criterio de ganador = mayor R² out GroupKFold entre xgboost, lightgbm, ridge y persistencia. Gana **xgboost** (−0.074), por encima de persistencia (−0.319) y ridge (−1.273). Se reejecutó `explain.py` sobre ese ganador (`reports/figures/shap_summary.png`, `shap_por_comuna.csv`).

SHAP (media de `|SHAP|` entre 5 comunas):

| rank | variable | \|SHAP\| medio |
|---:|---|---:|
| 1 | `tasa_muertos` | 0.036 |
| 2 | `buses_suma` | 0.034 |
| 3 | `mes` | 0.024 |
| 4 | `tasa_siniestros` | 0.023 |
| 5 | `precip_mm_acum` | 0.023 |
| 6 | `lag_espacial_y` | 0.023 |

`share_otros` baja al puesto 15 (0.007): el choque de aforo ya no domina. `idx_*` siguen ausentes; dependence plots = placeholder.

---

## Tabla de métricas final

Muestra: **137** filas, **5** comunas, **28** periodos, 20 predictoras. Ridge `alpha=100`. RMSE ya no está inflado por el y de noviembre (escala ~0.3, no ~10).

| modelo | esquema | R² out | sd | RMSE out | MAE out | R² in | seleccionado |
|---|---|---:|---:|---:|---:|---:|---:|
| **xgboost** | **GroupKFold** | **−0.074** | 0.197 | **0.314** | 0.153 | 0.186 | **1** |
| lightgbm | GroupKFold | −0.161 | 0.417 | 0.330 | 0.168 | 0.168 | 0 |
| ridge | GroupKFold | −1.273 | 1.891 | 0.325 | 0.198 | 0.232 | 0 |
| persistencia | GroupKFold | −0.319 | 0.510 | 0.397 | 0.179 | −0.600 | 0 |
| xgboost | TimeSeriesSplit | −0.476 | 0.503 | 0.364 | 0.207 | 0.307 | 0 |
| lightgbm | TimeSeriesSplit | −0.724 | 0.850 | 0.375 | 0.221 | 0.743 | 0 |
| ridge | TimeSeriesSplit | −0.198 | 0.292 | 0.344 | 0.187 | 0.409 | 0 |
| persistencia | TimeSeriesSplit | −0.301 | 0.839 | 0.402 | 0.232 | 0.206 | 0 |

El ganador tiene R² out **negativo**. Gana porque los demás están peor, no porque explique congestión. Ridge se cae en leave-one-comuna (5 grupos, n=137). En TimeSeriesSplit el menos malo es Ridge (−0.198), todavía negativo. El artículo no puede vender plusvalía de modelo.

---

## Sigue sin resolverse

1. **Cobertura 5/21, n=137.** El umbral [0.5, 2.0] deja solo cinco ejes. Sin recorte sistemático de SIGMOV al tramo TDV (Inicio/Fin) no hay camino de vuelta a 12 comunas sin reintroducir geometría falsa. Guayabal (0.459) y Sucre (0.448) están a un pelo; no se relajó el corte.
2. **Siete ejes sin geometría** (Sur, Primero de Mayo, Regional Paralela, Bombona, La Playa, Greiff, Calle 58 Av Oriental) + Calle 54. OSM/Nominatim no entregó LineString.
3. **Oriental:** recorte 0 km. Hace falta un punto Villanueva (OSM o capa de intersecciones) o un recorte manual revisado, no un nearest-point sobre la avenida completa.
4. **R² out &lt; 0** en todos los candidatos GroupKFold. Con 5 comunas el GroupKFold es casi leave-one-group-out; no hay n para árboles ni para Ridge.
5. **`indices_comunas.csv` ausente.** Sin IVC no hay contraste de vulnerabilidad.
6. **Aforo mayo 2026** aún tiene 11.9 % de “otros”. Se dejó válido (umbral 50 % + autos presentes). No se decidió un segundo umbral.
7. **`docs/supuestos_y_limitaciones.md`** no se reescribió; sigue en cifras de fase 3 (12 comunas, 336 filas).
8. El diseño asumía 500–600 filas. Estamos en 137. Cualquier afirmación de “modelo de última milla” sobre este panel es, hoy, descriptiva de cinco corredores del centro-sur, no de la ciudad.
