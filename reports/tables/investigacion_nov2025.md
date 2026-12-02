# Investigación: anomalía de noviembre 2025

Fecha: 2026-09-22. **No se excluyó ni se modificó ningún dato.** Este archivo solo reúne evidencia.

---

## 1. Qué salta, dónde y cuándo

### 1.1 Target comunal `y_p85_congestion`

El salto es **todo el mes calendario de noviembre 2025**, no un subconjunto de días: el y comunal es un agregado mensual, y el microdato de TV tiene índice elevado **los 30 días** (2025-11-01 a 2025-11-30). Diciembre 2025 vuelve al rango histórico.

| periodo | n comunas | mediana y | p85 y | máximo y | n comunas con y>10 |
|---|---:|---:|---:|---:|---:|
| 2025-10 | 12 | 1.40 | 1.48 | 1.67 | 0 |
| **2025-11** | 12 | **57.07** | **80.75** | **122.03** | **10** |
| 2025-12 | 12 | 1.57 | 1.75 | 1.80 | 0 |

Las 12 comunas con y (fase 3, sin Calle 54):

| comuna | código | y nov-2025 | ¿salto? |
|---|---:|---:|---|
| El Poblado | 14 | 122.03 | sí |
| Castilla | 5 | 107.65 | sí |
| Robledo | 7 | 66.27 | sí |
| Belén | 16 | 63.17 | sí |
| Buenos Aires | 9 | 59.68 | sí |
| Santa Elena | 90 | 59.68 | sí |
| La América | 12 | 54.47 | sí |
| Guayabal | 15 | 50.11 | sí |
| Laureles Estadio | 11 | 33.92 | sí |
| La Candelaria | 10 | 11.29 | sí (menor) |
| Villa Hermosa | 8 | 4.82 | leve |
| Aranjuez | 4 | 1.70 | no |

### 1.2 Nivel corredor (no solo el agregado)

El salto **sí existe en `indice_congestion` corredor-sentido-mes**, no es un artefacto del promedio ponderado comunal. 30 de 54 series tienen p85_nov > 5; 41 tienen p85_nov > 3. Diciembre vuelve ~1.2–2.5.

Los más extremos (p85 nov / p85 oct):

| corredor | sentido | p85 oct | p85 nov | ratio |
|---|---|---:|---:|---:|
| Avenida Regional | SN | 1.43 | 342.95 | 240 |
| Autopista Sur | NS | 2.15 | 292.23 | 136 |
| Avenida 80 | NS | 1.33 | 168.56 | 127 |
| Carrera 64C | NS | 1.47 | 151.74 | 103 |
| Avenida El Poblado | NS | 1.38 | 67.42 | 49 |
| Avenida Oriental | SN | 1.46 | 26.72 | 18 |

Corredores de centro corto casi no saltan (Girardot 1.42→1.72; Carrera 51 Bolívar 1.30→1.55; Calle 58 Av Oriental norte 0.79→0.73).

### 1.3 Días exactos dentro de noviembre (microdato TV)

Archivo: `Datos/anexoTDV-.../2025/SIMM_PM_2.3.1_GRAL_INF11_Tiempos de viaje Entrega 11_01122025.xlsx`, hoja `Noviembre 2025`. Índice = TV segundos / TV típico, todas las filas válidas.

| fecha | n | mediana índice | p85 índice | máximo |
|---|---:|---:|---:|---:|
| 2025-11-01 | 912 | 4.00 | 40.3 | 340.5 |
| 2025-11-04 | 855 | 5.14 | 48.4 | 537.5 |
| 2025-11-12 | 855 | 5.15 | 54.4 | 895.5 |
| 2025-11-20 | 912 | 5.73 | 54.1 | 531.0 |
| 2025-11-30 | 912 | 3.59 | 40.5 | 399.0 |

Todos los días del 1 al 30 están en el mismo régimen (mediana diaria 3.4–6.0 frente a ~1.1 el resto de la serie). **No hay un día-evento.**

---

## 2. Causa inmediata en TV: el denominador, no el numerador

Comparación de **TV segundos** (viaje observado) vs **TV típico (seg)** en el xlsx, misma longitud de corredor:

| corredor | oct tip_med | nov tip_med | dic tip_med | oct tv_med | nov tv_med | dic tv_med | long km |
|---|---:|---:|---:|---:|---:|---:|---:|
| Avenida Regional | 410 | **2** | 413 | 404 | 430 | 442 | 6.6 |
| Autopista Sur | 530 | **4** | 543 | 760 | 769 | 776 | 6.5 |
| Avenida 80 | 784 | **8** | 797 | 943 | 910 | 930 | 5.1 |
| Avenida El Poblado | 617 | **13.5** | 625 | 637 | 624 | 675 | 3.8 |
| Avenida Oriental | 394 | **25.5** | 388 | 448 | 461 | 483 | 1.6 |
| Av Oriental Calzada este | 334 | 137 | 327 | 411 | 393 | 430 | 1.4 |
| Calle 48 - Pichincha | 164 | 132 | 165 | 129 | 152 | 218 | 0.3–0.4 |
| Girardot | 109 | 115 | 105 | 114 | 117 | 133 | 0.35 |

El tiempo de viaje observado de noviembre es el de siempre. El TV típico de los ejes largos se desplomó dos órdenes de magnitud (2 s para 6.6 km es físicamente imposible como tiempo típico) y en diciembre **se restauró**. El índice = TV / típico por eso explota solo en noviembre.

Hoja `Hoja1` de oct/nov/dic es un checklist de corredores (Intensidad/Velocidad/Tiempo de viaje = SI). **No hay nota metodológica.** Encabezados idénticos en los tres libros.

