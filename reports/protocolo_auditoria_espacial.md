# Protocolo de auditoría espacial (insumo de Metodología)

Documento de método, no de resultados. Describe las cinco fases de auditoría que dejaron el panel en 5 corredores / 5 comunas / 137 filas. Cada paso cita el archivo o la columna que lo evidencia. El umbral [0.5, 2.0] y la regla del 20 % **no se relajan** en este texto: se justifican como decisiones declaradas.

Estado congelado: fase 5. Cifras de cobertura en `docs/supuestos_y_limitaciones.md`.

---

## 1. Problema original: asignación binaria corredor → comuna

**Qué se hacía.** Un corredor de tiempos de viaje se asignaba a **una** comuna (`incluir=1` en `src/spatial/corredores_comuna.csv`). El resto de intersecciones quedaba `incluir=0` / `confianza=revisar`. El y comunal era la media simple de los corredores “dentro”.

**Causa raíz de la cobertura inicial.** Solo tres comunas tenían al menos un corredor con `incluir=1` y serie de TV: La Candelaria (10), El Poblado (14) y Guayabal (15). Eso produce **3/21** unidades y **84** filas etiquetadas (3 × 28 periodos). Evidencia: `reports/qa_pipeline.md` y `reports/informe_auditoria_pipeline.md` (`features_log.csv` de entonces, `filas_con_target=84`; `metricas_modelo.csv` `n_filas=84`, `n_comunas=3`).

En el CSV binario había **54** filas `incluir=0` de **22** corredores únicos ambiguos (Av Oriental este/oeste, Av 33, Av 80, Ferrocarril, Regional, San Juan, Calle 30, Carrera 64C, Carrera 65, etc.; `informe_auditoria_pipeline.md`). Un eje que cruza dos o tres comunas se trataba como si existiera en una sola. El I de Moran de congestión ni se estimaba (n=3).

**Lección metodológica.** La unidad de análisis (comuna-mes) no coincide con la unidad de medición (corredor-sentido-mes) si el vínculo espacial es un bit. El fallo no era “faltan datos de TV”: era el empareje.

---

## 2. Pesos por longitud SIGMOV

**Cambio.** Se dejó de usar `incluir=1`. El y comunal pasó a promedio ponderado por `length_share` (`src/spatial/join.py`, `aggregate_tiempos`; fórmula en `data/processed/diccionario_variables.csv`, fila `y_p85_congestion`):

\[
y_{i,t}=\frac{\sum_{c\in C_{i,t}} w_{c,i}\,Q_{0.85}(\mathrm{TV}_{c,s,t}/\mathrm{TV}^{típico}_{c,s,t})}{\sum_{c\in C_{i,t}} w_{c,i}},\quad w_{c,i}=\texttt{length\_share}.
\]

Si un eje no tiene p85 en \(t\), se omite; los demás pesos no se reescalan salvo dividir por la suma de los presentes.

**Fuente de geometría.** Geoportal oficial de Medellín, capa *Segmento vial – flujo* `VA_SIGMOV_Segmentovial/1`, CRS nativo **EPSG:9377**. Evidencia: `data/interim/fuente_geometria_corredores.txt` (`fuente=Geomedellin...`, `alternativa_descartada=Eje de nomenclatura; OSM/osmnx no se uso`). Conteos de entonces: 35 442 segmentos en el REST; 30 679 con `nombre` no nulo.

**Construcción de `length_share`** (`src/spatial/pesos_corredor.py`):

1. Emparejar el nombre canónico del TDV con `nombre` SIGMOV (exacto; si no, `rapidfuzz.ratio ≥ 85` con tipo+número de vía).
2. Disolver segmentos del mismo eje.
3. Intersecar con polígonos de comuna (mismas 21 unidades: comunas 1–16 y corregimientos 50/60/70/80/90).
4. `length_share = length_km_en_comuna / length_km_total`. Se descarta la fila si `length_share < 0.05` (`MIN_SHARE`).

Aforo y pluviometría no cambian de método (siguen en sjoin puntual). El rezago espacial es \(Wy_{t-1}\) Queen, no \(Wy_t\).

**Efecto inmediato (fase 2).** 26 ejes con geometría → 14 comunas, 392 filas (`reports/resultados_fase2.md`; `features_log.csv` de entonces `filas_con_target=392`). Siete ejes quedaron sin LineString (Autopista Sur, Primero de Mayo, Regional Paralela, Bombona, La Playa, Greiff, Calle 58 Av Oriental). No se inventó geometría.

---

## 3. Patrón sub-tramo vs avenida completa: Avenida Oriental

El matching por nombre entrega la **avenida SIGMOV completa**, no el tramo que mide el sensor. El caso que lo hizo visible es Avenida Oriental.

