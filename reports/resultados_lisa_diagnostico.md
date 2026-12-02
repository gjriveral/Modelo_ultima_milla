# Diagnóstico: figura LISA vs panel congelado (fase 5/6)

Fecha del diagnóstico: 2026-09-22. **No se recalculó** Moran/LISA. **No se tocó** `corredores_comuna_pesos.csv`, el parquet, el joblib ni scripts de modelado. Cada cifra cita archivo, columna o línea.

La figura de dos paneles (Congestion p85 I=−0.074 p=0.442 n=14 | Tasa siniestralidad I=0.182 p=0.052 n=16) **no corresponde** al panel congelado (5 comunas, n=137). Es la corrida de **fase 2**, anterior a la auditoría de longitud y a la limpieza de TV/aforo.

---

## 1. Qué script la generó

`src/spatial/esda.py`.

| pieza | evidencia |
|---|---|
| entrada | `PANEL_PATH = PROCESSED_DIR / "comuna_mes_integrado.parquet"` (líneas 51, 352–358) |
| agregación transversal | `aggregate_comuna()` (líneas 95–131) |
| título del panel | `_moran_title()` línea 264: `I={I:.3f} p={p:.3f} n={n_valid}` |
| figura | `OUT_MAP = FIGURES_DIR / "lisa_map.png"` (línea 54); `plot_lisa_map(..., dpi=300)` (líneas 314–349, 386) |
| log | `data/processed/esda_log.csv` |
| LISA por comuna | `data/processed/esda_lisa.parquet` |

El texto del título encaja con el redondeo a 3 decimales de `esda_log.csv`:

| panel | `esda_log.csv` | título (`.3f`) |
|---|---|---|
| Congestion p85 | `I=−0.0736017152216929`, `p_sim=0.442`, `n_valid=14` | I=−0.074 p=0.442 n=14 |
| Tasa siniestralidad | `I=0.1818505132247779`, `p_sim=0.052`, `n_valid=16` | I=0.182 p=0.052 n=16 |

Misma cifra en `reports/resultados_fase2.md` §3.1 y `reports/qa_pipeline_v2.md`.

---

## 2. Sobre qué base corre cada LISA

No es el panel congelado de fase 5/6.

`esda.py` no lee `corredores_comuna_pesos.csv` ni `dataset_modelo.parquet`. Colapsa `comuna_mes_integrado.parquet` a **una fila por comuna** y usa solo las unidades con valor no nulo (`analyze_variable`, líneas 210–211: `values.dropna()`).

**Congestión p85 (n=14).** Media de `indice_congestion_p85_media` (`CONGESTION_COL`, líneas 56 y 102–106). Entra la comuna si esa media no es NaN. En la corrida que produjo la figura, esas 14 son las de `esda_lisa.parquet` / `variable=indice_congestion_p85`:

4 Aranjuez, 5 Castilla, 7 Robledo, 8 Villa Hermosa, 9 Buenos Aires, 10 La Candelaria, 11 Laureles Estadio, 12 La América, 13 San Javier, 14 El Poblado, 15 Guayabal, 16 Belén, 60 San Cristóbal, 90 Santa Elena.

Eso es **exactamente** el conjunto de fase 2 (`resultados_fase2.md` §2.1: “Después (pesos) **14** | 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 60, 90”; `filas_con_target=392`).

El panel **actual** (post fase 5) tiene y no nulo solo en 5 comunas y 137 filas:

```
comuna_mes_integrado.parquet, indice_congestion_p85_media notna
8 Villa Hermosa, 10 La Candelaria, 11 Laureles Estadio, 14 El Poblado, 16 Belén
n filas = 137
```

(`features_log.csv` `filas_con_target=137`; `metricas_modelo.csv` `n_comunas=5`). Las otras 9 del LISA (Aranjuez, Castilla, Robledo, Buenos Aires, La América, San Javier, Guayabal, San Cristóbal, Santa Elena) **ya no tienen y**.

**Tasa de siniestralidad (n=16).** Otro filtro, **independiente de TV y de geometría**. `aggregate_comuna` líneas 108–124: meses con `n_siniestros` no nulo, `tpd_suma` no nulo y `tpd_suma > 0`; tasa = `10000 * sum(n_siniestros) / sum(tpd_suma)`. No pasa por `corredores_comuna_pesos.csv`. Las 16 de `esda_lisa.parquet` / `variable=tasa_siniestralidad`:

3 Manrique, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 60, 80 San Antonio de Prado, 90.

Manrique (3) y San Antonio de Prado (80) entran a la tasa y **no** a la congestión. Ese n=16 sigue siendo el del parquet actual (aforo/siniestros no se recortaron por el umbral [0.5, 2.0]). La figura, aun así, es de la corrida de las 17:44 UTC, no de un LISA nuevo.

`esda_log.csv` `filas_panel=3278`, `n_unidades=21`, `queen_n=21`, `queen_aristas=59`, `motivo=ok` en ambas filas. El 3278 es el panel completo 21 × meses; no implica 14 comunas con y “congeladas”.

