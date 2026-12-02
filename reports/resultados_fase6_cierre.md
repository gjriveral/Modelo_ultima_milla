# Resultados fase 6 — cierre y reencuadre

Fecha: 2026-09-22. El pipeline **queda congelado** en el estado de fase 5. No se buscó cobertura extra ni se movió el umbral [0.5, 2.0]. El artículo se reencuadra como aporte metodológico (protocolo de auditoría espacial + marco ABM-XGBoost aplicado a un caso ilustrativo de 5 corredores). Cada cifra cita archivo o columna. El R² negativo **no se suaviza**.

Fuentes de este cierre:

- `docs/supuestos_y_limitaciones.md` (reescrito)
- `reports/protocolo_auditoria_espacial.md` (nuevo)
- `reports/resultados_fase2.md` … `resultados_fase5.md`
- `reports/tables/metricas_modelo.csv`, `longitud_declarada_vs_matcheada.csv`, `corredores_finales_resumen.csv`, `shap_por_comuna.csv`
- `reports/figures/shap_summary.png`
- `src/spatial/corredores_comuna_pesos.csv`, `data/interim/corredores_sin_geometria.csv`

---

## BLOQUE A — Supuestos y limitaciones congelados

Reescrito desde cero: `docs/supuestos_y_limitaciones.md`. Las cifras 12 comunas / 336 filas de fase 3 **ya no están** en ese archivo.

Estado final:

| magnitud | valor | archivo / columna |
|---|---|---|
| comunas con y | **5 / 21** | `metricas_modelo.csv` `n_comunas=5` |
| códigos | 8 Villa Hermosa, 10 La Candelaria, 11 Laureles Estadio, 14 El Poblado, 16 Belén | `corredores_comuna_pesos.csv` `comuna_codigo` |
| filas etiquetadas | **137** | `features_log.csv` `filas_con_target=137`; `metricas_modelo.csv` `n_filas=137` |
| periodos | **28** (nov-2025: solo 2 comunas) | `n_periodos=28` |
| ejes en pesos | **5** (10 filas) | `corredores_comuna_pesos.csv` |
| ejes fuera | **28** | `corredores_sin_geometria.csv` (20 `longitud_declarada_no_coincide` + 7 sin geometría + Calle 54) |

Umbral [0.5, 2.0]: decisión declarada, no relajada. Guayabal 0.459 y Sucre 0.448 fuera; Regional 0.509 y El Palo 0.508 dentro (`longitud_declarada_vs_matcheada.csv`).

Anomalías (NaN, no cero):

- TV típico nov-2025: 26/54 series; 3 comuna-mes sin y (Laureles, Poblado, Belén). Columnas anuladas: `indice_congestion_media/mediana/p85`.
- Aforo otros: mayo 2025–abril 2026. NaN de `otros_suma` y de todas las `share_*`; `tpd_suma` se conserva. Mayo 2026 (11.9 %) no se marca. Se recupera en junio 2026.

**Frase para el artículo:** cualquier afirmación sobre un “modelo predictivo de congestión” se limita a estos 5 corredores del centro-sur/sur de Medellín, no a la ciudad.

Métricas GroupKFold (`metricas_modelo.csv`): **todos** los R² out son negativos. Ganador xgboost **−0.074** (`seleccionado=1`). Gana por ser el menos malo (lightgbm −0.161, persistencia −0.319, ridge −1.273). RMSE del ganador 0.314; R² in 0.186. Brecha in−out = 0.260.

---

## BLOQUE B — Protocolo de auditoría espacial

Documento base de Metodología: `reports/protocolo_auditoria_espacial.md`. Cinco fases, con evidencia numérica de las corridas 2–5:

