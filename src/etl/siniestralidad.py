"""ETL de siniestralidad anonimizada 2014-2025.

Verificacion de esquema (134.8 MB, openpyxl read_only=True):

- Hojas: siniestros (467519 filas de datos), victimas, vehiculos.
- Encabezados de siniestros coinciden con lo pedido (14 columnas).
- comuna viene como nombre, no como codigo. Hay mojibake UTF-8 leido como
  Latin-1: 'BelÃ©n', 'La AmÃ©rica', 'San CristÃ³bal'.
- heridos y muertos son conteos enteros por siniestro (no flags).
- gravedad_siniestro es texto ('HERIDOS', 'DAÃ‘OS', 'MUERTOS') y NO se usa
  para los conteos de heridos/muertos.

Normalizacion de comuna (tesis doctoral):
1. Reparar mojibake latin-1/utf-8 cuando sea posible.
2. NFKD, quitar diacriticos, minusculas.
3. Patron ^\\s*(?:comuna|com\\.?|c\\.?)?\\s*[-.]?\\s*0*(\\d{1,2})\\b
   para las 16 comunas numericas (fallback).
4. Diccionario explicito de nombres de las 16 comunas (necesario: el archivo
   no trae 'Comuna 16', trae 'BelÃ©n') y de los 5 corregimientos.
   El lookup por nombre va ANTES del regex para no mapear
   '12 de octubre' a la Comuna 12.

Salidas (nunca bajo RAW_DATA_DIR):
  data/interim/siniestralidad_clean.parquet
  data/interim/siniestralidad_log.csv
  data/interim/siniestralidad_comuna_no_normalizada.csv
"""

from __future__ import annotations

import csv
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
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

SINIESTROS_REL = Path("Datos") / "datos anonimizados siniestralidad 2014-2025 (1).xlsx"
SHEET_NAME = "siniestros"
OUT_PARQUET = INTERIM_DIR / "siniestralidad_clean.parquet"
OUT_LOG = INTERIM_DIR / "siniestralidad_log.csv"
OUT_UNMATCHED = INTERIM_DIR / "siniestralidad_comuna_no_normalizada.csv"
EMPTY_STREAK_STOP = 2000

COMUNA_NUM_RE = re.compile(
    r"^\s*(?:comuna|com\.?|c\.?)?\s*[-.]?\s*0*(\d{1,2})\b",
    re.IGNORECASE,
)
CORREGIMIENTO_PREFIX_RE = re.compile(r"^corregimiento\s+de\s+")

# codigo oficial Medellin: comunas 1-16, corregimientos 50/60/70/80/90
COMUNAS = {
    1: ("Popular", "comuna"),
    2: ("Santa Cruz", "comuna"),
    3: ("Manrique", "comuna"),
    4: ("Aranjuez", "comuna"),
    5: ("Castilla", "comuna"),
    6: ("Doce de Octubre", "comuna"),
    7: ("Robledo", "comuna"),
    8: ("Villa Hermosa", "comuna"),
    9: ("Buenos Aires", "comuna"),
    10: ("La Candelaria", "comuna"),
    11: ("Laureles Estadio", "comuna"),
    12: ("La America", "comuna"),
    13: ("San Javier", "comuna"),
    14: ("El Poblado", "comuna"),
    15: ("Guayabal", "comuna"),
    16: ("Belen", "comuna"),
    50: ("San Sebastian de Palmitas", "corregimiento"),
    60: ("San Cristobal", "corregimiento"),
    70: ("Altavista", "corregimiento"),
    80: ("San Antonio de Prado", "corregimiento"),
    90: ("Santa Elena", "corregimiento"),
}

# Claves ya plegadas (NFKD, sin diacriticos, minusculas). Editable a mano.
NOMBRES_A_CODIGO: dict[str, int] = {
    "popular": 1,
    "santa cruz": 2,
    "manrique": 3,
    "aranjuez": 4,
    "castilla": 5,
    "doce de octubre": 6,
    "12 de octubre": 6,
    "robledo": 7,
    "villa hermosa": 8,
    "buenos aires": 9,
    "la candelaria": 10,
    "candelaria": 10,
    "laureles estadio": 11,
    "laureles-estadio": 11,
    "laureles": 11,
    "la america": 12,
    "america": 12,
    "san javier": 13,
    "el poblado": 14,
    "poblado": 14,
    "guayabal": 15,
    "belen": 16,
    "san sebastian de palmitas": 50,
    "palmitas": 50,
    "san cristobal": 60,
    "altavista": 70,
    "san antonio de prado": 80,
    "santa elena": 90,
}

OUTPUT_SCHEMA = pa.schema(
    [
        ("comuna", pa.string()),
        ("comuna_codigo", pa.int64()),
        ("comuna_tipo", pa.string()),
        ("anio", pa.int64()),
        ("mes", pa.int64()),
        ("n_siniestros", pa.int64()),
        ("n_heridos", pa.int64()),
        ("n_muertos", pa.int64()),
    ]
)

