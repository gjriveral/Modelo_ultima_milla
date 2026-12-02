"""ETL de aforo LPR mensual (ciudad).

Verificacion de esquema (Aforo_lpr_medellin.xlsx, 1.14 MB):

- Una sola hoja: Aforo_mensual_ciudad, 12 columnas, 16772 filas, sin vacias.
- Encabezados reales coinciden con lo esperado; 'Ano' viene como 'Año'.
- Location es 'lon,lat' (ej. '-75.5603171,6.237937'). Excel a veces pierde
  el punto y deja '-75578.0,6194.0'; se reescala a grados. 1113 filas
  traen 'SIN DATO': se conservan con lon/lat nulos y location_valida=False.
- Dias validos del mes va de 1 a 35. Los < 20 se marcan, no se descartan.
- TPD coincide con Autos+Motos+Buses+Camiones+Otros en todas las filas.

Salidas (nunca bajo RAW_DATA_DIR):
  data/interim/aforo_clean.parquet
  data/interim/aforo_log.csv
"""

from __future__ import annotations

import math
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.utils.config import INTERIM_DIR, assert_not_raw_output, require_raw_data_dir
from src.utils.etl_log import write_log
from src.utils.io import read_excel_lazy

AFORO_REL = Path("Datos") / "Aforo_lpr_medellin.xlsx"
SHEET_NAME = "Aforo_mensual_ciudad"
OUT_PARQUET = INTERIM_DIR / "aforo_clean.parquet"
OUT_LOG = INTERIM_DIR / "aforo_log.csv"
DIAS_VALIDOS_MIN = 20
EMPTY_STREAK_STOP = 2000
LOCATION_SIN_DATO = frozenset({"sin dato", "sindato", "n/a", "na", "s/d", "nd", "sin_dato"})
# Excel a veces elimina el punto decimal: -75578,6194 -> -75.578, 6.194
MEDELLIN_LON = (-76.5, -74.5)
MEDELLIN_LAT = (5.5, 7.0)

OUTPUT_SCHEMA = pa.schema(
    [
        ("id_lpr", pa.string()),
        ("direccion", pa.string()),
        ("anio", pa.int64()),
        ("mes", pa.int64()),
        ("tpd", pa.float64()),
        ("autos", pa.float64()),
        ("motos", pa.float64()),
        ("buses", pa.float64()),
        ("camiones", pa.float64()),
        ("otros", pa.float64()),
        ("dias_validos", pa.int64()),
        ("location", pa.string()),
        ("lon", pa.float64()),
        ("lat", pa.float64()),
        ("dias_validos_insuficientes", pa.bool_()),
        ("location_valida", pa.bool_()),
    ]
)

HEADER_ALIASES = {
    "id lpr / nombre": "id_lpr",
    "direccion": "direccion",
    "ano": "anio",
    "mes": "mes",
    "tpd (count total mensual)": "tpd",
    "autos": "autos",
    "motos": "motos",
    "buses": "buses",
    "camiones": "camiones",
    "otros": "otros",
    "dias validos del mes": "dias_validos",
    "location": "location",
}


def fold_header(name: object) -> str:
    if name is None:
        return ""
    text = unicodedata.normalize("NFKD", str(name).strip())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).lower()


def map_headers(header: tuple[object, ...]) -> dict[str, int]:
    mapped: dict[str, int] = {}
    for idx, raw in enumerate(header):
        alias = HEADER_ALIASES.get(fold_header(raw))
        if alias and alias not in mapped:
            mapped[alias] = idx
    return mapped


def classify_schema(mapped: dict[str, int]) -> str:
    required = {"id_lpr", "anio", "mes", "tpd", "autos", "motos", "buses", "camiones", "otros", "dias_validos", "location"}
    if required.issubset(mapped):
        return "aforo_mensual_ciudad"
    if "tpd" in mapped and "location" in mapped:
        return "aforo_parcial"
    return "hoja_no_aforo"


