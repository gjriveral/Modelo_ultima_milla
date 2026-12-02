"""Lectura de archivos grandes sin cargar todo en memoria sin justificacion."""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from src.utils.config import LARGE_FILE_BYTES, RAW_DATA_DIR


def _ensure_under_raw_or_repo(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        raise FileNotFoundError(resolved)
    return resolved


def read_excel_lazy(path: Path | str, *, data_only: bool = True):
    """Abre un Excel en read_only=True. Usar siempre si el archivo supera 50 MB."""
    resolved = _ensure_under_raw_or_repo(Path(path))
    return load_workbook(resolved, read_only=True, data_only=data_only)


def read_csv_chunks(path: Path | str, *, chunksize: int = 100_000, **kwargs):
    """Itera un CSV por chunks. Usar siempre si el archivo supera 50 MB."""
    import pandas as pd

    resolved = _ensure_under_raw_or_repo(Path(path))
    return pd.read_csv(resolved, chunksize=chunksize, **kwargs)


def is_large_file(path: Path | str, *, threshold: int = LARGE_FILE_BYTES) -> bool:
    return Path(path).stat().st_size > threshold


def is_under_raw_data_dir(path: Path | str) -> bool:
    if RAW_DATA_DIR is None:
        return False
    resolved = Path(path).expanduser().resolve()
    try:
        resolved.relative_to(RAW_DATA_DIR)
        return True
    except ValueError:
        return False