| fase | hallazgo | evidencia |
|---|---|---|
| 1. Asignación binaria | 3/21 comunas, **n=84** (Candelaria, Poblado, Guayabal) | `qa_pipeline.md`; `informe_auditoria_pipeline.md`; entonces `filas_con_target=84` |
| 2. Pesos SIGMOV | 26 ejes, 14/21, **n=392**; CRS EPSG:9377 | `resultados_fase2.md`; `fuente_geometria_corredores.txt` |
| 3. Sub-tramo vs avenida | Oriental 1.6 km (ids 25/26, San Juan↔Villanueva) vs SIGMOV 7.328 km; overlap TV 5/980; calzadas ids 137/138, 1.4 km | `resultados_fase4.md`; `longitud_declarada_vs_matcheada.csv` |
| 4. Validación sistemática | catálogo Inicio/Fin/`longitud km`; razón decl/match; umbral [0.5, 2.0] **declarado**, no estimado; 5 `ok` / 20 fuera / 8 sin comparación | `auditar_longitudes.py`; CSV de 33 filas |
| 5. Anomalías | 20 % de la mediana (26/54); barrido aforo 12 meses rotos, recuperación 2026-05/06 | `tv_nov2025_tipico_invalido.csv`; `aforo_otros_rango_roto.csv` |

Tras fase 3 (sin Calle 54, aún sin auditoría de longitud): **12 comunas, n=336** (`resultados_fase3.md`). Tras fase 5: **5 comunas, n=137**. Ese descenso es el resultado del protocolo, no un fallo de ETL.

El umbral [0.5, 2.0] y el 20 % no tienen justificación estadística previa: son decisiones metodológicas declaradas (protocolo §4.4 y §5.1). No se cambian en el cierre.

---

## BLOQUE C — Paquete final de tablas y figuras

No se reentrenó. Se confirmó (o restauró si faltaba) lo siguiente.

### Confirmados, consistentes con fase 5

| artefacto | estado | contenido |
|---|---|---|
| `reports/tables/metricas_modelo.csv` | sin regenerar | 8 filas (4 modelos × 2 esquemas); `n_filas=137`, `n_comunas=5`, `n_periodos=28`; `seleccionado=1` en xgboost/GroupKFold |
| `reports/tables/longitud_declarada_vs_matcheada.csv` | sin regenerar | **33** filas (el enunciado decía 31: el archivo tiene 33 ejes canónicos = 5 ok + 20 no confiables + 8 sin comparación) |
| `reports/tables/shap_por_comuna.csv` | 100 filas = 5 × 20 | mismo ganador xgboost n=137 |
| `reports/figures/shap_summary.png` | **restaurado** | no estaba en disco; `explain.py` sobre `modelo_mejor.joblib` (xgboost, n=137, p=20). Dependence `idx_*` = placeholder |
| `src/spatial/corredores_comuna_pesos.csv` | 10 filas / 5 ejes | no se tocó |
| `data/processed/dataset_modelo.parquet` | 3 278 filas, 137 con y | no se tocó |

`data/interim/corredores_sin_geometria.csv` se **alineó** al estado de fase 5: tenía solo 8 filas (había perdido las exclusiones por longitud). Quedó en **28** filas (el enunciado decía 29: 7+1+20=28). Ningún eje de pesos aparece ahí.

### Tabla nueva

`reports/tables/corredores_finales_resumen.csv` (10 filas): los 5 corredores con `length_share` por comuna, longitud declarada y razón.

| corredor | decl. km | SIGMOV km | razón | comuna (`length_share`) |
|---|---:|---:|---:|---|
| Avenida 33 | 5.1 | 8.891 | 0.574 | Laureles 0.423; Belén 0.283; Candelaria 0.206 |
| Avenida Ferrocarril | 4.7 | 3.936 | 1.194 | Candelaria 0.973 |
| Avenida Regional | 6.6 | 12.974 | 0.509 | El Poblado 0.370; Candelaria 0.086 |
| Carrera 43 - Girardot | 1.3 | 1.857 | 0.700 | Candelaria 0.902; Villa Hermosa 0.098 |
| Carrera 45 - El Palo | 1.3 | 2.558 | 0.508 | Candelaria 0.889; Villa Hermosa 0.111 |

