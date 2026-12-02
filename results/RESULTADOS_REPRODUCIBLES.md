# Resultados reproducibles

Comando: `python scripts/reproducir_resultados.py`.

| Cifra | Manuscrito | Regenerado | Estado | Nota |
|---|---:|---:|---|---|
| combinaciones | 58 | 58 | igual | 40 aleatorias más cobertura forzada, semilla 42 |
| fase 5 n | 137 | 137 | igual |  |
| fase 5 comunas | 5 | 5 | igual |  |
| Tabla 8 XGBoost R², HP congelado y rezago previo | -0.344 | -0.286 | cambió | misma especificación de variables del parquet guardado |
| Tabla 8 XGBoost R² sin fuga | -0.344 | -0.310 | cambió | búsqueda en la partición sin fuga; rezago por pliegue |
| Tabla 8 XGBoost DE | 0.714 | 0.437 | cambió |  |
| Tabla 8 XGBoost RMSE | 0.380 | 0.391 | igual |  |
| Tabla 8 XGBoost MAE | no calculado | 0.190 | nuevo | el manuscrito no publica el MAE de la tabla 8 |
| Tabla 8 LightGBM R² sin fuga | no calculado | -0.286 | nuevo | el manuscrito no evaluó LightGBM en esta partición |
| Tabla 8 LightGBM MAE | no calculado | 0.179 | nuevo |  |
| Tabla 8 Ridge R² | -1.645 | -1.645 | igual |  |
| Tabla 8 persistencia R² | -0.441 | -0.441 | igual |  |
| Tabla 8 XGBoost R² con índices unidos | -0.344 | -0.242 | cambió | hábitat, tejido, pobreza del export 2022-2024 y clima recalculado; 2025 de la tesis queda vacío |
| Moran panel final I | no calculado | -0.071 | nuevo | n=5; p=0.232; frágil=True |
| Moran panel final p | no calculado | 0.232 | nuevo |  |
| Moran fase 2 I | -0.074 | -0.074 | igual | log de la corrida con n=14; los pesos de esa fase ya no están para recomputarlo |
| Moran fase 2 p | 0.442 | 0.442 | igual |  |
| Spearman ρ | 0.560 | 0.564 | igual | p=0.322; n=5; empate de Belén y Laureles Estadio conservado |
| SHAP top 1 | tasa_muertos | mes | cambió | mes=0.082, tasa_muertos=0.056, precip_mm_acum=0.054, tasa_siniestros=0.026, autos_suma=0.021, lag_espacial_y=0.016 |
| PRISMA textos completos | 724 | 724 | igual | entrada de config/prisma_conteos.json; el archivo de cribado del 724 no está |
| PRISMA estudios | 1165 | 1165 | igual |  |
| PRISMA identificados | 29485 | 29485 | igual |  |
| Tabla 7 XGBoost GroupKFold R² | -0.074 | -0.074 | igual | sale de reports/tables/metricas_modelo.csv de la partición de cinco grupos |
| sensibilidad [0.4, 2.5] | -0.213 | no calculado | no regenerado | faltan los pesos por comuna de Guayabal y Sucre |
| sensibilidad [0.6, 1.8] | -0.438 | no calculado | no regenerado | faltan los pesos de los corredores que saldrían del intervalo |

## Protocolo de cobertura

El panel guardado es el de la fase 5: 5 comunas y 137 filas con objetivo. Las fases 1 a 4 (3/21 n=84, 14/21 n=392, 12/21 n=336) quedaron en los informes; sus pesos ya no están en `corredores_comuna_pesos.csv`, así que no se recalculan.

## Índices

idx_riesgo_clima del export es constante (0.5). No se trata como medición y no entra al panel.
idx_riesgo_clima recalculado unido en 45 filas comuna-año. El resto queda NaN.
Sin índices de tesis para los años 2025. El export cubre 2022-2024. Esas filas quedan NaN; no se rellenan.

