"""Une indices anuales de vulnerabilidad (tesis, seccion 3.2.4) al panel comuna-mes.

Fuente (solo lectura): ${RAW_DATA_DIR}/Tesis/indices_comunas.csv
Columnas esperadas: unidad territorial / comuna, anio, idx_desempleo,
idx_habitat, idx_educacion, idx_riesgo_clima, idx_pobreza,
idx_tejido_social, ivc.

La clave territorial se normaliza con la misma logica que siniestralidad.py
(normalize_comuna). El valor anual se copia a los 12 meses del anio
(supuesto declarado en el log: ivc_anual_repetido_en_12_meses).

idx_habitat, idx_tejido_social e idx_pobreza se conservan aparte del IVC.

Si el CSV no existe, el script aborta con FileNotFoundError. No continua
en silencio ni inventa indices.

Salidas (nunca bajo RAW_DATA_DIR):
  data/processed/comuna_mes_integrado.parquet  (se actualiza in-place)
  data/processed/vulnerabilidad_log.csv
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.etl.siniestralidad import fold_header, normalize_comuna
from src.utils.config import PROCESSED_DIR, assert_not_raw_output, require_raw_data_dir
from src.utils.etl_log import write_log

INDICES_REL = Path("Tesis") / "indices_comunas.csv"
PANEL_PATH = PROCESSED_DIR / "comuna_mes_integrado.parquet"
OUT_LOG = PROCESSED_DIR / "vulnerabilidad_log.csv"

INDEX_COLS = (
    "idx_desempleo",
    "idx_habitat",
    "idx_educacion",
    "idx_riesgo_clima",
    "idx_pobreza",
    "idx_tejido_social",
    "ivc",
)
UNIT_ALIASES = {
    "unidad territorial": "unidad_territorial",
    "unidad_territorial": "unidad_territorial",
    "comuna": "unidad_territorial",
    "nombre": "unidad_territorial",
    "territorio": "unidad_territorial",
}
YEAR_ALIASES = {"anio": "anio", "ano": "anio", "year": "anio", "año": "anio"}
IVC_ALIASES = {"ivc": "ivc", "idx_ivc": "ivc", "indice_ivc": "ivc"}

MISSING_FILE_MSG = (
    "No existe el archivo de indices de vulnerabilidad. "
    "Colocalo en {path} (RAW_DATA_DIR/Tesis/indices_comunas.csv) "
    "y vuelve a ejecutar src/etl/vulnerabilidad.py. "
    "No se modifica comuna_mes_integrado.parquet hasta que el archivo exista."
)


def require_indices_path(raw_root: Path | None = None) -> Path:
    root = raw_root or require_raw_data_dir()
    path = root / INDICES_REL
    if not path.exists():
        raise FileNotFoundError(MISSING_FILE_MSG.format(path=path))
    if not path.is_file():
        raise FileNotFoundError(MISSING_FILE_MSG.format(path=path))
    return path


def _standardize_columns(frame: pd.DataFrame) -> pd.DataFrame:
    rename: dict[str, str] = {}
    for raw in frame.columns:
        folded = fold_header(raw)
        if folded in UNIT_ALIASES:
            rename[raw] = UNIT_ALIASES[folded]
        elif folded in YEAR_ALIASES:
            rename[raw] = YEAR_ALIASES[folded]
        elif folded in IVC_ALIASES:
            rename[raw] = "ivc"
        elif folded in INDEX_COLS:
            rename[raw] = folded
    out = frame.rename(columns=rename)
    # ivc puede faltar en anios tempranos; exigimos unidad y anio
    missing = [col for col in ("unidad_territorial", "anio") if col not in out.columns]
    if missing:
        raise ValueError(
            f"indices_comunas.csv no tiene columnas de unidad/anio. "
            f"Vistas: {list(frame.columns)}. Faltan: {missing}"
        )
    for col in INDEX_COLS:
        if col not in out.columns:
            out[col] = pd.NA
    return out


def normalize_indices(frame: pd.DataFrame) -> tuple[pd.DataFrame, Counter[str]]:
    reasons: Counter[str] = Counter()
    reasons["filas_leidas"] += len(frame)
    parsed = frame["unidad_territorial"].map(normalize_comuna)
    ok = parsed.notna()
    reasons["unidad_no_normalizada"] += int((~ok).sum())
    clean = frame.loc[ok].copy()
    tuples = parsed.loc[ok]
    clean["comuna_codigo"] = [item[0] for item in tuples]
    clean["comuna"] = [item[1] for item in tuples]
    clean["comuna_tipo"] = [item[2] for item in tuples]
    clean["anio"] = pd.to_numeric(clean["anio"], errors="coerce")
    year_ok = clean["anio"].between(2000, 2100)
    reasons["anio_invalido"] += int((~year_ok).sum())
    clean = clean.loc[year_ok].copy()
    clean["anio"] = clean["anio"].astype(int)
    for col in INDEX_COLS:
        clean[col] = pd.to_numeric(clean[col], errors="coerce")
    keep = ["comuna_codigo", "comuna", "comuna_tipo", "anio", *INDEX_COLS]
    return clean[keep].drop_duplicates(["comuna_codigo", "anio"]), reasons


def expand_annual_to_months(annual: pd.DataFrame) -> pd.DataFrame:
    """Repite cada fila anual en los 12 meses. Supuesto: el IVC no varia intra-anio."""
    months = pd.DataFrame({"mes": list(range(1, 13)), "_k": 1})
    expanded = annual.assign(_k=1).merge(months, on="_k").drop(columns="_k")
    return expanded.sort_values(["comuna_codigo", "anio", "mes"]).reset_index(drop=True)


def join_to_panel(panel: pd.DataFrame, monthly: pd.DataFrame) -> pd.DataFrame:
    extra = ["comuna_codigo", "anio", "mes", *INDEX_COLS]
    drop = [col for col in INDEX_COLS if col in panel.columns]
    base = panel.drop(columns=drop)
    return base.merge(monthly[extra], on=["comuna_codigo", "anio", "mes"], how="left")


def run() -> pd.DataFrame:
    indices_path = require_indices_path()
    if not PANEL_PATH.exists():
        raise FileNotFoundError(
            f"No existe {PANEL_PATH}. Ejecuta primero src/spatial/join.py."
        )

    print(f"Leyendo {indices_path}")
    raw = pd.read_csv(indices_path, encoding="utf-8-sig")
    standardized = _standardize_columns(raw)
    annual, reasons = normalize_indices(standardized)
    monthly = expand_annual_to_months(annual)

    n_read = int(reasons.pop("filas_leidas", 0))
    n_discard = int(sum(reasons.values()))
    logs = [
        {
            "archivo": indices_path.name,
            "hoja": "csv",
            "schema": "indices_anuales_tesis_3_2_4",
            "filas_leidas": n_read,
            "filas_validas": n_read - n_discard,
            "filas_descartadas": n_discard,
            "motivos": {
                **dict(reasons),
                "ivc_anual_repetido_en_12_meses": int(len(monthly)),
            },
        }
    ]

    panel = pd.read_parquet(PANEL_PATH)
    before_cols = set(panel.columns)
    out = join_to_panel(panel, monthly)
    if not {"idx_habitat", "idx_tejido_social", "idx_pobreza", "ivc"}.issubset(out.columns):
        raise RuntimeError("Faltan idx_habitat / idx_tejido_social / idx_pobreza / ivc en la union.")

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    parquet_path = assert_not_raw_output(PANEL_PATH)
    out.to_parquet(parquet_path, index=False)
    write_log(logs, assert_not_raw_output(OUT_LOG))
    added = sorted(set(out.columns) - before_cols)
    print(
        f"Escrito {parquet_path} ({len(out)} filas). "
        f"Supuesto: indices anuales repetidos en 12 meses. Columnas nuevas: {added}"
    )
    return out


if __name__ == "__main__":
    run()
