"""Perfil de ciudad. No calcula resultados y no inventa fuentes."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CITIES_DIR = REPO_ROOT / "cities"

TIPOS_UNIDAD = ("comuna", "localidad", "mixto")
ESTADOS = ("configurado con datos reales", "plantilla sin datos")
FUENTES = (
    "tiempo_viaje_o_velocidad",
    "geometria_vial_oficial",
    "aforo_vehicular",
    "siniestralidad_vial",
    "limites_administrativos",
    "vulnerabilidad_socioeconomica",
)


class PerfilSinDatos(RuntimeError):
    """La ciudad no tiene archivos propios. No se estiman resultados."""


@dataclass(frozen=True)
class Fuente:
    clave: str
    requerida: bool
    disponible: bool
    ruta: str | None
    esquema_esperado: str
    frecuencia_sugerida: str
    fuente_en_su_ciudad: str


@dataclass(frozen=True)
class PerfilCiudad:
    id: str
    nombre_ciudad: str
    tipo_unidad_administrativa: str
    numero_unidades: int | None
    nota_unidades: str
    transicion_activa: bool
    transicion_descripcion: str | None
    estado_perfil: str
    fuentes: dict[str, Fuente]

    @property
    def configurado(self) -> bool:
        return self.estado_perfil == "configurado con datos reales"

    def fuente(self, clave: str) -> Fuente:
        return self.fuentes[clave]


def _fuente(clave: str, raw: object) -> Fuente:
    if not isinstance(raw, dict):
        raise ValueError(f"{clave} no es un objeto")
    ruta = raw.get("ruta")
    if ruta is not None and not isinstance(ruta, str):
        raise ValueError(f"{clave}.ruta debe ser texto o null")
    return Fuente(
        clave=clave,
        requerida=bool(raw.get("requerida")),
        disponible=bool(raw.get("disponible")),
        ruta=ruta,
        esquema_esperado=str(raw.get("esquema_esperado") or ""),
        frecuencia_sugerida=str(raw.get("frecuencia_sugerida") or ""),
        fuente_en_su_ciudad=str(raw.get("fuente_en_su_ciudad") or ""),
    )


def cargar(ciudad: str) -> PerfilCiudad:
    path = CITIES_DIR / f"{ciudad}.config.json"
    if not path.is_file():
        raise FileNotFoundError(f"No hay perfil de ciudad en {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("id") != ciudad:
        raise ValueError(f"El id de {path.name} no coincide con el nombre del archivo")
    tipo = payload.get("tipo_unidad_administrativa")
    estado = payload.get("estado_perfil")
    if tipo not in TIPOS_UNIDAD:
        raise ValueError(f"tipo_unidad_administrativa inválido en {ciudad}")
    if estado not in ESTADOS:
        raise ValueError(f"estado_perfil inválido en {ciudad}")
    fuentes_raw = payload.get("fuentes")
    if not isinstance(fuentes_raw, dict) or set(fuentes_raw) != set(FUENTES):
        raise ValueError(f"{ciudad} debe declarar exactamente las fuentes {FUENTES}")
    transicion = payload.get("estado_transicion") or {}
    numero = payload.get("numero_unidades")
    if numero is not None and not isinstance(numero, int):
        raise ValueError(f"numero_unidades de {ciudad} debe ser entero o null")
    perfil = PerfilCiudad(
        id=ciudad,
        nombre_ciudad=str(payload["nombre_ciudad"]),
        tipo_unidad_administrativa=tipo,
        numero_unidades=numero,
        nota_unidades=str(payload.get("nota_unidades") or ""),
        transicion_activa=bool(transicion.get("activo")),
        transicion_descripcion=transicion.get("descripcion"),
        estado_perfil=estado,
        fuentes={clave: _fuente(clave, fuentes_raw[clave]) for clave in FUENTES},
    )
    if not perfil.configurado:
        for fuente in perfil.fuentes.values():
            if fuente.disponible or fuente.ruta:
                raise ValueError(
                    f"{ciudad} es plantilla y no puede declarar una fuente disponible o una ruta"
                )
    return perfil


def listar() -> list[PerfilCiudad]:
    return [cargar(path.stem.removesuffix(".config")) for path in sorted(CITIES_DIR.glob("*.config.json"))]


def perfil_activo() -> PerfilCiudad:
    """Medellín si CITY_ID no está definido. No cambia los artefactos ya calculados."""
    return cargar(os.environ.get("CITY_ID", "medellin").strip() or "medellin")


def columnas_unidad(perfil: PerfilCiudad) -> dict[str, str]:
    """Nombres de columna que usaría una corrida nueva.

    Medellín conserva comuna, comuna_codigo y comuna_tipo: esos nombres ya
    están en los parquet y CSV congelados. Otra ciudad no escribe columnas
    hasta tener datos propios.
    """
    if perfil.id == "medellin":
        return {"nombre": "comuna", "codigo": "comuna_codigo", "tipo": "comuna_tipo"}
    if perfil.tipo_unidad_administrativa == "localidad":
        base = "localidad"
    elif perfil.tipo_unidad_administrativa == "mixto":
        base = "unidad"
    else:
        base = "comuna"
    return {"nombre": base, "codigo": f"{base}_codigo", "tipo": f"{base}_tipo"}