**Dos series distintas en el microdato** (xlsx `SIMM_PM_2.3.1_GRAL_INF10_Tiempos de viaje Entrega 10_04112025.xlsx`, hoja Octubre 2025; `reports/resultados_fase4.md`):

| serie | `id_corredor` | `longitud km` | `Inicio` / `Fin` | overlap (fecha_hora, sentido, TV) |
|---|---|---:|---|---|
| Avenida Oriental | 25 y 26 | 1.6 | San Juan ↔ Villanueva | 5 / 980 coincidencias exactas de TV |
| Calzada este | 137 | 1.4 | Calle 44 - San Juan → Calle 58 | — |
| Calzada oeste | 138 | 1.4 | Calle 58 → Calle 44 - San Juan | — |

Mismo día y hora en 956/980 filas, pero el TV en segundos no coincide (mediana de la diferencia vs la calzada más cercana = +38 s) y el **TV típico nunca coincide**. No son la misma medición.

**Choque con SIGMOV.** Ambos ejes canónicos (`Avenida Oriental`, `Av Oriental`) recibieron los **mismos** segmentos de la avenida completa: `length_km_total` = 7.328 km (`longitud_declarada_vs_matcheada.csv`). Razones: 1.6/7.328 = **0.218** y 2.8/7.328 = **0.382**, ambas fuera de [0.5, 2.0].

El intento de recortar la línea disuelta a San Juan/Calle 44 y Calle 58/Villanueva (`src/spatial/auditar_longitudes.py`, `try_clip_oriental`) no produjo un substring usable (Villanueva no está en los nombres SIGMOV; Calle 44 y Calle 58 proyectan al mismo punto → 0.000 km). Sin recorte dentro de tolerancia, **ambos** ejes salen del panel. Las series de TV se conservan.

Ese patrón se repite: Av 80 declara 5.1 km y SIGMOV entrega 22.6 km; El Poblado 3.8 vs 14.8; Carrera 65 2.2 vs 25.6; Nutibara 1.5 vs 0.052 (stub homónimo). El problema no es “Oriental”: es usar el nombre de la vía como si fuera el tramo monitoreado.

---

## 4. Protocolo sistemático de validación de longitud

Aplicable a todo eje que ya tenga geometría, no solo a Oriental. Implementación: `src/spatial/auditar_longitudes.py`. Salida: `reports/tables/longitud_declarada_vs_matcheada.csv` (**33** filas, una por eje canónico).

### 4.1 Catálogo de tramo desde el xlsx fuente

No hay un shapefile oficial del tramo de sensor. Cada entrega TDV trae, en la hoja del mes, las columnas:

- `ID Corredor`
- `Corredor`
- `Inicio`
- `Fin`
- `longitud km`

Aliases en `src/etl/tiempos_viaje.py`: `id_corredor`, `inicio`, `fin`, `longitud_km`. Catálogo de trabajo: `2025/SIMM_PM_2.3.1_GRAL_INF10_Tiempos de viaje Entrega 10_04112025.xlsx`, hoja `Octubre 2025`. Contraste: misma estructura en Diciembre 2025 (`Entrega 12_08012026_V2.xlsx`); `n_diff=0` en longitudes (>50 m). Copia tabular: `data/interim/tv_catalogo_tramos.csv`.

### 4.2 Agregación al eje físico

- Dos sentidos del **mismo** tramo (mismo conjunto `{Inicio, Fin}` y misma `longitud km`) cuentan **una** vez.
- Calzadas o `id_corredor` con tramo distinto se **suman** (p. ej. Av Oriental este+oeste 1.4+1.4 = 2.8 km).

El nombre canónico es el de `corredores_normalizados.csv` / `canonicalize_corredor`.

### 4.3 Razón declarada / matcheada

\[
r_c=\frac{L^{\mathrm{decl}}_c}{L^{\mathrm{SIGMOV}}_c}
\]

`L^{decl}` = `longitud_km_declarada` (suma de tramos únicos del eje). `L^{SIGMOV}` = `length_km_total` ya asignado en `corredores_comuna_pesos.csv`. Si falta alguno, `marca=sin_comparacion` (no se inventa match).

### 4.4 Umbral [0.5, 2.0]

`marca=geometria_no_confiable` si \(r_c\notin[0.5,2.0]\). Esos ejes salen de pesos y entran a `corredores_sin_geometria.csv` con `motivo=longitud_declarada_no_coincide` y ambas longitudes como evidencia. No permanecen en el panel con un `length_share` que ya se sabe incorrecto.

