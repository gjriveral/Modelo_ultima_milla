"""ETL de tiempos de viaje (anexo TDV).

Verificacion de esquema (2023-05 / 2024-01 / 2025-01 y encabezados de los 36 xlsx):

- Familia A (2023 entregas 01-07 y 10): col5 = 'Correo' (siempre 1), no hay
  'TV Tipico (seg)'. No se puede calcular indice_congestion; esas filas se
  descartan con motivo tv_tipico_ausente.
- Familia B (2023 entregas 08-09): mismas variables, otro orden, sin ID ni
  Corredor/Sentido; mes/anio a veces vienen como texto ('08', '2023').
- Familia C (2023-11 en adelante): esquema canonico con 'TV Tipico (seg)'.
- 2025: varios libros traen una hoja extra 'Hoja1' (Corredores/Intensidad/...)
  que no es microdato de TV; se omite.
- Varios xlsx pesan > 50 MB por filas vacias al final, no por mas meses.
  Cada archivo cubre un solo mes. Se lee siempre con openpyxl read_only=True.

Salidas (nunca bajo RAW_DATA_DIR):
  data/interim/tiempos_viaje_clean.parquet
  data/interim/tiempos_viaje_log.csv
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

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.utils.config import INTERIM_DIR, assert_not_raw_output, require_raw_data_dir
from src.utils.etl_log import write_log
from src.utils.io import read_excel_lazy

ANEXO_REL = Path("Datos") / "anexoTDV-download-20260908T024201Z-1-001 (1)"
YEARS = ("2023", "2024", "2025")
MAPPING_PATH = Path(__file__).resolve().parent / "corredores_normalizados.csv"
OUT_PARQUET = INTERIM_DIR / "tiempos_viaje_clean.parquet"
OUT_LOG = INTERIM_DIR / "tiempos_viaje_log.csv"

# Tras muchas filas vacias consecutivas el resto del xlsx suele ser relleno.
EMPTY_STREAK_STOP = 2000

OUTPUT_SCHEMA = pa.schema(
    [
        ("corredor", pa.string()),
        ("sentido", pa.string()),
        ("anio", pa.int64()),
        ("mes", pa.int64()),
        ("n_observaciones", pa.int64()),
        ("indice_congestion_media", pa.float64()),
        ("indice_congestion_mediana", pa.float64()),
        ("indice_congestion_p85", pa.float64()),
    ]
)

HEADER_ALIASES = {
    "id": "id",
    "fecha hora": "fecha_hora",
    "tv segundos": "tv_segundos",
    "id corredor": "id_corredor",
    "tv tipico (seg)": "tv_tipico_seg",
    "correo": "correo",
    "dia": "dia",
    "mes": "mes",
    "semana": "semana",
    "ano": "anio",
    "hora": "hora",
    "fecha": "fecha",
    "corredor": "corredor",
    "sentido": "sentido",
    "corredor/sentido": "corredor_sentido",
    "inicio": "inicio",
    "fin": "fin",
    "longitud km": "longitud_km",
    "longitud_km": "longitud_km",
    "tv minutos": "tv_minutos",
    "velocidad km/h": "velocidad_kmh",
    "tv min/km": "tv_min_km",
    "num diasem": "num_diasem",
    "dia semana": "dia_semana",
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
    if "tv_segundos" not in mapped or "corredor" not in mapped:
        return "hoja_no_tdv"
    if "tv_tipico_seg" not in mapped:
        return "tdv_sin_tipico"
    if "id" not in mapped:
        return "tdv_columnas_reordenadas"
    return "tdv_con_tipico"


def suggest_canonical(raw_name: str) -> str:
    text = unicodedata.normalize("NFC", str(raw_name)).strip()
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"\bCarrrera\b", "Carrera", text)


def load_corridor_map(path: Path = MAPPING_PATH) -> dict[str, str]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {
            row["raw_name"]: row["canonical_name"]
            for row in csv.DictReader(handle)
            if row.get("raw_name")
        }


def save_corridor_map(mapping: dict[str, str], path: Path = MAPPING_PATH) -> None:
    existing_notes: dict[str, str] = {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row.get("raw_name"):
                    existing_notes[row["raw_name"]] = row.get("notas", "")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["raw_name", "canonical_name", "notas"])
        writer.writeheader()
        for raw_name in sorted(mapping, key=lambda item: item.casefold()):
            writer.writerow(
                {
                    "raw_name": raw_name,
                    "canonical_name": mapping[raw_name],
                    "notas": existing_notes.get(raw_name, ""),
                }
            )


def canonicalize_corredor(raw_name: str, mapping: dict[str, str]) -> str:
    if raw_name in mapping:
        return mapping[raw_name]
    stripped = str(raw_name).strip()
    if stripped in mapping:
        return mapping[stripped]
    return suggest_canonical(raw_name)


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


def _as_year(value: object, fallback: object = None) -> int | None:
    for candidate in (value, fallback):
        if candidate is None or candidate == "":
            continue
        if isinstance(candidate, datetime):
            return candidate.year
        number = _as_float(candidate)
        if number is not None:
            year = int(number)
            if 2000 <= year <= 2100:
                return year
    return None


def _as_month(value: object, fallback: object = None) -> int | None:
    for candidate in (value, fallback):
        if candidate is None or candidate == "":
            continue
        if isinstance(candidate, datetime):
            return candidate.month
        number = _as_float(candidate)
        if number is not None:
            month = int(number)
            if 1 <= month <= 12:
                return month
    return None


def compute_indice_congestion(
    tv_segundos: np.ndarray | list[float],
    tv_tipico_seg: np.ndarray | list[float],
) -> np.ndarray:
    """TV segundos / TV tipico. Invalidos quedan NaN; validos nunca son negativos."""
    tv = np.asarray(tv_segundos, dtype=float)
    tipico = np.asarray(tv_tipico_seg, dtype=float)
    out = np.full(tv.shape, np.nan, dtype=float)
    valid = np.isfinite(tv) & np.isfinite(tipico) & (tv > 0) & (tipico > 0)
    out[valid] = tv[valid] / tipico[valid]
    return out


def drop_invalid_indice(records: list[dict[str, object]]) -> list[dict[str, object]]:
    if not records:
        return []
    indices = compute_indice_congestion(
        [row["tv_segundos"] for row in records],
        [row["tv_tipico_seg"] for row in records],
    )
    clean: list[dict[str, object]] = []
    for row, indice in zip(records, indices, strict=True):
        if np.isfinite(indice) and indice >= 0:
            updated = dict(row)
            updated["indice_congestion"] = float(indice)
            clean.append(updated)
    return clean


def classify_row(
    row: tuple[object, ...],
    mapped: dict[str, int],
    mapping: dict[str, str],
) -> tuple[dict[str, object] | None, str | None]:
    if is_empty_row(row):
        return None, "fila_vacia"

    def get(name: str) -> object:
        idx = mapped.get(name)
        return None if idx is None or idx >= len(row) else row[idx]

    if "tv_tipico_seg" not in mapped:
        return None, "tv_tipico_ausente"

    tv = _as_float(get("tv_segundos"))
    if tv is None:
        return None, "tv_segundos_nulo"
    if tv <= 0:
        return None, "tv_segundos_no_positivo"

    tipico = _as_float(get("tv_tipico_seg"))
    if tipico is None:
        return None, "tv_tipico_nulo"
    if tipico <= 0:
        return None, "tv_tipico_no_positivo"

    corredor_raw = get("corredor")
    if _cell_empty(corredor_raw):
        return None, "corredor_vacio"
    corredor_raw = str(corredor_raw)

    sentido = get("sentido")
    if _cell_empty(sentido):
        return None, "sentido_vacio"
    sentido = str(sentido).strip().upper()

    fecha = get("fecha")
    fecha_hora = get("fecha_hora")
    anio = _as_year(get("anio"), fecha if isinstance(fecha, datetime) else fecha_hora)
    mes = _as_month(get("mes"), fecha if isinstance(fecha, datetime) else fecha_hora)
    if anio is None or mes is None:
        return None, "mes_o_anio_invalido"

    indice = tv / tipico
    if indice < 0 or not math.isfinite(indice):
        return None, "indice_congestion_invalido"

    return {
        "corredor_raw": corredor_raw,
        "corredor": canonicalize_corredor(corredor_raw, mapping),
        "sentido": sentido,
        "anio": anio,
        "mes": mes,
        "tv_segundos": tv,
        "tv_tipico_seg": tipico,
        "indice_congestion": indice,
    }, None


def aggregate_corredor_sentido_mes(records: list[dict[str, object]]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, int, int], list[float]] = defaultdict(list)
    for row in records:
        groups[(str(row["corredor"]), str(row["sentido"]), int(row["anio"]), int(row["mes"]))].append(
            float(row["indice_congestion"])
        )
    aggregated: list[dict[str, object]] = []
    for (corredor, sentido, anio, mes), values in groups.items():
        arr = np.asarray(values, dtype=float)
        aggregated.append(
            {
                "corredor": corredor,
                "sentido": sentido,
                "anio": anio,
                "mes": mes,
                "n_observaciones": int(arr.size),
                "indice_congestion_media": float(np.mean(arr)),
                "indice_congestion_mediana": float(np.median(arr)),
                "indice_congestion_p85": float(np.quantile(arr, 0.85)),
            }
        )
    aggregated.sort(key=lambda row: (row["anio"], row["mes"], row["corredor"], row["sentido"]))
    return aggregated


def write_parquet(rows: list[dict[str, object]], path: Path) -> None:
    table = pa.Table.from_pylist(rows, schema=OUTPUT_SCHEMA)
    pq.write_table(table, path)


def list_tdv_files(raw_root: Path | None = None) -> list[Path]:
    root = raw_root or require_raw_data_dir()
    base = root / ANEXO_REL
    if not base.is_dir():
        raise FileNotFoundError(f"No existe el anexo TDV: {base}")
    files: list[Path] = []
    for year in YEARS:
        year_dir = base / year
        if not year_dir.is_dir():
            continue
        files.extend(sorted(year_dir.glob("*.xlsx")))
    if not files:
        raise FileNotFoundError(f"No hay xlsx en {base}/{{{','.join(YEARS)}}}/")
    return files


def verify_sample_schemas(files: list[Path], n: int = 3) -> list[dict[str, object]]:
    """Inspecciona al menos 3 libros de anos distintos antes de procesar."""
    picked: list[Path] = []
    seen_years: set[str] = set()
    for path in files:
        year = path.parent.name
        if year not in seen_years:
            picked.append(path)
            seen_years.add(year)
        if len(picked) >= n:
            break
    if len(picked) < n:
        picked.extend(path for path in files if path not in picked)
        picked = picked[:n]

    reports = []
    for path in picked:
        workbook = read_excel_lazy(path)
        try:
            for sheet_name in workbook.sheetnames:
                sheet = workbook[sheet_name]
                header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))
                mapped = map_headers(header)
                reports.append(
                    {
                        "archivo": path.name,
                        "hoja": sheet_name,
                        "schema": classify_schema(mapped),
                        "columnas": [str(col) if col is not None else "" for col in header if col],
                    }
                )
        finally:
            workbook.close()
    return reports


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
    mapping: dict[str, str],
    seen_raw: set[str],
) -> tuple[list[dict[str, object]], dict[str, object]]:
    mapped = map_headers(header)
    schema = classify_schema(mapped)
    reasons: Counter[str] = Counter()
    records: list[dict[str, object]] = []
    n_read = 0

    if schema == "hoja_no_tdv":
        return records, {
            "archivo": path.name,
            "hoja": sheet_name,
            "schema": schema,
            "filas_leidas": 0,
            "filas_validas": 0,
            "filas_descartadas": 0,
            "motivo": "hoja_no_tdv",
            "n_motivo": 1,
        }

    for row in rows:
        n_read += 1
        record, reason = classify_row(row, mapped, mapping)
        if reason:
            reasons[reason] += 1
            continue
        assert record is not None
        seen_raw.add(str(record["corredor_raw"]))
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


def process_file(
    path: Path,
    mapping: dict[str, str],
    seen_raw: set[str],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    workbook = read_excel_lazy(path)
    records: list[dict[str, object]] = []
    logs: list[dict[str, object]] = []
    try:
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
            sheet_records, log = process_sheet(
                path,
                sheet_name,
                header,
                _iter_data_rows(sheet),
                mapping,
                seen_raw,
            )
            records.extend(sheet_records)
            logs.append(log)
    finally:
        workbook.close()
    return records, logs


def run() -> list[dict[str, object]]:
    raw_root = require_raw_data_dir()
    files = list_tdv_files(raw_root)
    schema_reports = verify_sample_schemas(files, n=3)
    print("Esquema de muestra:")
    for report in schema_reports:
        print(f"  {report['archivo']} / {report['hoja']}: {report['schema']}")

    mapping = load_corridor_map()
    seen_raw: set[str] = set()
    records: list[dict[str, object]] = []
    logs: list[dict[str, object]] = []

    for path in files:
        print(f"Leyendo {path.parent.name}/{path.name} ({path.stat().st_size / 1e6:.1f} MB)")
        file_records, file_logs = process_file(path, mapping, seen_raw)
        records.extend(file_records)
        logs.extend(file_logs)
        print(f"  validas={len(file_records)}")

    new_names = [name for name in sorted(seen_raw) if name not in mapping]
    for name in new_names:
        mapping[name] = suggest_canonical(name)
    if new_names:
        print(f"Nuevos corredores agregados al diccionario: {len(new_names)}")
    save_corridor_map(mapping)

    clean = drop_invalid_indice(records)
    aggregated = aggregate_corredor_sentido_mes(clean)

    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    parquet_path = assert_not_raw_output(OUT_PARQUET)
    log_path = assert_not_raw_output(OUT_LOG)
    write_parquet(aggregated, parquet_path)
    write_log(logs, log_path)
    print(f"Escrito {parquet_path} ({len(aggregated)} filas)")
    print(f"Escrito {log_path}")
    return aggregated


if __name__ == "__main__":
    run()
