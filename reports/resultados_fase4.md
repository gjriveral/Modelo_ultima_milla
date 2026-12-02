# Resultados fase 4

Fecha del corrido: 2026-09-22. Cada cifra cita archivo o columna. El estándar es el de `reports/resultados_fase3.md`.

Fuentes: `data/interim/tiempos_viaje_clean.parquet`; xlsx TDV oct/nov/dic 2025; `Datos/Aforo_lpr_medellin.xlsx`; `reports/tables/investigacion_nov2025.md`; `reports/tables/hp_search_arboles.csv`; `reports/tables/metricas_modelo.csv`.

---

## BLOQUE A — Avenida Oriental: no se eliminó

La hipótesis de Gabriel (serie agregada = unión/promedio de las dos calzadas) **no se confirma**. Se detuvo la eliminación.

Evidencia en el parquet mensual (28 meses × 2 sentidos):

- `n_observaciones` de “Avenida Oriental” ≈ este + oeste (p. ej. oct-2025: 980 = 490+490; nov-2025: 950 = 475+475). Los calendarios coinciden.
- El **p85 no es el de las calzadas**. En un mes normal la diferencia es 0.05–0.27; en nov-2025 es 26.72 vs 4.31 (SN).

Evidencia en el microdato (`Entrega 10_04112025.xlsx`, hoja Octubre 2025):

| serie | id_corredor | longitud km | Inicio / Fin | overlap (fecha_hora, sentido, TV) |
|---|---|---:|---|---|
| Avenida Oriental | 25 y 26 | 1.6 | San Juan ↔ Villanueva | 5 / 980 coincidencias exactas de TV |
| Calzada este | 137 | 1.4 | Calle 44 - San Juan → Calle 58 | — |
| Calzada oeste | 138 | 1.4 | Calle 58 → Calle 44 - San Juan | — |

Mismo día y hora en 956/980 filas, pero TV segundos no coinciden (mediana de la diferencia vs la calzada más cercana = +38 s) y **TV típico nunca coincide**. No son la misma medición: son tramos distintos (1.6 km vs 1.4 km; IDs 25/26 vs 137/138).

`corredores_normalizados.csv`, pesos y panel **no se tocaron**. Cobertura igual que fase 3: **12 comunas, 336 filas etiquetadas, 28 periodos**.

---

## BLOQUE B — Noviembre 2025 (solo investigación)

Detalle completo: `reports/tables/investigacion_nov2025.md`. Resumen:

El y comunal salta **solo en noviembre 2025** (mediana 57.1; máx. 122.0 en El Poblado). Diez de doce comunas tienen y>10; Villa Hermosa 4.82 y Aranjuez 1.70 casi no. Diciembre vuelve a 1.57.

El salto **está en el corredor**, no solo en el agregado: 30/54 series con p85>5. Avenida Regional SN 1.43→343; Autopista Sur 2.15→292. Ejes cortos de centro (Girardot, Bolívar) casi no cambian.

En el xlsx de noviembre el índice diario está alto **los 30 días** (mediana 3.4–6.0). No hay un día-evento.

**Mecanismo:** el TV en segundos es el de siempre (Regional 404 / 430 / 442 en oct/nov/dic). El **TV típico** de los ejes largos se cae (Regional 410→**2**→413 s; Autopista Sur 530→**4**→543). 2 s para 6.6 km no es un tiempo típico real. El índice = TV/típico explota por el denominador. En diciembre el típico se restaura. La hoja `Hoja1` es un checklist SI/SI/SI, sin nota metodológica. Encabezados idénticos a octubre y diciembre.

**Aforo `otros`:** otro fallo, **otro mes**. Desde **mayo 2025** hasta abril 2026, autos=motos=buses=0 y TPD ≈ Otros (share 99.1 %). El Excel de aforo es un solo libro (`Aforo_mensual_ciudad`, 12 columnas desde 2021). Noviembre 2025 no cambia de esquema; cambian los valores. Mayo 2025 tiene `dias_validos` mediano 11 (mes de arranque). En junio 2026 la clasificación por tipo vuelve.

Fuentes públicas: cierres culturales de fines de semana (14–16 y 28–30 nov, barriales); cierre Las Areneras/Amagá **aplazado** al 13 ene 2026; semáforos en Laureles. Nada cubre 30 días ni un típico de 2 s. Citas en el md de investigación.