**Por qué no 0.4–2.5 u otro rango.** No hay justificación estadística previa (no es un intervalo de confianza, ni un percentil de \(r_c\), ni un ajuste a la muestra). El [0.5, 2.0] es una **decisión metodológica declarada**: “la geometría matcheada no puede medir menos de la mitad ni más del doble de lo que el corredor realmente mide” (enunciado de fase 5). Relajarlo a 0.4 incluiría Guayabal (0.459) y Sucre (0.448) *después* de ver los datos; eso sería *p-hacking* espacial. El umbral se congela. Avenida Regional (0.509) y El Palo (0.508) pasan por estar **dentro** del intervalo declarado, no porque se haya movido el corte.

Resultado: 5 ejes `ok`, 20 `geometria_no_confiable`, 8 `sin_comparacion`. Panel: 10 filas en `corredores_comuna_pesos.csv`.

---

## 5. Protocolo de detección de anomalías de calidad

Independiente de la geometría. Un y comunal “imposible” puede ser denominador corrupto o clasificador LPR apagado. Implementación: `src/etl/limpiar_calidad.py` + `aforo_features` en `src/features/build_features.py`.

### 5.1 Noviembre 2025 — regla del 20 %

Para cada corredor-sentido:

1. Mediana del TV típico en noviembre 2025 (`tv_tipico_mediana`).
2. Mediana del mismo par en **todos los demás meses** (`tv_tipico_ref`).
3. Inválido si `tv_tipico_mediana < 0.20 * tv_tipico_ref`.

Evidencia: `data/interim/tv_nov2025_tipico_invalido.csv` (26/54 `invalido=True`). Regional SN: 2 s vs 406 s (umbral 81.2). Av 33: 17–18 s vs ~370. El Palo: 122 vs 400 → **válido** (30 % > 20 %). Diagnóstico previo: `reports/tables/investigacion_nov2025.md` (el TV en segundos no sube; el típico se cae; el índice = TV/típico explota).

Tratamiento: NaN en `indice_congestion_*` de esa fila, no cero. El join y el lag espacial omiten no-finitos. 3 comuna-mes de las 5 cubiertas quedan sin y.

**Por qué 20 % y no otro corte.** Es el umbral de ejemplo fijado en el enunciado de fase 5 (“menor a, por ejemplo, el 20 % de la mediana”). No se optimizó contra el y comunal ni contra el R². Un 50 % habría marcado también series que no colapsan (El Palo 30 %). Un 5 % habría dejado pasar Av 33 (4.5 %). El 20 % se declara y se congela. Tabla de sensibilidad: no se calculó; si se calcula después de ver el modelo, debe etiquetarse como análisis *post hoc*.

### 5.2 Aforo “otros” — barrido mes a mes

No se asume “desde mayo 2025 hasta el final”. Se agrega `Aforo_lpr_medellin.xlsx` / `aforo_clean.parquet` por (`anio`, `mes`) y se marca `clasificacion_rota` si `share_otros ≥ 0.5` o (autos+motos+buses=0 y otros>0).

Evidencia: `reports/tables/aforo_otros_rango_roto.csv`.

| periodo | autos/motos/buses | share_otros | decisión |
|---|---|---:|---|
| ≤ 2025-04 | &gt; 0 | ~0 | válido |
| 2025-05 … 2026-04 | 0 | 99.1 % | inválido (12 meses) |
| 2026-05 | vuelven | 11.9 % | válido (parcial) |
| ≥ 2026-06 | &gt; 0 | ~0 | recuperado |

En el rango inválido: NaN de `otros_suma` y de **todas** las `share_*`; `tpd_suma` se conserva (volumen contado). La fila no se tira. Mayo 2026 no se marca: el umbral 0.5 + presencia de autos lo deja fuera.

---

## Cómo citar esto desde el artículo

1. Asignación binaria y 3/21, n=84 → `reports/qa_pipeline.md`, `informe_auditoria_pipeline.md`.
2. Pesos SIGMOV / EPSG:9377 / `length_share` → `data/interim/fuente_geometria_corredores.txt`, `src/spatial/pesos_corredor.py`, `diccionario_variables.csv`.
3. Oriental 1.6 km vs 7.3 km y microdato que no coincide → `reports/resultados_fase4.md`, `longitud_declarada_vs_matcheada.csv` filas `Avenida Oriental` y `Av Oriental`.
4. Catálogo, razón, umbral [0.5, 2.0] → este documento §4 y `longitud_declarada_vs_matcheada.csv`.
5. 20 % y barrido de aforo → `tv_nov2025_tipico_invalido.csv`, `aforo_otros_rango_roto.csv`.

El panel ilustrativo que queda después del protocolo es `reports/tables/corredores_finales_resumen.csv` (5 ejes, 10 filas comuna–eje).