def _cell_empty(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def is_empty_row(row: tuple[object, ...]) -> bool:
    return all(_cell_empty(value) for value in row)


def _as_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    try:
        number = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _as_year(value: object) -> int | None:
    if isinstance(value, datetime):
        return value.year
    number = _as_float(value)
    if number is None:
        return None
    year = int(number)
    return year if 2000 <= year <= 2100 else None


def _as_month(value: object) -> int | None:
    if isinstance(value, datetime):
        return value.month
    number = _as_float(value)
    if number is None:
        return None
    month = int(number)
    return month if 1 <= month <= 12 else None


def _as_int(value: object) -> int | None:
    number = _as_float(value)
    if number is None:
        return None
    return int(number)


def _rescale_coord(value: float, bounds: tuple[float, float]) -> float | None:
    low, high = bounds
    for factor in (1, 10, 100, 1000, 10000):
        candidate = value / factor
        if low <= candidate <= high:
            return candidate
    return None


def parse_location(value: object) -> tuple[float | None, float | None, str | None]:
    """Separa 'lon,lat'. No descarta: el tercer valor es el motivo de marca."""
    if _cell_empty(value):
        return None, None, "marcado_location_invalida"
    text = str(value).strip()
    folded = fold_header(text).replace(" ", "")
    if folded in LOCATION_SIN_DATO or fold_header(text) == "sin dato":
        return None, None, "marcado_location_invalida"
    parts = [part.strip() for part in re.split(r"[,;]", text) if part.strip()]
    if len(parts) != 2:
        return None, None, "marcado_location_invalida"
    lon_raw = _as_float(parts[0])
    lat_raw = _as_float(parts[1])
    if lon_raw is None or lat_raw is None:
        return None, None, "marcado_location_invalida"
    lon = _rescale_coord(lon_raw, MEDELLIN_LON)
    lat = _rescale_coord(lat_raw, MEDELLIN_LAT)
    if lon is None and -180.0 <= lon_raw <= 180.0:
        lon = lon_raw
    if lat is None and -90.0 <= lat_raw <= 90.0:
        lat = lat_raw
    if lon is None or lat is None:
        return None, None, "marcado_location_invalida"
    return lon, lat, None


def classify_row(
    row: tuple[object, ...],
    mapped: dict[str, int],
) -> tuple[dict[str, object] | None, str | None, list[str]]:
    """Devuelve (registro, motivo_descarte, motivos_marca)."""
    if is_empty_row(row):
        return None, "fila_vacia", []

    def get(name: str) -> object:
        idx = mapped.get(name)
        return None if idx is None or idx >= len(row) else row[idx]

    anio = _as_year(get("anio"))
    mes = _as_month(get("mes"))
    if anio is None or mes is None:
        return None, "mes_o_anio_invalido", []

    tpd = _as_float(get("tpd"))
    if tpd is None:
        return None, "tpd_nulo", []
    if tpd < 0:
        return None, "tpd_negativo", []

    marks: list[str] = []
    dias_validos = _as_int(get("dias_validos"))
    dias_insuficientes = dias_validos is None or dias_validos < DIAS_VALIDOS_MIN
    if dias_insuficientes:
        marks.append("marcado_dias_validos_lt_20")

    location_raw = get("location")
    location_text = None if _cell_empty(location_raw) else str(location_raw).strip()
    lon, lat, loc_mark = parse_location(location_raw)
    if loc_mark:
        marks.append(loc_mark)

    id_raw = get("id_lpr")
    dir_raw = get("direccion")
    return {
        "id_lpr": None if _cell_empty(id_raw) else str(id_raw).strip(),
        "direccion": None if _cell_empty(dir_raw) else str(dir_raw).strip(),
        "anio": anio,
        "mes": mes,
        "tpd": tpd,
        "autos": _as_float(get("autos")),
        "motos": _as_float(get("motos")),
        "buses": _as_float(get("buses")),
        "camiones": _as_float(get("camiones")),
        "otros": _as_float(get("otros")),
        "dias_validos": dias_validos,
        "location": location_text,
        "lon": lon,
        "lat": lat,
        "dias_validos_insuficientes": bool(dias_insuficientes),
        "location_valida": loc_mark is None,
    }, None, marks


def aforo_path(raw_root: Path | None = None) -> Path:
    root = raw_root or require_raw_data_dir()
    path = root / AFORO_REL
    if not path.exists():
        raise FileNotFoundError(f"No existe el aforo LPR: {path}")
    return path


def verify_schema(path: Path) -> dict[str, object]:
    workbook = read_excel_lazy(path)
    try:
        if SHEET_NAME not in workbook.sheetnames:
            raise ValueError(
                f"No esta la hoja {SHEET_NAME!r}. Hojas: {workbook.sheetnames}"
            )
        header = next(workbook[SHEET_NAME].iter_rows(min_row=1, max_row=1, values_only=True), ())
        mapped = map_headers(header)
        schema = classify_schema(mapped)
        return {
            "archivo": path.name,
            "hoja": SHEET_NAME,
            "schema": schema,
            "columnas": [str(col) if col is not None else "" for col in header if col],
            "mb": round(path.stat().st_size / 1e6, 3),
        }
    finally:
        workbook.close()


def _iter_data_rows(sheet):
    streak = 0
    for row in sheet.iter_rows(min_row=2, values_only=True):
        if is_empty_row(row):
            streak += 1
            if streak >= EMPTY_STREAK_STOP:
                break
            yield row
            continue
        streak = 0
        yield row


def process_sheet(
    path: Path,
    sheet_name: str,
    header: tuple[object, ...],
    rows,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    mapped = map_headers(header)
    schema = classify_schema(mapped)
    reasons: Counter[str] = Counter()
    records: list[dict[str, object]] = []
    n_read = 0

    if schema == "hoja_no_aforo":
        return records, {
            "archivo": path.name,
            "hoja": sheet_name,
            "schema": schema,
            "filas_leidas": 0,
            "filas_validas": 0,
            "filas_descartadas": 0,
            "motivo": "hoja_no_aforo",
            "n_motivo": 1,
        }

    for row in rows:
        n_read += 1
        record, discard, marks = classify_row(row, mapped)
        if discard:
            reasons[discard] += 1
            continue
        assert record is not None
        for mark in marks:
            reasons[mark] += 1
        records.append(record)

    return records, {
        "archivo": path.name,
        "hoja": sheet_name,
        "schema": schema,
        "filas_leidas": n_read,
        "filas_validas": len(records),
        "filas_descartadas": n_read - len(records),
        "motivos": dict(reasons),
    }


def process_file(path: Path) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    workbook = read_excel_lazy(path)
    records: list[dict[str, object]] = []
    logs: list[dict[str, object]] = []
    try:
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
            if sheet_name != SHEET_NAME:
                logs.append(
                    {
                        "archivo": path.name,
                        "hoja": sheet_name,
                        "schema": classify_schema(map_headers(header)),
                        "filas_leidas": 0,
                        "filas_validas": 0,
                        "filas_descartadas": 0,
                        "motivo": "hoja_no_aforo",
                        "n_motivo": 1,
                    }
                )
                continue
            sheet_records, log = process_sheet(path, sheet_name, header, _iter_data_rows(sheet))
            records.extend(sheet_records)
            logs.append(log)
    finally:
        workbook.close()
    return records, logs


def write_parquet(rows: list[dict[str, object]], path: Path) -> None:
    table = pa.Table.from_pylist(rows, schema=OUTPUT_SCHEMA)
    pq.write_table(table, path)


def run() -> list[dict[str, object]]:
    path = aforo_path()
    report = verify_schema(path)
    print(
        f"Esquema: {report['archivo']} / {report['hoja']}: "
        f"{report['schema']} ({report['mb']} MB) cols={report['columnas']}"
    )
    if report["schema"] != "aforo_mensual_ciudad":
        raise ValueError(f"Esquema inesperado: {report['schema']}")

    print(f"Leyendo {path.name}")
    records, logs = process_file(path)
    print(f"  validas={len(records)}")

    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    parquet_path = assert_not_raw_output(OUT_PARQUET)
    log_path = assert_not_raw_output(OUT_LOG)
    write_parquet(records, parquet_path)
    write_log(logs, log_path)
    print(f"Escrito {parquet_path} ({len(records)} filas)")
    print(f"Escrito {log_path}")
    return records


if __name__ == "__main__":
    run()