**Lectura:** (b) calidad de dato / metodología. Dos fallos desfasados. (a) no sostiene (TV observado no sube; no hay pico de un día). (c) solo en el *porqué* interno del típico de noviembre. **No se filtró noviembre 2025.**

---

## BLOQUE C — Búsqueda de hiperparámetros

Se descartaron los fijos de fase 3. Búsqueda sobre **GroupKFold** (58 combinaciones por modelo, producto cartesiano muestreado con todos los valores de `max_depth ∈ {2,3,4,5}`, `min_child ∈ {1,5,10,20}`, `reg_alpha,reg_lambda ∈ {0,0.1,1,5}`, `learning_rate ∈ {0.01,0.03,0.1}`), `n_estimators=500`, early stopping 30 rondas en el 20 % final de periodos **del train del fold**. Tabla: `reports/tables/hp_search_arboles.csv` (116 filas).

| modelo | max_depth | min_child | reg_alpha | reg_lambda | lr | R² out | R² in | brecha |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| xgboost (mejor de 58) | 4 | 10 | 0 | 0.1 | 0.1 | −0.026 | −0.023 | 0.003 |
| lightgbm (mejor de 58) | 4 | 1 | 0 | 0.1 | 0.1 | −0.026 | −0.023 | 0.003 |

Las 58 combinaciones de cada modelo quedan en R² out ∈ [−0.028, −0.026]. Aumentar capacidad no mueve el GroupKFold: el early stopping reserva los últimos periodos del train (incluye nov-2025) como validación, así que el ajuste no ve el mes anómalo, y el test de cada fold sí lo tiene en las comunas dejadas fuera. Ridge no usa esa partición: entrena en todo el train.

### Criterio de ganador (GroupKFold R² out)

Sigue siendo **Ridge**. No se reejecutó `explain.py`.

| modelo | esquema | R² out | sd | R² in | RMSE out | seleccionado |
|---|---|---:|---:|---:|---:|---:|
| xgboost | GroupKFold | −0.026 | 0.010 | −0.023 | 11.592 | 0 |
| lightgbm | GroupKFold | −0.026 | 0.010 | −0.023 | 11.592 | 0 |
| **ridge** | **GroupKFold** | **0.128** | 0.081 | **0.161** | **10.644** | **1** |
| persistencia | GroupKFold | −1.052 | 0.020 | −1.046 | 16.684 | 0 |
| xgboost | TimeSeriesSplit | −0.074 | 0.511 | 0.558 | 6.358 | 0 |
| lightgbm | TimeSeriesSplit | 0.064 | 0.344 | 0.782 | 6.348 | 0 |
| ridge | TimeSeriesSplit | −0.403 | 0.891 | 0.278 | 6.373 | 0 |
| persistencia | TimeSeriesSplit | 0.112 | 0.929 | 0.204 | 8.909 | 0 |

Muestra: 336 filas, 12 comunas, 28 periodos. Brecha del ganador: **0.161 − 0.128 = 0.033**.

---

## Sigue sin resolverse (respecto de fase 3)

1. **Siete ejes sin geometría OSM/SIGMOV** — igual.
2. **Av Oriental / Avenida Oriental** — no son el mismo microdato (Bloque A). Siguen como dos ejes en pesos (misma geometría SIGMOV). Decisión de fusión **cerrada en contra** de borrar “Avenida Oriental”; el duplicado geométrico en `corredores_comuna_pesos.csv` sigue.
3. **Girardot 0.079 km / Nutibara 0.052 km / Ferrocarril casi solo Candelaria** — igual; no se tocó.
4. **Ridge TimeSeriesSplit** −0.40 frente a persistencia 0.11 — igual.
5. **Cobertura 12/21** — igual (A no cambió n).
6. **`indices_comunas.csv` ausente** — igual.
7. **Noviembre 2025** — ahora está diagnosticado (TV típico corrupto) pero **sin tratamiento**. El y de ese mes sigue en el dataset y domina RMSE/R².
8. **Aforo `otros` mayo 2025–abril 2026** — clasificador LPR apagado; no se filtró. Distinto del fallo de y.
9. **n=336 &lt; 500–600** — igual. Los árboles, aun bien buscados, no ganan a Ridge en GroupKFold con este y.
10. **Top SHAP** — sin re-explain; el ganador no cambió.
