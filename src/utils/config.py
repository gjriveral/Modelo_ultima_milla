"""Rutas del proyecto. Los datos crudos no viven en el repositorio."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
LARGE_FILE_BYTES = 50 * 1024 * 1024

load_dotenv(REPO_ROOT / ".env")

_raw = os.environ.get("RAW_DATA_DIR", "").strip()
RAW_DATA_DIR = Path(_raw).expanduser().resolve() if _raw else None
INTERIM_DIR = REPO_ROOT / "data" / "interim"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
FIGURES_DIR = REPO_ROOT / "reports" / "figures"
TABLES_DIR = REPO_ROOT / "reports" / "tables"
EXTERNAL_DIR = REPO_ROOT / "data" / "external"

FALTA_RAW = (
    "Falta RAW_DATA_DIR. Los registros crudos de la Secretaría de Movilidad "
    "no están en este repositorio. Define la variable de entorno RAW_DATA_DIR "
    "con la ruta de esa carpeta (solo lectura). No se incluye un archivo .env."
)


def require_raw_data_dir() -> Path:
    """Valida que el directorio de crudos exista. No crea ni modifica nada dentro."""
    if RAW_DATA_DIR is None:
        raise FileNotFoundError(FALTA_RAW)
    if not RAW_DATA_DIR.exists():
        raise FileNotFoundError(f"RAW_DATA_DIR no existe: {RAW_DATA_DIR}")
    if not RAW_DATA_DIR.is_dir():
        raise NotADirectoryError(f"RAW_DATA_DIR no es un directorio: {RAW_DATA_DIR}")
    return RAW_DATA_DIR


def assert_not_raw_output(path: Path) -> Path:
    """Impide escribir bajo RAW_DATA_DIR."""
    target = path.expanduser().resolve()
    if RAW_DATA_DIR is None:
        return target
    try:
        target.relative_to(RAW_DATA_DIR)
    except ValueError:
        return target
    raise PermissionError(
        f"Prohibido escribir o copiar bajo RAW_DATA_DIR ({RAW_DATA_DIR}): {target}"
    )