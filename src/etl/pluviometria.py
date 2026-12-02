"""ETL de pluviometria SIATA/AMVA (un CSV por estacion).

Verificacion de esquema (184 CSV, ~23.9 GB, max 235 MB):

- Nombre: Estacion_pluviometrica_{codigo}_{inicio}_{fin}.csv
- Columnas: codigo, fecha_hora, p1, p2, calidad
- Paso temporal mediano: 60 s (serie minutaria).
- calidad==1 es dato valido. Otros codigos (151, 1510, 2, 251, ...) se
  filtran ANTES de agregar. En calidad 1 no aparecen centinelas -999.
- p1 y p2 son dos pluviometros en la misma estacion (cubeta 0.254 mm).
  En un mismo minuto ambos pueden ser > 0: NO se suman (doble conteo).
  precip_minuto = max(p1, p2) entre valores >= 0.

Umbral de lluvia intensa
    UMBRAL_INTENSO_MM = 0.508 mm en 1 minuto
    (= 2 cubetas de 0.254 mm ≈ 30.5 mm/h). Es el umbral hidrologico
    urbano habitual de lluvia fuerte y cae cerca del p95 de los minutos
    humedos en las estaciones muestreadas. Un solo tip (0.254 mm/min ≈
    15 mm/h) ya es lluvia moderada-fuerte; no se cuenta como evento intenso.

Procesamiento: un archivo a la vez, pandas.read_csv(chunksize=100000).
Nunca se cargan las 184 estaciones completas en memoria.

Salidas (nunca bajo RAW_DATA_DIR):
  data/interim/pluviometria_clean.parquet
  data/interim/pluviometria_log.csv
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.utils.config import INTERIM_DIR, assert_not_raw_output, require_raw_data_dir
from src.utils.etl_log import write_log
from src.utils.io import read_csv_chunks

PLUVIO_REL = Path("Datos") / "pluviometrica"
OUT_PARQUET = INTERIM_DIR / "pluviometria_clean.parquet"
OUT_LOG = INTERIM_DIR / "pluviometria_log.csv"
FILENAME_RE = re.compile(r"Estacion_pluviometrica_(\d+)_", re.IGNORECASE)
CHUNKSIZE = 100_000
CALIDAD_OK = 1
CUBETA_MM = 0.254
UMBRAL_INTENSO_MM = 0.508  # 2 cubetas ≈ 30.5 mm/h
REQUIRED_COLS = ("codigo", "fecha_hora", "p1", "p2", "calidad")

OUTPUT_SCHEMA = pa.schema(
    [
        ("codigo_estacion", pa.int64()),
        ("anio", pa.int64()),
        ("mes", pa.int64()),
        ("precip_mm", pa.float64()),
        ("n_eventos_intensos", pa.int64()),
        ("n_minutos_validos", pa.int64()),
        ("n_minutos_lluvia", pa.int64()),
        ("umbral_intenso_mm", pa.float64()),
    ]
)


def extract_station_code(filename: str) -> int | None:
    match = FILENAME_RE.search(filename)
    if not match:
        return None
    return int(match.group(1))


def list_station_files(raw_root: Path | None = None) -> list[Path]:
    root = raw_root or require_raw_data_dir()
    folder = root / PLUVIO_REL
    if not folder.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de pluviometria: {folder}")
    files = sorted(folder.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No hay CSV en {folder}")
    return files


def verify_sample_schemas(files: list[Path], n: int = 3) -> list[dict[str, object]]:
    import pandas as pd

    picked: list[Path] = []
    if files:
        picked.append(files[0])
    if len(files) > 2:
        picked.append(files[len(files) // 2])
    if len(files) > 1:
        picked.append(max(files, key=lambda path: path.stat().st_size))
    reports = []
    for path in picked[:n]:
        header = pd.read_csv(path, nrows=0)
        cols = tuple(header.columns)
        reports.append(
            {
                "archivo": path.name,
                "codigo": extract_station_code(path.name),
                "schema": "pluviometria_minuto" if cols == REQUIRED_COLS else "pluviometria_otro",
                "columnas": list(cols),
                "mb": round(path.stat().st_size / 1e6, 2),
            }
        )
    return reports


def precip_minuto(p1, p2):
    """max(p1, p2) en mm, ignorando negativos. No suma los dos sensores."""
    left = np.asarray(p1, dtype=float)
    right = np.asarray(p2, dtype=float)
    left = np.where(np.isfinite(left) & (left >= 0), left, np.nan)
    right = np.where(np.isfinite(right) & (right >= 0), right, np.nan)
    return np.nanmax(np.vstack([left, right]), axis=0)


def is_intense(precip_mm) -> np.ndarray:
    values = np.asarray(precip_mm, dtype=float)
    return np.isfinite(values) & (values >= UMBRAL_INTENSO_MM)


def _empty_acc() -> dict[str, float]:
    return {
        "precip_mm": 0.0,
        "n_eventos_intensos": 0,
        "n_minutos_validos": 0,
        "n_minutos_lluvia": 0,
    }


def aggregate_chunk(chunk, codigo_estacion: int, groups: dict, reasons: Counter[str]) -> None:
    """Filtra calidad==1 y acumula por mes. No retiene el chunk."""
    import pandas as pd

    n = len(chunk)
    reasons["filas_leidas"] += n
    if n == 0:
        return

    calidad = pd.to_numeric(chunk["calidad"], errors="coerce")
    ok = chunk.loc[calidad == CALIDAD_OK].copy()
    reasons["calidad_distinta_de_1"] += n - len(ok)
    if ok.empty:
        return

    fecha = pd.to_datetime(ok["fecha_hora"], errors="coerce")
    valid_fecha = fecha.notna()
    reasons["fecha_invalida"] += int((~valid_fecha).sum())
    ok = ok.loc[valid_fecha]
    fecha = fecha.loc[valid_fecha]
    if ok.empty:
        return

    p1 = pd.to_numeric(ok["p1"], errors="coerce")
    p2 = pd.to_numeric(ok["p2"], errors="coerce")
    with np.errstate(all="ignore"):
        precip = precip_minuto(p1, p2)
    valid_p = np.isfinite(precip)
    reasons["precip_invalida"] += int((~valid_p).sum())
    if not valid_p.any():
        return

    work = pd.DataFrame(
        {
            "anio": fecha.loc[valid_p].dt.year.to_numpy(),
            "mes": fecha.loc[valid_p].dt.month.to_numpy(),
            "precip_mm": precip[valid_p],
        }
    )
    work["n_eventos_intensos"] = is_intense(work["precip_mm"]).astype(int)
    work["n_minutos_lluvia"] = (work["precip_mm"] > 0).astype(int)
    grouped = work.groupby(["anio", "mes"], sort=False).agg(
        precip_mm=("precip_mm", "sum"),
        n_eventos_intensos=("n_eventos_intensos", "sum"),
        n_minutos_validos=("precip_mm", "size"),
        n_minutos_lluvia=("n_minutos_lluvia", "sum"),
    )
    for (year, month), row in grouped.iterrows():
        acc = groups[(int(codigo_estacion), int(year), int(month))]
        acc["precip_mm"] += float(row["precip_mm"])
        acc["n_eventos_intensos"] += int(row["n_eventos_intensos"])
        acc["n_minutos_validos"] += int(row["n_minutos_validos"])
        acc["n_minutos_lluvia"] += int(row["n_minutos_lluvia"])


def process_station(path: Path) -> tuple[dict, dict[str, object]]:
    codigo = extract_station_code(path.name)
    if codigo is None:
        return {}, {
            "archivo": path.name,
            "hoja": "csv",
            "schema": "nombre_sin_codigo",
            "filas_leidas": 0,
            "filas_validas": 0,
            "filas_descartadas": 0,
            "motivo": "codigo_archivo_invalido",
            "n_motivo": 1,
        }

    groups: dict[tuple[int, int, int], dict[str, float]] = defaultdict(_empty_acc)
    reasons: Counter[str] = Counter()
    chunks = read_csv_chunks(
        path,
        chunksize=CHUNKSIZE,
        usecols=list(REQUIRED_COLS),
    )
    for chunk in chunks:
        missing = [col for col in REQUIRED_COLS if col not in chunk.columns]
        if missing:
            reasons["schema_incompleto"] += len(chunk)
            continue
        aggregate_chunk(chunk, codigo, groups, reasons)

    n_read = int(reasons.pop("filas_leidas", 0))
    n_discard = int(sum(reasons.values()))
    return groups, {
        "archivo": path.name,
        "hoja": "csv",
        "schema": "pluviometria_minuto",
        "filas_leidas": n_read,
        "filas_validas": n_read - n_discard,
        "filas_descartadas": n_discard,
        "motivos": dict(reasons),
    }


def groups_to_records(groups: dict) -> list[dict[str, object]]:
    records = []
    for (codigo, anio, mes), acc in groups.items():
        records.append(
            {
                "codigo_estacion": int(codigo),
                "anio": int(anio),
                "mes": int(mes),
                "precip_mm": float(acc["precip_mm"]),
                "n_eventos_intensos": int(acc["n_eventos_intensos"]),
                "n_minutos_validos": int(acc["n_minutos_validos"]),
                "n_minutos_lluvia": int(acc["n_minutos_lluvia"]),
                "umbral_intenso_mm": UMBRAL_INTENSO_MM,
            }
        )
    records.sort(key=lambda row: (row["codigo_estacion"], row["anio"], row["mes"]))
    return records


def write_parquet(rows: list[dict[str, object]], path: Path) -> None:
    table = pa.Table.from_pylist(rows, schema=OUTPUT_SCHEMA)
    pq.write_table(table, path)


def run() -> list[dict[str, object]]:
    files = list_station_files()
    print(f"Estaciones: {len(files)} CSV")
    for report in verify_sample_schemas(files, n=3):
        print(
            f"  muestra {report['archivo']}: {report['schema']} "
            f"codigo={report['codigo']} {report['mb']} MB cols={report['columnas']}"
        )

    merged: dict[tuple[int, int, int], dict[str, float]] = defaultdict(_empty_acc)
    logs: list[dict[str, object]] = []

    for index, path in enumerate(files, start=1):
        print(
            f"[{index}/{len(files)}] {path.name} ({path.stat().st_size / 1e6:.1f} MB)",
            flush=True,
        )
        groups, log = process_station(path)
        logs.append(log)
        for key, acc in groups.items():
            dest = merged[key]
            dest["precip_mm"] += acc["precip_mm"]
            dest["n_eventos_intensos"] += acc["n_eventos_intensos"]
            dest["n_minutos_validos"] += acc["n_minutos_validos"]
            dest["n_minutos_lluvia"] += acc["n_minutos_lluvia"]
        del groups

    records = groups_to_records(merged)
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