---

## 3. De qué corrida salen el 14 y el 16

**Fase 2 (pesos SIGMOV, antes de la auditoría de longitud).** No es fase 5/6. Tampoco se actualizó en fase 3.

| momento | comunas con y | n etiquetado | ¿se reejecutó `esda.py`? |
|---|---:|---:|---|
| Fase 1, `incluir=1` | 3 | 84 | Moran congestión no estimable (`qa_pipeline.md`) |
| Fase 2, `length_share` | **14** | 392 | **sí** → esta figura |
| Fase 3, sin Calle 54 | 12 | 336 | no (`resultados_fase3.md`: Moran “no se reestimó”) |
| Fase 5/6, umbral [0.5, 2.0] + limpiezas | **5** | 137 | no (`resultados_fase6_cierre.md` punto 7; `supuestos_y_limitaciones.md`) |

El 14 no es un criterio distinto “cualquier comuna con un dato”. Es: comunas que, **con los 26 ejes de fase 2** (incluida geometría que luego se marcó `geometria_no_confiable`), tenían `indice_congestion_p85_media` no nulo. El 16 sí es otro criterio: TPD y siniestros, sin filtro de geometría de TV.

San Javier (13) y San Cristóbal (60) están en el LISA de congestión porque en fase 2 “Calle 54” les daba `length_share`. Fase 3 las sacó del y (`motivo=coleccion_nomenclatura_no_representa_tramo_monitoreado`). La figura **todavía las pinta** como unidades con congestión.

---

## 4. Fecha de la figura vs fase 5

mtime UTC (`Path.stat().st_mtime`), mismo estándar que el mapa de corredores:

| archivo | mtime UTC | rol |
|---|---|---|
| `src/spatial/esda.py` | 2026-09-22 **17:43:00** | script |
| `reports/figures/lisa_map.png` | 2026-09-22 **17:44:37** | figura |
| `data/processed/esda_log.csv` | 2026-09-22 **17:44:37** | mismo segundo |
| `data/processed/esda_lisa.parquet` | 2026-09-22 **17:44:37** | mismo segundo |
| `reports/resultados_fase2.md` | 2026-09-22 17:51:40 | documenta n=14, I=−0.0736, p=0.442 |
| `src/spatial/corredores_comuna_pesos.csv` | 2026-09-22 **18:39:13** | 5 ejes (fase 5) |
| `data/processed/comuna_mes_integrado.parquet` | 2026-09-22 **18:44:32** | y en 5 comunas, 137 filas |
| `data/processed/dataset_modelo.parquet` | 2026-09-22 18:45:36 | `filas_con_target=137` |
| `reports/resultados_fase5.md` | 2026-09-22 18:47:53 | cierre de la auditoría |
| `reports/resultados_fase6_cierre.md` | 2026-09-22 19:14:55 | “Moran no reestimado en n=5” |

La figura es **anterior** a la fase 5: ~60 minutos antes del parquet congelado (17:44 vs 18:44 UTC; 12:44 vs 13:44 hora local UTC−5). `esda.py` no se volvió a correr después de `join.py` de fase 5. El PNG quedó **huérfano**: describe un panel que el parquet ya no es.

---

## 5. ¿LISA sobre las 5 comunas del panel congelado sería interpretable?

**No.** El protocolo de fase 6 acierta: no se reestimó, y no debe usarse como evidencia espacial de ciudad.

El propio script lo marcaría frágil sin que nadie lo re-ejecute:

| umbral | valor | línea | efecto con n=5 |
|---|---:|---:|---|
| `MIN_N_MORAN` | 4 | `esda.py:60` | n=5 ≥ 4: **sí escribiría** I y LISA (no NaN) |
| `MIN_N_INTERPRET` | 8 | `esda.py:61`, 251–254, 400–405 | n=5 < 8 → `motivo=n_menor_a_8_moran_fragil` y aviso: “no interpretar como evidencia espacial solida” |

Con n=3 (fase 1) el comentario de las líneas 218–219 ya dice que `p_sim` no es interpretable. n=5 está entre “se puede calcular” y “no se puede leer”: 5 permutaciones locales, Queen recortada a 5 polígonos (8, 10, 11, 14, 16), EI = −1/(5−1) = −0.25. Eso no es un mapa de Medellín.

`docs/supuestos_y_limitaciones.md`: “El I de Moran de congestión se estimó en fase 2 sobre 14 comunas (I=−0.0736, p=0.442) y **no se reestimó** sobre las 5 comunas finales.”

`reports/resultados_fase6_cierre.md` punto 7: “Moran no reestimado en n=5.”

---

## Lectura para el artículo

No usar `lisa_map.png` como resultado del caso ilustrativo de 5 corredores. Es ESDA de **fase 2** (14 comunas con geometría aún no auditada). El n=16 de siniestros nunca fue el panel de TV. Si se menciona Moran, citar solo fase 2 (I=−0.074, p=0.442, n=14) y declarar que no se actualizó. No hay un LISA de fase 5/6, y no se va a calcular uno con n=5.
