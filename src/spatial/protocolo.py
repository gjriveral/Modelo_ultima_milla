"""Cinco fases de auditoría espacial, leídas desde el perfil de ciudad.

La aritmética no cambia: razón de longitud en [0.5, 2.0], length_share mínimo
0.05 y TV típico inválido bajo el 20 % de la referencia. Esos umbrales siguen
viviendo en los módulos que ya los aplican. Este módulo les pasa la unidad
administrativa y las rutas del perfil, y se niega a correr una ciudad sin datos.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.cities.perfil import PerfilCiudad, PerfilSinDatos, cargar, columnas_unidad

# Mismos umbrales que auditar_longitudes.RATIO_*, pesos_corredor.MIN_SHARE
# y limpiar_calidad.TIPICO_FRAC. Se leen de esos módulos al armar el plan
# para no mantener una segunda copia.
FASES = (
    (
        "1",
        "Asignación binaria",
        "Un corredor se asigna a una sola unidad administrativa. Sirve de contraste: el vínculo de un bit subcuenta la cobertura.",
        ("tiempo_viaje_o_velocidad", "limites_administrativos"),
    ),
    (
        "2",
        "Pesos por longitud",
        "El valor de la unidad es el promedio ponderado por length_share sobre la geometría vial oficial. Se descarta el tramo con length_share menor que el mínimo declarado.",
        ("tiempo_viaje_o_velocidad", "geometria_vial_oficial", "limites_administrativos"),
    ),
    (
        "3",
        "Exclusiones de tramo",
        "El nombre de la vía en la capa oficial entrega el eje completo, no el tramo que mide el sensor. Si no hay recorte dentro del umbral de longitud, el eje sale del panel. La serie de tiempo no se borra.",
        ("geometria_vial_oficial", "tiempo_viaje_o_velocidad"),
    ),
    (
        "4",
        "Validación de longitud",
        "Entra al panel solo si la longitud declarada del corredor dividida por la longitud matcheada cae en el intervalo declarado. Fuera de ese intervalo la geometría no es confiable. Sin ambas longitudes, la marca es sin comparación.",
        ("tiempo_viaje_o_velocidad", "geometria_vial_oficial"),
    ),
    (
        "5",
        "Anomalías de calidad",
        "Si el tiempo de viaje típico del mes cae bajo la fracción declarada de la mediana de los demás meses, el índice de ese mes queda vacío. No se reemplaza por cero.",
        ("tiempo_viaje_o_velocidad",),
    ),
)


def umbrales() -> dict[str, float]:
    from src.etl.limpiar_calidad import TIPICO_FRAC
    from src.spatial.auditar_longitudes import RATIO_HI, RATIO_LO
    from src.spatial.pesos_corredor import MIN_SHARE

    return {
        "razon_longitud_min": float(RATIO_LO),
        "razon_longitud_max": float(RATIO_HI),
        "length_share_min": float(MIN_SHARE),
        "fraccion_tv_tipico": float(TIPICO_FRAC),
    }


def exigir_datos(perfil: PerfilCiudad) -> None:
    if perfil.configurado:
        return
    faltantes = [
        fuente.clave
        for fuente in perfil.fuentes.values()
        if fuente.requerida and not fuente.disponible
    ]
    raise PerfilSinDatos(
        f"{perfil.nombre_ciudad} está en estado «{perfil.estado_perfil}». "
        "No se calculan ni se copian resultados de otra ciudad. "
        f"Fuentes requeridas sin archivo: {', '.join(faltantes)}. "
        "Complete cities/"
        f"{perfil.id}.config.json con las rutas propias y la guía docs/guia_implementacion_ciudades.md."
    )


def plan(ciudad: str) -> str:
    """Describe las cinco fases con los parámetros del perfil. No escribe archivos."""
    perfil = cargar(ciudad)
    exigir_datos(perfil)
    limites = umbrales()
    columnas = columnas_unidad(perfil)
    lineas = [
        f"Ciudad: {perfil.nombre_ciudad}",
        f"Unidad: {perfil.tipo_unidad_administrativa}",
        f"Columnas de una corrida de este perfil: {columnas['nombre']}, {columnas['codigo']}, {columnas['tipo']}",
        f"Unidades declaradas: {perfil.numero_unidades if perfil.numero_unidades is not None else 'sin total único'}",
        perfil.nota_unidades,
        (
            f"Umbral de longitud: [{limites['razon_longitud_min']}, {limites['razon_longitud_max']}]. "
            f"length_share mínimo: {limites['length_share_min']}. "
            f"Fracción de TV típico: {limites['fraccion_tv_tipico']}."
        ),
    ]
    for fuente in perfil.fuentes.values():
        marca = "opcional" if not fuente.requerida else "requerida"
        lineas.append(f"Fuente {fuente.clave} ({marca}): {fuente.ruta}")
    lineas.append("Fases, en el mismo orden. La aritmética no depende de la ciudad:")
    for numero, titulo, detalle, claves in FASES:
        rutas = ", ".join(perfil.fuente(clave).ruta or "sin ruta" for clave in claves)
        lineas.append(f"Fase {numero}. {titulo}. {detalle} Rutas: {rutas}.")
    return "\n".join(lineas)


def ejecutar(ciudad: str, correr: bool = False) -> str:
    """Arma el plan. Con correr=True, solo Medellín delega en los módulos ya escritos.

    Esos módulos reescriben interim y processed. Una plantilla no llega aquí.
    Otra ciudad, aunque alguien marque el perfil como configurado, tampoco:
    las funciones de fase siguen siendo la implementación de Medellín.
    """
    texto = plan(ciudad)
    perfil = cargar(ciudad)
    if perfil.id != "medellin":
        raise PerfilSinDatos(
            f"{perfil.nombre_ciudad} no tiene una implementación de las cinco fases. "
            "Cargar archivos en el perfil no autoriza a reutilizar el cálculo de Medellín."
        )
    if not correr:
        return texto + "\nSin --ejecutar no se reescriben los artefactos de Medellín."
    from src.spatial.auditar_longitudes import run as auditar
    from src.spatial.pesos_corredor import run as pesos

    pesos(refresh=False)
    auditar()
    return texto + "\nFases de geometría delegadas a los módulos de Medellín."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Protocolo de auditoría espacial por perfil de ciudad")
    parser.add_argument("--ciudad", default="medellin")
    parser.add_argument(
        "--ejecutar",
        action="store_true",
        help="Solo Medellín. Reescribe productos intermedios de geometría. No usar sobre una plantilla.",
    )
    args = parser.parse_args(argv)
    try:
        print(ejecutar(args.ciudad, correr=args.ejecutar))
    except PerfilSinDatos as exc:
        print(exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
