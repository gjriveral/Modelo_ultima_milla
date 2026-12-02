"""Una plantilla no muestra cifras de los resultados de Medellín."""

from __future__ import annotations

import csv
import json
import re
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from src.cities.perfil import listar

REPO = Path(__file__).resolve().parents[1]
DIST = REPO / "web" / "dist"
TABLES = (
    REPO / "reports" / "tables" / "metricas_modelo.csv",
    REPO / "reports" / "tables" / "corredores_finales_resumen.csv",
    REPO / "reports" / "tables" / "shap_por_comuna.csv",
    REPO / "reports" / "tables" / "cruce_ivc_congestion.csv",
)
NAME_COLUMNS = {
    "modelo",
    "esquema_cv",
    "groupkfold_modo",
    "comuna",
    "comuna_nombre",
    "corredor_canonico",
    "variable",
    "fuente_geometria",
}
SECTIONS = ("resumen", "protocolo", "panel", "desempeno", "variables", "ivc", "limitaciones")
BADGE = "Plantilla — sin datos cargados para esta ciudad"
TEMPLATES = ("bogota", "cali", "barranquilla", "bucaramanga", "manizales", "cartagena", "pereira")
STRUCTURAL_INTEGERS = {1, 2, 3, 4, 5, 6, 7}
METHOD_DECIMALS = {0.05, 0.5, 2.0}
METHOD_INTEGERS = {20}
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def test_solo_medellin_esta_configurado():
    perfiles = listar()
    assert len(perfiles) == 8
    configurados = [perfil.id for perfil in perfiles if perfil.estado_perfil == "configurado con datos reales"]
    plantillas = [perfil.id for perfil in perfiles if perfil.estado_perfil == "plantilla sin datos"]
    assert configurados == ["medellin"]
    assert set(plantillas) == set(TEMPLATES)


def test_plantillas_no_muestran_cifras_de_medellin():
    payload = _render_estatico()
    assert payload["external"] == []
    for section, report in payload["medellin"].items():
        assert report["hasNeedle"] is True, section
        assert report["plantilla"] is False, section

    names = _nombres_resultado()
    csv_integers = _enteros_csv()
    for city in TEMPLATES:
        permitidos = _enteros_del_perfil(city) | STRUCTURAL_INTEGERS | METHOD_INTEGERS
        for section in SECTIONS:
            shown = payload["cities"][city][section]
            assert shown["badges"] == [BADGE], f"{city}/{section}"
            assert BADGE in shown["text"]
            _assert_sin_cifras(city, section, shown["text"], permitidos, csv_integers, names)


def _assert_sin_cifras(city, section, text, permitidos, csv_integers, names):
    where = f"{city}/{section}"
    for token in NUMBER.findall(text):
        if "," in token:
            raise AssertionError(f"{where} muestra un decimal no previsto: {token}")
        if "." in token:
            fractional = token.split(".", 1)[1]
            value = float(token)
            if len(fractional) >= 3 or value not in METHOD_DECIMALS:
                raise AssertionError(f"{where} muestra la cifra {token}")
            continue
        value = int(token)
        if value in csv_integers and value not in permitidos:
            raise AssertionError(f"{where} muestra el entero {value}, que está en los resultados de Medellín")
    folded = text.casefold()
    for name in names:
        if name.casefold() in folded:
            raise AssertionError(f"{where} muestra el identificador de Medellín «{name}»")


def _enteros_del_perfil(city: str) -> set[int]:
    raw = (REPO / "cities" / f"{city}.config.json").read_text(encoding="utf-8")
    return {int(token) for token in re.findall(r"\d+", raw)}


def _enteros_csv() -> set[int]:
    found: set[int] = set()
    for path in TABLES:
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                for cell in row.values():
                    if cell is None or cell == "":
                        continue
                    try:
                        value = float(cell)
                    except ValueError:
                        continue
                    if value.is_integer():
                        found.add(int(value))
    return found


def _nombres_resultado() -> set[str]:
    found: set[str] = set()
    for path in TABLES:
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                for column, cell in row.items():
                    if column not in NAME_COLUMNS or not cell:
                        continue
                    name = cell.strip()
                    if len(name) >= 4 and not _es_numero(name):
                        found.add(name)
    return found


def _es_numero(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


def _render_estatico() -> dict:
    if not (DIST / "index.html").is_file():
        pytest.skip("Falta web/dist; esta carpeta no incluye la interfaz de presentación.")

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(DIST), **kwargs)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        completed = subprocess.run(
            ["node", "scripts/dump-secciones.mjs", url],
            cwd=REPO / "web",
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    finally:
        server.shutdown()
    if completed.returncode != 0:
        pytest.fail(completed.stderr or completed.stdout)
    return json.loads(completed.stdout)