HEADER_ALIASES = {
    "id_siniestro": "id_siniestro",
    "anio": "anio",
    "ano": "anio",
    "mes": "mes",
    "gravedad_siniestro": "gravedad_siniestro",
    "clase_siniestro": "clase_siniestro",
    "tipo_choque": "tipo_choque",
    "comuna": "comuna",
    "vehiculos_declarados": "vehiculos_declarados",
    "vehiculos_registrados": "vehiculos_registrados",
    "clases_participantes": "clases_participantes",
    "victimas_declaradas": "victimas_declaradas",
    "victimas_registradas": "victimas_registradas",
    "heridos": "heridos",
    "muertos": "muertos",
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
    required = {"id_siniestro", "anio", "mes", "comuna", "heridos", "muertos"}
    if required.issubset(mapped):
        return "siniestros"
    return "hoja_no_siniestros"


def repair_mojibake(text: str) -> str:
    """BelÃ©n (UTF-8 leido como Latin-1) -> Belén."""
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def fold_comuna(text: str) -> str:
    repaired = repair_mojibake(text)
    nfkd = unicodedata.normalize("NFKD", repaired)
    folded = "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", folded).strip()


def normalize_comuna(value: object) -> tuple[int, str, str] | None:
    """Devuelve (codigo, nombre_canonico, tipo) o None si no se pudo mapear."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(float(value)):
            codigo = int(value)
            if codigo in COMUNAS:
                nombre, tipo = COMUNAS[codigo]
                return codigo, nombre, tipo
        return None
    text = str(value).strip()
    if not text:
        return None

    folded = fold_comuna(text)
    if not folded or folded in {"no encontrado", "sin dato", "s/d", "na", "n/a", "nd"}:
        return None

    lookup = CORREGIMIENTO_PREFIX_RE.sub("", folded).strip()
    lookup = re.sub(r"[-_]+", " ", lookup)
    lookup = re.sub(r"\s+", " ", lookup).strip()
    if lookup in NOMBRES_A_CODIGO:
        codigo = NOMBRES_A_CODIGO[lookup]
        nombre, tipo = COMUNAS[codigo]
        return codigo, nombre, tipo

    match = COMUNA_NUM_RE.match(folded)
    if match:
        codigo = int(match.group(1))
        if codigo in COMUNAS and COMUNAS[codigo][1] == "comuna":
            nombre, tipo = COMUNAS[codigo]
            return codigo, nombre, tipo
    return None


def _cell_empty(value: object) -> bool:
    if value is None:
        return True
    return isinstance(value, str) and not value.strip()


def is_empty_row(row: tuple[object, ...]) -> bool:
    return all(_cell_empty(value) for value in row)


def _as_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return None
        return int(value)
    try:
        number = float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None
    return int(number) if math.isfinite(number) else None


def _as_year(value: object) -> int | None:
    year = _as_int(value)
    return year if year is not None and 2000 <= year <= 2100 else None


def _as_month(value: object) -> int | None:
    month = _as_int(value)
    return month if month is not None and 1 <= month <= 12 else None


def _as_count(value: object) -> int:
    number = _as_int(value)
    if number is None or number < 0:
        return 0
    return number


def siniestros_path(raw_root: Path | None = None) -> Path:
    root = raw_root or require_raw_data_dir()
    path = root / SINIESTROS_REL
    if not path.exists():
        raise FileNotFoundError(f"No existe el archivo de siniestralidad: {path}")
    return path


def verify_schema(path: Path) -> dict[str, object]:
    workbook = read_excel_lazy(path)
    try:
        if SHEET_NAME not in workbook.sheetnames:
            raise ValueError(f"No esta la hoja {SHEET_NAME!r}. Hojas: {workbook.sheetnames}")
        header = next(workbook[SHEET_NAME].iter_rows(min_row=1, max_row=1, values_only=True), ())
        mapped = map_headers(header)
        return {
            "archivo": path.name,
            "hoja": SHEET_NAME,
            "schema": classify_schema(mapped),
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
) -> tuple[list[dict[str, object]], dict[str, object], Counter[str]]:
    mapped = map_headers(header)
    schema = classify_schema(mapped)
    reasons: Counter[str] = Counter()
    unmatched: Counter[str] = Counter()
    groups: dict[tuple[int, int, int], list[int]] = defaultdict(lambda: [0, 0, 0])
    n_read = 0

    if schema == "hoja_no_siniestros":
        return [], {
            "archivo": path.name,
            "hoja": sheet_name,
            "schema": schema,
            "filas_leidas": 0,
            "filas_validas": 0,
            "filas_descartadas": 0,
            "motivo": "hoja_no_siniestros",
            "n_motivo": 1,
        }, unmatched

    def get(row: tuple[object, ...], name: str) -> object:
        idx = mapped.get(name)
        return None if idx is None or idx >= len(row) else row[idx]

    for row in rows:
        n_read += 1
        if is_empty_row(row):
            reasons["fila_vacia"] += 1
            continue
        anio = _as_year(get(row, "anio"))
        mes = _as_month(get(row, "mes"))
        if anio is None or mes is None:
            reasons["mes_o_anio_invalido"] += 1
            continue
        parsed = normalize_comuna(get(row, "comuna"))
        if parsed is None:
            raw = get(row, "comuna")
            label = "<None>" if raw is None else str(raw)
            unmatched[label] += 1
            reasons["comuna_no_normalizada"] += 1
            continue
        codigo, _nombre, _tipo = parsed
        groups[(codigo, anio, mes)][0] += 1
        groups[(codigo, anio, mes)][1] += _as_count(get(row, "heridos"))
        groups[(codigo, anio, mes)][2] += _as_count(get(row, "muertos"))

    records = []
    for (codigo, anio, mes), (n_siniestros, n_heridos, n_muertos) in groups.items():
        nombre, tipo = COMUNAS[codigo]
        records.append(
            {
                "comuna": nombre,
                "comuna_codigo": codigo,
                "comuna_tipo": tipo,
                "anio": anio,
                "mes": mes,
                "n_siniestros": n_siniestros,
                "n_heridos": n_heridos,
                "n_muertos": n_muertos,
            }
        )
    records.sort(key=lambda row: (row["anio"], row["mes"], row["comuna_codigo"]))

    return records, {
        "archivo": path.name,
        "hoja": sheet_name,
        "schema": schema,
        "filas_leidas": n_read,
        "filas_validas": n_read - sum(reasons.values()),
        "filas_descartadas": sum(reasons.values()),
        "motivos": dict(reasons),
    }, unmatched


def process_file(
    path: Path,
) -> tuple[list[dict[str, object]], list[dict[str, object]], Counter[str]]:
    workbook = read_excel_lazy(path)
    records: list[dict[str, object]] = []
    logs: list[dict[str, object]] = []
    unmatched: Counter[str] = Counter()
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
                        "motivo": "hoja_no_siniestros",
                        "n_motivo": 1,
                    }
                )
                continue
            sheet_records, log, sheet_unmatched = process_sheet(
                path, sheet_name, header, _iter_data_rows(sheet)
            )
            records.extend(sheet_records)
            logs.append(log)
            unmatched.update(sheet_unmatched)
    finally:
        workbook.close()
    return records, logs, unmatched


def write_parquet(rows: list[dict[str, object]], path: Path) -> None:
    table = pa.Table.from_pylist(rows, schema=OUTPUT_SCHEMA)
    pq.write_table(table, path)


def write_unmatched(unmatched: Counter[str], path: Path, n_read: int) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["comuna_raw", "n", "pct_sobre_leidas"])
        writer.writeheader()
        for raw, count in unmatched.most_common():
            pct = (100.0 * count / n_read) if n_read else 0.0
            writer.writerow(
                {"comuna_raw": raw, "n": count, "pct_sobre_leidas": f"{pct:.4f}"}
            )


def report_unmatched(unmatched: Counter[str], n_read: int) -> None:
    total = int(sum(unmatched.values()))
    pct = (100.0 * total / n_read) if n_read else 0.0
    print(f"Comunas no normalizadas: {total} ({pct:.3f}% de {n_read} leidas)")
    if total == 0:
        return
    print("Valores crudos que no mapearon:")
    for raw, count in unmatched.most_common():
        print(f"  {count:6d}  {raw!r}")


def run() -> list[dict[str, object]]:
    path = siniestros_path()
    report = verify_schema(path)
    print(
        f"Esquema: {report['archivo']} / {report['hoja']}: "
        f"{report['schema']} ({report['mb']} MB) cols={report['columnas']}"
    )
    if report["schema"] != "siniestros":
        raise ValueError(f"Esquema inesperado: {report['schema']}")

    print(f"Leyendo {path.name} (read_only, {report['mb']} MB)")
    records, logs, unmatched = process_file(path)
    n_read = 0
    for log in logs:
        if log.get("hoja") == SHEET_NAME:
            n_read = int(log["filas_leidas"])
    report_unmatched(unmatched, n_read)

    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    parquet_path = assert_not_raw_output(OUT_PARQUET)
    log_path = assert_not_raw_output(OUT_LOG)
    unmatched_path = assert_not_raw_output(OUT_UNMATCHED)
    write_parquet(records, parquet_path)
    write_log(logs, log_path)
    write_unmatched(unmatched, unmatched_path, n_read)
    print(f"Escrito {parquet_path} ({len(records)} filas)")
    print(f"Escrito {log_path}")
    print(f"Escrito {unmatched_path}")
    return records


if __name__ == "__main__":
    run()
