# Modelo_ultima_milla

Código y datos procesados de la pasantía doctoral de Gabriel Jaime Rivera León: auditoría espacial de tiempos de viaje abiertos y modelado de la congestión por comuna en Medellín.

## Contenido

- `src/`: ETL, auditoría espacial, construcción de variables, validación y figuras.
- `scripts/reproducir_resultados.py`: regenera las cifras comparables del artículo.
- `data/external/`: límites de comunas, export del IVC de la tesis y conteos PRISMA.
- `data/interim/` y `data/processed/`: paneles ya depurados que usa el modelo (no incluyen los registros crudos).
- `config/prisma_conteos.json`: conteos de la figura PRISMA.
- `cities/`: perfil de Medellín (con datos) y plantillas para otras siete ciudades, sin cifras de Medellín.
- `reports/`: informes de las fases, tablas y figuras ya generadas.
- `tests/`: pruebas unitarias del pipeline.

## Instalación

Python 3.10 o superior. Las versiones de las librerías están fijadas en `pyproject.toml`.

```bash
python -m pip install -e .
pytest -q
python scripts/reproducir_resultados.py
```

`RAW_DATA_DIR` solo hace falta para rehacer el ETL desde los Excel originales. Sin esa variable, las pruebas que la necesitan se omiten y el resto usa los archivos de `data/`. No incluya un archivo `.env` en esta carpeta; si lo necesita, copie `.env.example` y apunte a la carpeta local de los registros crudos (solo lectura).

## Correspondencia con el artículo

| Salida del artículo | Cómo se obtiene |
|---|---|
| Fase 5: 5 comunas, n = 137 | `data/processed/dataset_modelo.parquet` y el script de reproducción |
| Tabla 7 (partición original de cinco grupos) | `reports/tables/metricas_modelo.csv` |
| Tabla 8 (validación sin fuga, MAE, LightGBM e índices del IVC) | `python scripts/reproducir_resultados.py` → `results/tablas/tabla8_*.csv` |
| SHAP (Tabla 9 y orden de variables) | el mismo script → `results/tablas/shap_top.csv` |
| I de Moran del panel de 5 comunas y de la fase 2 | el mismo script; la fase 2 se lee de `data/processed/esda_log.csv` |
| Spearman (Tabla 10) | el mismo script; redondea la congestión para conservar el empate de Belén y Laureles Estadio (ρ = 0,56; p = 0,32) |
| Figura PRISMA | `python -m src.figures.prisma_manuscrito` (conteos en `config/prisma_conteos.json`) |
| Mapa de corredores (Figura 3) | `python -m src.figures.mapa_corredores_manuscrito` |
| Resumen de todas las cifras | `results/RESULTADOS_REPRODUCIBLES.md` |

La búsqueda de hiperparámetros usa 58 combinaciones (40 aleatorias más la cobertura forzada de cada eje), semilla 42 y parada temprana de 30 rondas. En la evaluación principal (Tabla 8) esa búsqueda se hace sobre la partición sin fuga (Belén y Laureles Estadio en el mismo pliegue) y el rezago espacial se recalcula dentro de cada pliegue.

## Procedencia de los datos

- Tiempos de viaje, aforo LPR, siniestralidad y geometría SIGMOV: Secretaría de Movilidad de Medellín, Observatorio de Movilidad de Medellín (OMM) y Centro Integrado de Tráfico y Transporte (CITRA), obtenidos por derecho de petición.
- Precipitación: estaciones del Sistema de Alerta Temprana de Medellín y el Valle de Aburrá (SIATA), del Área Metropolitana del Valle de Aburrá (AMVA).
- IVC y subíndices de hábitat, tejido social y pobreza: export de la tesis doctoral del autor (`data/external/indices_comunas_export_pasantia.csv`), años 2022–2024. El año 2025 del panel de movilidad queda vacío. El índice de riesgo climático del export es constante (0,5) y no se usa como medición; el análisis complementario emplea el índice recalculado a partir de las estaciones (`data/processed/idx_riesgo_clima_recalculado.parquet`).
- Límites administrativos: capa oficial de la Alcaldía de Medellín (VC_Limite_Politico_Admtivo), copia en `data/external/comunas_medellin.geojson`.

Esta carpeta no incluye los registros crudos ni credenciales.

## Límites de la reproducción

El script no regenera el análisis de sensibilidad de la Tabla 6 (R² de −0,213 y −0,438) ni las fases 1 a 4 del protocolo (3, 14 y 12 comunas). Faltan los pesos corredor–comuna de esos escenarios y los Excel originales. Esos valores se conservan en `reports/` y en el artículo, con la advertencia de que proceden de una versión inicial del pipeline y son comparables con la Tabla 7, no con la Tabla 8.
