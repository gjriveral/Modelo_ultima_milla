# Nota de exportación IVC (tesis → pasantía)

Fuente (solo lectura, no se regeneró): el archivo canónico `indices_comunas.csv` del pipeline de la tesis (`ml/02_vulnerability_indices.py`). Fecha del canónico: 2026-08-25 20:56:09 UTC (posterior a la corrección de corpus 33→21 documentada el 2026-08-15/16). 21 nombres, 18 años (2007–2024), 378 filas; sin aliases ortográficos. Export: `indices_comunas_export_pasantia.csv` (21 unidades × 2022–2024 = 63 filas, 0 NaN).

**(a) Identificador.** El CSV de tesis **no trae código DANE**: solo el nombre oficial en `Comuna` (p. ej. `Belén`, `La América`, `Corregimiento de San Cristóbal`). `id_territorio` (1–21) se añadió desde `config.yaml` → `territorios.id` (1–16 comunas urbanas; 17–21 corregimientos). No es DIVIPOLA. El estudio de movilidad usa 1–16 y **50/60/70/80/90** para Palmitas / San Cristóbal / Altavista / San Antonio de Prado / Santa Elena, y nombres sin prefijo «Corregimiento de» ni tildes (`Belen`, `La America`). Cruzar por `id_territorio` 1–16 = mismo código; corregimientos 17→50, 18→60, 19→70, 20→80, 21→90. O por nombre plegado (NFKD, minúsculas, sin «corregimiento de»).

**(b) `idx_riesgo_clima`.** Constante **0.5** en las 63 filas exportadas (y en las 378 del canónico): `nunique=1`, desv. = 0. Placeholder de `02_vulnerability_indices.py` («until SIATA data available»), tesis §3.2.4.

**(c) Faltantes 2022–2024.** Ninguno: los 6 subíndices y `ivc` están completos para las 21 unidades. (Antes de 2013 el IVC sí tiene huecos en el canónico; no se exportaron.)
