# Cruce descriptivo IVC (tesis) × congestión (panel congelado)

Tabla: `reports/tables/cruce_ivc_congestion.csv`. IVC copiado a `data/external/` (no se tocó el pipeline). Las 5 comunas son códigos 8, 10, 11, 14 y 16 (`corredores_comuna_pesos.csv`); crosswalk 1–16 = `id_territorio`. `y_p85_mean` = media de `y_p85_congestion` en las 137 filas etiquetadas (`dataset_modelo.parquet`). Rank 1 = valor más alto. `shap_abs_mean` es la media de `|SHAP|` de las 20 predictoras por comuna (`shap_por_comuna.csv`): el target no tiene SHAP propio.

Spearman (rangos / valores, n=5, empate Belén=Laureles en y): **ρ = 0.56** (p = 0.32; solo descriptivo, n no da para inferencia). El signo es el esperado (mayor IVC ↔ mayor congestión), pero el nulo no se rechaza y el empareje es débil.

Atípicos: **El Poblado** (14) es 3.º en congestión (1.35) y **último** en IVC (0.20): el y lo pone Avenida Regional, no la vulnerabilidad de la tesis. **Villa Hermosa** (8) tiene el IVC más alto (0.43) y no la congestión más alta (esa es Candelaria, 1.59). **Belén y Laureles** comparten el mismo y (1.24; solo Avenida 33; 27 meses, sin nov-2025) y se ranquean 4.5.