### Diagrama del pipeline (exclusiones)

```mermaid
flowchart TD
    src["Fuentes: TDV xlsx + SIGMOV EPSG:9377 + aforo LPR + pluvio + siniestros"]
    etl["ETL: tiempos_viaje / aforo / pluvio / siniestros"]
    cat["33 ejes físicos del catálogo TDV<br/>Inicio, Fin, longitud km"]
    bin["Fase 1 — join binario incluir=1<br/>21 comunas → 3 con y · n=84"]
    w["Fase 2 — length_share SIGMOV<br/>26 ejes con geometría · 14 comunas · n=392"]
    c54["Fase 3 — fuera Calle 54<br/>12 comunas · n=336"]
    aud["Fase 5 — razón decl/SIGMOV ∈ [0.5, 2.0]<br/>5 ejes ok · 20 longitud no coincide · 8 sin geometría"]
    qc["Limpieza: 26 series TV típico nov-2025 → NaN<br/>aforo otros 2025-05..2026-04 → NaN shares"]
    panel["Panel congelado<br/>5 comunas con y · 28 periodos · n=137"]
    feat["dataset_modelo.parquet<br/>3278 filas, 20 predictoras, idx_* ausentes"]
    mod["GroupKFold: xgboost −0.074 · lgbm −0.161<br/>persistencia −0.319 · ridge −1.273"]

    src --> etl --> cat --> bin --> w --> c54 --> aud --> qc --> panel --> feat --> mod
```

Lectura del embudo: **33 ejes del catálogo → 5 finales**; **21 comunas → 5 con y**; **84 (fase 1) → 392 (fase 2) → 336 (fase 3) → 137 (fase 5)**. El último corte es el protocolo, no una pérdida de datos brutos.

### Métricas finales (las 8 filas)

| modelo | esquema | R² out | sd | RMSE out | R² in | seleccionado |
|---|---|---:|---:|---:|---:|---:|
| **xgboost** | **GroupKFold** | **−0.074** | 0.197 | 0.314 | 0.186 | **1** |
| lightgbm | GroupKFold | −0.161 | 0.417 | 0.330 | 0.168 | 0 |
| ridge | GroupKFold | −1.273 | 1.891 | 0.325 | 0.232 | 0 |
| persistencia | GroupKFold | −0.319 | 0.510 | 0.397 | −0.600 | 0 |
| xgboost | TimeSeriesSplit | −0.476 | 0.503 | 0.364 | 0.307 | 0 |
| lightgbm | TimeSeriesSplit | −0.724 | 0.850 | 0.375 | 0.743 | 0 |
| ridge | TimeSeriesSplit | −0.198 | 0.292 | 0.344 | 0.409 | 0 |
| persistencia | TimeSeriesSplit | −0.301 | 0.839 | 0.402 | 0.206 | 0 |

SHAP del ganador (media de `|SHAP|` entre 5 comunas): `tasa_muertos` 0.036, `buses_suma` 0.034, `mes` 0.024, `tasa_siniestros` 0.023, `precip_mm_acum` 0.023. No interpreta un modelo que gana a la media del test.

---

## Qué queda abierto (y qué no se va a resolver en este repo)

1. Recorte SIGMOV al tramo Inicio/Fin para los 20 ejes fuera de [0.5, 2.0]. Congelado: no se busca.
2. Siete ejes sin LineString. Congelado.
3. Oriental 0 km de recorte. Congelado.
4. R² out &lt; 0 en todos los candidatos. Se reporta; no se busca otro algoritmo para forzar un positivo.
5. `indices_comunas.csv` ausente.
6. Aforo mayo 2026 con 11.9 % de “otros”: válido bajo la regla declarada.
7. Moran no reestimado en n=5.

El entregable del artículo, a partir de aquí, es el **protocolo** (documento B) y el caso ilustrativo de 5 corredores (tabla C), no un mapa de congestión de Medellín.
