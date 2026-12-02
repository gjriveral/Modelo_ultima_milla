"""Limpieza de TV tipico nov-2025 y aforo 'otros' (Bloque B fase 5).

TV: si el tipico mediano de un corredor-sentido en nov-2025 es < 20% de
la mediana del mismo corredor-sentido en los demas meses, se anula
indice_congestion_* de esa fila (dato faltante, no cero).

Aforo: detecta el rango en que autos=motos=buses~0 y otros~TPD.
No reescribe aforo_clean.parquet; el recorte de shares vive en
build_features (para no perder TPD como volumen).
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.etl.tiempos_viaje import (
    ANEXO_REL,
    OUT_PARQUET,
    canonicalize_corredor,
    list_tdv_files,
    load_corridor_map,
    map_headers,
)
from src.utils.config import INTERIM_DIR, TABLES_DIR, assert_not_raw_output
from src.utils.io import read_excel_lazy

TIPICO_FRAC = 0.20
OUT_TIPICO = INTERIM_DIR / "tv_tipico_corredor_sentido_mes.csv"
OUT_INVALID = INTERIM_DIR / "tv_nov2025_tipico_invalido.csv"
OUT_AFORO_RANGO = TABLES_DIR / "aforo_otros_rango_roto.csv"


def extract_monthly_tipico() -> pd.DataFrame:
    mapping = load_corridor_map()
    buckets: dict[tuple, list[float]] = defaultdict(list)
    for path in list_tdv_files():
        wb = read_excel_lazy(path)
        try:
            for sheet_name in wb.sheetnames:
                sh = wb[sheet_name]
                header = next(sh.iter_rows(min_row=1, max_row=1, values_only=True), None)
                if header is None:
                    continue
                mapped = map_headers(header)
                if "corredor" not in mapped or "tv_tipico_seg" not in mapped:
                    continue
                ic = mapped["corredor"]
                itip = mapped["tv_tipico_seg"]
                isent = mapped.get("sentido")
                ianio = mapped.get("anio")
                imes = mapped.get("mes")
                ifecha = mapped.get("fecha") or mapped.get("fecha_hora")
                for row in sh.iter_rows(min_row=2, values_only=True):
                    name = row[ic]
                    tip = row[itip]
                    if name is None or tip is None:
                        continue
                    try:
                        tip_f = float(tip)
                    except (TypeError, ValueError):
                        continue
                    if not np.isfinite(tip_f) or tip_f <= 0:
                        continue
                    sent = str(row[isent]).strip().upper() if isent is not None and row[isent] else ""
                    anio = row[ianio] if ianio is not None else None
                    mes = row[imes] if imes is not None else None
                    if anio is None or mes is None:
                        fecha = row[ifecha] if ifecha is not None else None
                        if fecha is not None and hasattr(fecha, "year"):
                            anio, mes = fecha.year, fecha.month
                    try:
                        anio_i, mes_i = int(anio), int(mes)
                    except (TypeError, ValueError):
                        continue
                    canon = canonicalize_corredor(str(name).strip(), mapping)
                    buckets[(canon, sent, anio_i, mes_i)].append(tip_f)
        finally:
            wb.close()
        print(f"  tipico {path.name}")
    rows = []
    for (corredor, sentido, anio, mes), vals in buckets.items():
        arr = np.asarray(vals, dtype=float)
        rows.append(
            {
                "corredor": corredor,
                "sentido": sentido,
                "anio": anio,
                "mes": mes,
                "tv_tipico_mediana": float(np.median(arr)),
                "n": int(arr.size),
            }
        )
    table = pd.DataFrame(rows)
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(assert_not_raw_output(OUT_TIPICO), index=False, encoding="utf-8-sig")
    return table


def flag_nov2025(tipico: pd.DataFrame) -> pd.DataFrame:
    work = tipico.copy()
    nov = work.loc[(work["anio"] == 2025) & (work["mes"] == 11)]
    base = work.loc[~((work["anio"] == 2025) & (work["mes"] == 11))]
    ref = base.groupby(["corredor", "sentido"], as_index=False).agg(
        tv_tipico_ref=("tv_tipico_mediana", "median"),
        n_meses_ref=("tv_tipico_mediana", "size"),
    )
    flagged = nov.merge(ref, on=["corredor", "sentido"], how="left")
    flagged["umbral"] = TIPICO_FRAC * flagged["tv_tipico_ref"]
    flagged["invalido"] = (
        flagged["tv_tipico_ref"].notna()
        & flagged["tv_tipico_mediana"].notna()
        & (flagged["tv_tipico_mediana"] < flagged["umbral"])
    )
    flagged.to_csv(assert_not_raw_output(OUT_INVALID), index=False, encoding="utf-8-sig")
    return flagged


def patch_tv_parquet(flagged: pd.DataFrame) -> dict[str, int]:
    tv = pd.read_parquet(OUT_PARQUET)
    before_n = int(tv["indice_congestion_p85"].notna().sum())
    keys = flagged.loc[flagged["invalido"], ["corredor", "sentido"]].drop_duplicates()
    mask = (tv["anio"] == 2025) & (tv["mes"] == 11)
    if not keys.empty:
        pair = tv["corredor"].astype(str) + "||" + tv["sentido"].astype(str)
        bad = set(keys["corredor"].astype(str) + "||" + keys["sentido"].astype(str))
        mask = mask & pair.isin(bad)
    n_flag = int(mask.sum())
    tv.loc[mask, ["indice_congestion_media", "indice_congestion_mediana", "indice_congestion_p85"]] = np.nan
    tv.to_parquet(assert_not_raw_output(OUT_PARQUET), index=False)
    after_n = int(tv["indice_congestion_p85"].notna().sum())
    return {
        "filas_tv_nov_anuladas": n_flag,
        "p85_no_nulo_antes": before_n,
        "p85_no_nulo_despues": after_n,
        "corredores_sentido_invalidos": int(len(keys)),
    }


def detect_aforo_otros_range() -> pd.DataFrame:
    aforo = pd.read_parquet(INTERIM_DIR / "aforo_clean.parquet")
    g = (
        aforo.groupby(["anio", "mes"], as_index=False)
        .agg(
            tpd=("tpd", "sum"),
            autos=("autos", "sum"),
            motos=("motos", "sum"),
            buses=("buses", "sum"),
            camiones=("camiones", "sum"),
            otros=("otros", "sum"),
        )
    )
    g["share_otros"] = g["otros"] / g["tpd"].replace(0, np.nan)
    g["autos_motos_buses"] = g["autos"] + g["motos"] + g["buses"]
    g["clasificacion_rota"] = (g["share_otros"] >= 0.5) | (
        (g["autos_motos_buses"] <= 0) & (g["otros"] > 0)
    )
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    g.to_csv(assert_not_raw_output(OUT_AFORO_RANGO), index=False, encoding="utf-8-sig")
    broken = g.loc[g["clasificacion_rota"]]
    if broken.empty:
        print("Aforo: ningun mes con clasificacion rota")
    else:
        print(
            f"Aforo otros roto desde {int(broken.anio.min())}-{int(broken.loc[broken.anio==broken.anio.min(),'mes'].min()):02d} "
            f"hasta {int(broken.anio.max())}-{int(broken.loc[broken.anio==broken.anio.max(),'mes'].max()):02d} "
            f"({len(broken)} meses)"
        )
        print(broken[["anio", "mes", "autos", "motos", "buses", "otros", "share_otros"]].to_string(index=False))
    return g


def run() -> None:
    print("Extrayendo TV tipico de todos los xlsx TDV...")
    tipico = extract_monthly_tipico()
    flagged = flag_nov2025(tipico)
    print(
        f"Nov 2025: {int(flagged.invalido.sum())}/{len(flagged)} corredor-sentido "
        f"con tipico < {TIPICO_FRAC:.0%} de la mediana del resto"
    )
    stats = patch_tv_parquet(flagged)
    print(stats)
    detect_aforo_otros_range()


if __name__ == "__main__":
    run()