---

## 3. Relación con `otros_suma` / `share_otros` (aforo LPR)

**No coinciden en el mes.** El choque de aforo empieza en **mayo 2025** y sigue hasta abril 2026. El choque de y es **solo noviembre 2025**.

Totales ciudad (`aforo_clean.parquet`; TPD = suma de categorías en todas las filas):

| mes | autos | motos | buses | camiones | otros | share otros |
|---|---:|---:|---:|---:|---:|---:|
| 2025-04 | 68.2 M | 46.5 M | 3.8 M | 1.5 M | 3 238 | 0.0027 % |
| **2025-05** | **0** | **0** | **0** | 0.26 M | **29.2 M** | **99.1 %** |
| 2025-11 | 0 | 0 | 0 | 0.80 M | 87.4 M | 99.1 % |
| 2025-12 | 0 | 0 | 0 | 0.81 M | 92.0 M | 99.1 % |
| 2026-05 | 73.2 M | 56.7 M | 4.6 M | 1.9 M | 18.5 M | 11.9 % |
| 2026-06 | 77.3 M | 57.6 M | 4.7 M | 1.9 M | 21 | ~0 % |

Desde mayo 2025 el sistema deja de clasificar autos/motos/buses (quedan en 0) y vuelca el conteo en `Otros`. En mayo 2026 reaparece la clasificación; en junio 2026 `Otros` vuelve a residual. El archivo Excel es **un solo libro / una sola hoja** (`Aforo_lpr_medellin.xlsx`, `Aforo_mensual_ciudad`), 12 columnas fijas desde 2021. Noviembre 2025 **no cambia de esquema** respecto a octubre 2024 o abril 2025: mismos encabezados (`ID LPR / Nombre`, `Direccion`, `Año`, `Mes`, `TPD (count total mensual)`, `Autos`, `Motos`, `Buses`, `Camiones`, `Otros`, `Dias validos del mes`, `Location`). No hay hoja de notas ni comentario de cambio metodológico. La diferencia es de **valores**, no de columnas.

Mayo 2025 además tiene `dias_validos` mediano = 11 (el resto de 2025 ≈ 30): mes de arranque del fallo de clasificación.

---

## 4. Fuentes públicas (eventos Medellín, noviembre 2025)

Búsqueda web, 2026-09-22. Nada describe un mes entero de congestión 10–200× ni un cambio del TV típico SIMM.

1. **Cierres de fin de semana por eventos culturales** (14–16 y 28–30 nov), puntuales y barriales: Festival del Porro (San Javier), Festival 13 de Noviembre, Parques Iluminados (San Antonio de Prado), Altavista, La América, Candelaria Food Fest en La Playa. [Alcaldía, 14 nov 2025](https://www.medellin.gov.co/es/sala-de-prensa/noticias/cierres-viales-por-eventos-culturales-este-fin-de-semana-en-medellin/) y [Alcaldía, cierres de fin de semana](https://www.medellin.gov.co/es/sala-de-prensa/noticias/estos-son-los-cierres-viales-programados-para-este-fin-de-semana-en-medellin/). No cubren el 1–30 ni los ejes que más saltan (Regional, Autopista Sur, Av. 80).
2. **Cierre Las Areneras / Paso Nivel (Amagá, vía 4G Pacífico 1)** anunciado para el 24 de noviembre y **aplazado al 13 de enero de 2026**. [El Tiempo](https://www.eltiempo.com/colombia/medellin/antioquia-posponen-cierre-vial-por-un-ano-en-sector-las-areneras-sera-en-3510870); [ABC Economía, 24 nov 2025](https://abceconomia.co/2025/11/24/covipacifico-reprograma-cierre-en-paso-nivel-en-amaga/). Fuera del perímetro urbano de las 12 comunas con y.
3. **Señalización y semáforos en Laureles** (8 nov 2025): 97 cruces, Nutibara, San Juan. [Alcaldía](https://www.medellin.gov.co/es/sala-de-prensa/noticias/mas-seguridad-vial-en-laureles-gracias-a-mejoras-en-la-senalizacion-y-en-los-cruces-semaforicos/). No explica un TV típico de 2 s en Regional.
4. No se encontró comunicado de Secretaría de Movilidad / SIMM / ESU sobre recálculo de “TV Típico (seg)” en noviembre 2025 ni sobre reclasificación LPR de `Otros` en mayo 2025.

---

## 5. Lectura (después de la evidencia)

**(b) cambio metodológico o de calidad de dato en la fuente**, con dos fallos distintos y desfasados:

- **Y / TV noviembre 2025:** el numerador (TV segundos) es estable; el denominador (TV típico) se corrompe un mes y se corrige en diciembre. Eso no es un evento de tráfico de 30 días. Lectura: error de carga o de recálculo del típico en la entrega `Entrega 11_01122025`.
- **Aforo `otros` mayo 2025–abril 2026:** autos/motos/buses = 0 y TPD ≈ Otros. Mismo Excel, mismas columnas. Lectura: el clasificador LPR dejó de desagregar por tipo durante un año. Independiente del salto de y.

**(a) evento real** no sostiene el patrón: no hay pico de un día, el TV observado no sube, y los cierres públicos son locales de fin de semana.

**(c) inconcluso** solo en el detalle de *por qué* el típico de noviembre salió en 2–25 s (no hay nota en el xlsx ni comunicado). El mecanismo del índice sí está cerrado: es el denominador.

Tratamiento: **pendiente**. No se filtró noviembre 2025.
