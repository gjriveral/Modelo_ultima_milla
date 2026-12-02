# Mapa de los 5 corredores finales

Fecha: 2026-09-22. El pipeline y el modelo **no se tocaron**. El mapa lee el estado congelado de fase 5/6. Script: `src/spatial/mapa_corredores_finales.py`. Figura: `reports/figures/mapa_corredores_finales.png` (220 dpi, 2178 × 2139 px).

---

## Capa de comunas

No se descargó una capa nueva: ya estaba en el árbol de crudos que usa `src/spatial/join.py`.

| campo | valor | evidencia |
|---|---|---|
| ruta | `${RAW_DATA_DIR}/Datos/comunas_medellin.geojson` | `resolve_comunas_path()` |
| n polígonos | **21** (comunas 1–16 y corregimientos 50, 60, 70, 80, 90) | `load_comunas`; códigos `1…16, 50, 60, 70, 80, 90` |
| CRS nativo | **EPSG:4326** | `gpd.read_file(...).crs` |
| columnas | `nombre`, `Comuna`, `Unidad_Territorial`, `codigo`, `identificacion`, `fuente`, `geometry` | GeoJSON |
| `fuente` (atributo) | Alcaldía de Medellín — **VC_Limite_Politico_Admtivo** | mismo valor en las 21 filas |
| fecha del archivo en disco | **2026-09-10** (mtime UTC) | `Path.stat().st_mtime`; es la fecha de la copia local, no una fecha de publicación del geoportal |
| tamaño | 6 459 355 bytes | `st_size` |

La capa es la división político-administrativa de Medellín (Geomedellín / Alcaldía), la misma que el join espacial y el LISA. No se copió al repo.

CRS de **dibujo**: EPSG:3116 (MAGNA-SIRGAS / Colombia Bogotá), el mismo que `src/spatial/esda.py`. Las comunas ya venían en 4326 (no había que bajarlas de 9377). SIGMOV nativo es EPSG:9377 (`data/interim/fuente_geometria_corredores.txt`). Se reproyectó a 3116 para que la barra de escala esté en kilómetros; un mapa en 4326 dejaría la escala en grados.

---

## Geometría de los 5 corredores

Misma receta que `pesos_corredor.build_pesos`: nombres de `data/interim/corredores_match_geometria.csv` × segmentos de `data/interim/geomedellin_segmento_vial_matched.geojson`, disueltos con `dissolve_segments`. No se re-matcheó ni se recortó al tramo TDV.

| eje | nombres SIGMOV | n segmentos | km dibujados | km en `corredores_finales_resumen.csv` `length_km_total` | Δ km |
|---|---|---:|---:|---:|---:|
| Avenida 33 | Av. 33; Av. 33 >Occidente; Av. 33 >Oriente; Avenida 33 | 72 | 8.891315 | 8.891315 | 0 |
| Avenida Ferrocarril | Av. del Ferrocarril >(N); Av. del Ferrocarril >(S); Avenida Ferrocarril | 42 | 3.936175 | 3.936175 | 0 |
| Avenida Regional | Regional Oriental | 33 | 12.974076 | 12.974076 | 0 |
| Carrera 43 - Girardot | Carrera 43 / Girardot; Girardot | 22 | 1.857406 | 1.857406 | ~10⁻¹⁶ |
| Carrera 45 - El Palo | Carrera 45 / El Palo | 33 | 2.558087 | 2.558087 | ~10⁻¹⁶ |

Criterio de coincidencia: `|length_km_dibujada − length_km_total| < 0.001` km (1 m). Las cinco filas pasan. Las comunas y `length_share` del resumen no se recalcularon; el mapa solo las usa para resaltar polígonos 8, 10, 11, 14 y 16.

Carrera 43 - Girardot incluye el nombre SIGMOV `Girardot` (el stub de 0.079 km que se excluyó como eje aparte). Eso es el match congelado de fase 5, no un recálculo: `length_km_total` = 1.857 km coincide.

Avenida Regional es solo `Regional Oriental` (12.974 km). La línea sale del polígono de El Poblado hacia el sur: es la avenida SIGMOV completa, no el tramo TDV Tugo↔San Juan (6.6 km). El mapa muestra esa geometría a propósito.

---

## Qué muestra la figura

- 16 comunas / corregimientos fuera del panel: gris `#F2F2F2`.
- 5 comunas del panel (Villa Hermosa, La Candelaria, Laureles Estadio, El Poblado, Belén): azul `#9ECAE1` (ColorBrewer; el contraste no depende de rojo/verde).
- 5 ejes en paleta Okabe–Ito (azul, naranja, cielo, rosa, índigo).
- Norte, escala 5 km (mapa) y 2 km (recuadro). El recuadro agranda el centro-sur porque Ferrocarril (3.94 km), Girardot (1.86 km) y El Palo (2.56 km) se leen como segmentos cortos a escala de ciudad: eso es el caso ilustrativo.

No se escribió nada en `corredores_comuna_pesos.csv`, el parquet ni el joblib.
