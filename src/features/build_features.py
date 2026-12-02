"""Dataset comuna-mes para el modelo de nivel de servicio.

Target (unica variable objetivo):
  y_p85_congestion = promedio ponderado comunal del p85 de indice_congestion.
  indice_congestion = TV / TV_tipico (src/etl/tiempos_viaje.py).
  p85 por corredor-sentido-mes; se colapsa al eje fisico y luego
  y_{i,t} = sum_c w_{c,i} * p85_{c,t} / sum_c w_{c,i},
  w_{c,i} = length_share (corredores_comuna_pesos.csv).
  Si un eje no tiene dato en t, se excluye; el denominador es la suma
  de los pesos presentes. NO incluye siniestralidad.

Predictoras: aforo (volumen y mix), tasas de siniestros/heridos/muertos
por TPD, precipitacion acumulada y eventos de lluvia intensa, indices
idx_habitat / idx_tejido_social / idx_pobreza de la tesis, rezago
espacial Queen de y en t-1, mes y estacionalidad senoidal.

Antifuga: ninguna predictora es transformacion del target del mismo mes.
El rezago espacial usa y de las vecinas en t-1, no W y_t.

Salidas (nunca bajo RAW_DATA_DIR):
  data/processed/dataset_modelo.parquet
  data/processed/diccionario_variables.csv
  data/processed/features_log.csv
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from src.spatial.esda import queen_weights
from src.spatial.join import load_comunas, resolve_comunas_path
from src.utils.config import PROCESSED_DIR, assert_not_raw_output
from src.utils.etl_log import write_log

PANEL_PATH = PROCESSED_DIR / "comuna_mes_integrado.parquet"
OUT_DATASET = PROCESSED_DIR / "dataset_modelo.parquet"
OUT_DICT = PROCESSED_DIR / "diccionario_variables.csv"
OUT_LOG = PROCESSED_DIR / "features_log.csv"

TARGET = "y_p85_congestion"
TASA_ESCALA = 10_000
UMBRAL_INTENSO_MM = 0.508

ID_COLS = ("comuna", "comuna_codigo", "comuna_tipo", "anio", "mes")
FEATURE_COLS = (
    "tpd_suma",
    "autos_suma",
    "motos_suma",
    "buses_suma",
    "camiones_suma",
    "otros_suma",
    "share_autos",
    "share_motos",
    "share_buses",
    "share_camiones",
    "share_otros",
    "tasa_siniestros",
    "tasa_heridos",
    "tasa_muertos",
    "precip_mm_acum",
    "n_minutos_lluvia_intensa",
    "idx_habitat",
    "idx_tejido_social",
    "idx_pobreza",
    "idx_riesgo_clima",
    "lag_espacial_y",
    "mes",
    "mes_sin",
    "mes_cos",
)
CIRCULAR_FORBIDDEN = frozenset(
    {
        TARGET,
        "indice_congestion",
        "indice_congestion_media",
        "indice_congestion_mediana",
        "indice_congestion_p85",
        "indice_congestion_p85_media",
        "n_corredores_tv",
    }
)

MISSING_PANEL_MSG = (
    "No existe {path}. Ejecuta primero src/spatial/join.py. "
    "No se escribe dataset_modelo.parquet hasta que el panel exista."
)

DICTIONARY: tuple[dict[str, str], ...] = (
    {
        "variable": "comuna",
        "rol": "id",
        "formula": "nombre canonico de la unidad (COMUNAS)",
        "fuente": "panel",
        "unidad": "texto",
        "rezago": "ninguno",
        "nota": "clave territorial",
    },
    {
        "variable": "comuna_codigo",
        "rol": "id",
        "formula": "codigo oficial Medellin (1-16, 50/60/70/80/90)",
        "fuente": "panel",
        "unidad": "entero",
        "rezago": "ninguno",
        "nota": "clave territorial",
    },
    {
        "variable": "comuna_tipo",
        "rol": "id",
        "formula": "comuna | corregimiento",
        "fuente": "panel",
        "unidad": "texto",
        "rezago": "ninguno",
        "nota": "",
    },
    {
        "variable": "anio",
        "rol": "id",
        "formula": "anio calendario de la fila",
        "fuente": "panel",
        "unidad": "anio",
        "rezago": "ninguno",
        "nota": "",
    },
    {
        "variable": "mes",
        "rol": "predictor",
        "formula": "mes calendario en {1,...,12}",
        "fuente": "panel",
        "unidad": "mes",
        "rezago": "ninguno",
        "nota": "estacionalidad (nivel)",
    },
    {
        "variable": TARGET,
        "rol": "target",
        "formula": (
            "y_{i,t} = sum_{c in C_{i,t}} w_{c,i} * Q_{0.85}(TV_{c,s,t} / TV_tipico_{c,s,t}) "
            "/ sum_{c in C_{i,t}} w_{c,i}; "
            "w_{c,i} = length_share del eje fisico c en la comuna i "
            "(corredores_comuna_pesos.csv). "
            "C_{i,t} = ejes con peso en i y p85 observado en t "
            "(sin dato ese mes: se excluye; no se reescalan los demas pesos "
            "salvo dividir por la suma de los presentes). "
            "Equivalente a indice_congestion_p85_media del panel. "
            "NO entra n_siniestros, n_heridos ni n_muertos."
        ),
        "fuente": "tiempos_viaje + corredores_comuna_pesos",
        "unidad": "adimensional (TV/TV tipico)",
        "rezago": "ninguno",
        "nota": "nivel de servicio de movilidad; solo filas con TV",
    },
    {
        "variable": "tpd_suma",
        "rol": "predictor",
        "formula": "sum_k TPD_{k,i,t}  (k = puntos LPR con location_valida en i)",
        "fuente": "aforo",
        "unidad": "vehiculos-dia",
        "rezago": "ninguno",
        "nota": "contemporanea; no se deriva del target",
    },
    {
        "variable": "autos_suma",
        "rol": "predictor",
        "formula": "sum_k autos_{k,i,t}",
        "fuente": "aforo",
        "unidad": "vehiculos-dia",
        "rezago": "ninguno",
        "nota": "composicion (conteo)",
    },
    {
        "variable": "motos_suma",
        "rol": "predictor",
        "formula": "sum_k motos_{k,i,t}",
        "fuente": "aforo",
        "unidad": "vehiculos-dia",
        "rezago": "ninguno",
        "nota": "composicion (conteo)",
    },
    {
        "variable": "buses_suma",
        "rol": "predictor",
        "formula": "sum_k buses_{k,i,t}",
        "fuente": "aforo",
        "unidad": "vehiculos-dia",
        "rezago": "ninguno",
        "nota": "composicion (conteo)",
    },
    {
        "variable": "camiones_suma",
        "rol": "predictor",
        "formula": "sum_k camiones_{k,i,t}",
        "fuente": "aforo",
        "unidad": "vehiculos-dia",
        "rezago": "ninguno",
        "nota": "composicion (conteo)",
    },
    {
        "variable": "otros_suma",
        "rol": "predictor",
        "formula": "sum_k otros_{k,i,t}",
        "fuente": "aforo",
        "unidad": "vehiculos-dia",
        "rezago": "ninguno",
        "nota": "composicion (conteo)",
    },
    {
        "variable": "share_autos",
        "rol": "predictor",
        "formula": "autos_suma / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "aforo",
        "unidad": "proporcion",
        "rezago": "ninguno",
        "nota": "composicion",
    },
    {
        "variable": "share_motos",
        "rol": "predictor",
        "formula": "motos_suma / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "aforo",
        "unidad": "proporcion",
        "rezago": "ninguno",
        "nota": "composicion",
    },
    {
        "variable": "share_buses",
        "rol": "predictor",
        "formula": "buses_suma / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "aforo",
        "unidad": "proporcion",
        "rezago": "ninguno",
        "nota": "composicion",
    },
    {
        "variable": "share_camiones",
        "rol": "predictor",
        "formula": "camiones_suma / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "aforo",
        "unidad": "proporcion",
        "rezago": "ninguno",
        "nota": "composicion",
    },
    {
        "variable": "share_otros",
        "rol": "predictor",
        "formula": "otros_suma / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "aforo",
        "unidad": "proporcion",
        "rezago": "ninguno",
        "nota": "composicion",
    },
    {
        "variable": "tasa_siniestros",
        "rol": "predictor",
        "formula": f"{TASA_ESCALA} * n_siniestros / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "siniestralidad / aforo",
        "unidad": "siniestros por 10000 veh-dia",
        "rezago": "ninguno",
        "nota": "predictor; NO forma parte del target",
    },
    {
        "variable": "tasa_heridos",
        "rol": "predictor",
        "formula": f"{TASA_ESCALA} * n_heridos / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "siniestralidad / aforo",
        "unidad": "heridos por 10000 veh-dia",
        "rezago": "ninguno",
        "nota": "predictor; NO forma parte del target",
    },
    {
        "variable": "tasa_muertos",
        "rol": "predictor",
        "formula": f"{TASA_ESCALA} * n_muertos / tpd_suma  si tpd_suma > 0; NaN en otro caso",
        "fuente": "siniestralidad / aforo",
        "unidad": "muertos por 10000 veh-dia",
        "rezago": "ninguno",
        "nota": "predictor; NO forma parte del target",
    },
    {
        "variable": "precip_mm_acum",
        "rol": "predictor",
        "formula": (
            "precip_mm_media_{i,t} = (1/|E_{i,t}|) * sum_e sum_{minutos en t} max(p1_e, p2_e) "
            "con calidad==1. Media entre estaciones, no la suma (la suma escala con |E|)."
        ),
        "fuente": "pluviometria",
        "unidad": "mm / mes",
        "rezago": "ninguno",
        "nota": "acumulado mensual representativo de la comuna",
    },
    {
        "variable": "n_minutos_lluvia_intensa",
        "rol": "predictor",
        "formula": (
            f"sum_e #{{minutos en t : max(p1_e,p2_e) >= {UMBRAL_INTENSO_MM} mm y calidad==1}}. "
            "Renombrada desde n_eventos_lluvia_intensa: el agregado mensual no permite "
            "reconstruir dias-estacion; este conteo es de minutos, no de dias."
        ),
        "fuente": "pluviometria",
        "unidad": "minutos intensos / mes",
        "rezago": "ninguno",
        "nota": "no es n_dias_lluvia_intensa; umbral tesis 0.508 mm/min",
    },
    {
        "variable": "idx_habitat",
        "rol": "predictor",
        "formula": (
            "indice anual de la tesis (seccion 3.2.4), MinMax de deficit de habitat; "
            "repetido en los 12 meses del anio (supuesto ivc_anual_repetido_en_12_meses)"
        ),
        "fuente": "Tesis/indices_comunas.csv",
        "unidad": "[0,1]",
        "rezago": "ninguno",
        "nota": "NaN si el CSV de tesis aun no esta en RAW_DATA_DIR/Tesis",
    },
    {
        "variable": "idx_tejido_social",
        "rol": "predictor",
        "formula": (
            "indice anual de la tesis (seccion 3.2.4), MinMax de fragilidad del tejido social; "
            "repetido en los 12 meses del anio"
        ),
        "fuente": "Tesis/indices_comunas.csv",
        "unidad": "[0,1]",
        "rezago": "ninguno",
        "nota": "NaN si el CSV de tesis aun no esta en RAW_DATA_DIR/Tesis",
    },
    {
        "variable": "idx_pobreza",
        "rol": "predictor",
        "formula": (
            "indice anual de la tesis (seccion 3.2.4), MinMax de pobreza multidimensional; "
            "repetido en los 12 meses del anio"
        ),
        "fuente": "Tesis/indices_comunas.csv",
        "unidad": "[0,1]",
        "rezago": "ninguno",
        "nota": "NaN si el CSV de tesis aun no esta en RAW_DATA_DIR/Tesis",
    },
    {
        "variable": "idx_riesgo_clima",
        "rol": "predictor",
        "formula": (
            "compuesto anual recalculado desde pluviometria_clean "
            "(media de MinMax de precip_media, precip_p90, precip_std e intensos_media); "
            "el 0.5 fijo del export de la tesis no se usa"
        ),
        "fuente": "data/processed/idx_riesgo_clima_recalculado.parquet",
        "unidad": "[0,1]",
        "rezago": "ninguno",
        "nota": "NaN si el parquet recalculado no cruza el año; no se rellena con 0.5",
    },
    {
        "variable": "lag_espacial_y",
        "rol": "predictor",
        "formula": (
            "lag_espacial_y_{i,t} = (sum_{j in N(i), y_{j,t-1} finito} w_ij * y_{j,t-1}) "
            "/ (sum_{j in N(i), y_{j,t-1} finito} w_ij); "
            "W = Queen fila-estandarizada sobre las 21 unidades; "
            "t-1 = (anio, mes-1) o (anio-1, 12). "
            "Si ningun vecino tiene y en t-1: NaN. No se usa W y_t."
        ),
        "fuente": "y_p85_congestion + Queen",
        "unidad": "adimensional",
        "rezago": "t-1 (espacial)",
        "nota": "evita circularidad contemporanea del rezago espacial",
    },
    {
        "variable": "mes_sin",
        "rol": "predictor",
        "formula": "sin(2 * pi * mes / 12)",
        "fuente": "calendario",
        "unidad": "adimensional",
        "rezago": "ninguno",
        "nota": "estacionalidad ciclica",
    },
    {
        "variable": "mes_cos",
        "rol": "predictor",
        "formula": "cos(2 * pi * mes / 12)",
        "fuente": "calendario",
        "unidad": "adimensional",
        "rezago": "ninguno",
        "nota": "estacionalidad ciclica",
    },
)


def require_panel_path(path: Path | None = None) -> Path:
    target = path or PANEL_PATH
    if not target.exists():
        raise FileNotFoundError(MISSING_PANEL_MSG.format(path=target))
    return target


def _safe_div(num: pd.Series, den: pd.Series) -> pd.Series:
    num_n = pd.to_numeric(num, errors="coerce")
    den_n = pd.to_numeric(den, errors="coerce")
    out = num_n / den_n
    out = out.where(den_n > 0)
    return out


def aforo_features(panel: pd.DataFrame) -> pd.DataFrame:
    """Shares y TPD. En meses con clasificador LPR roto (otros~TPD, autos=0)
    se anulan otros_suma/share_otros y las share_* si no hay categorias
    utilizables; el TPD de volumen se conserva para no tirar la fila.
    """
    out = pd.DataFrame(index=panel.index)
    out["tpd_suma"] = pd.to_numeric(panel["tpd_suma"], errors="coerce")
    for col in ("autos_suma", "motos_suma", "buses_suma", "camiones_suma", "otros_suma"):
        out[col] = pd.to_numeric(panel[col], errors="coerce")
    tpd = out["tpd_suma"]
    tpd_sin_otros = (
        out["autos_suma"].fillna(0)
        + out["motos_suma"].fillna(0)
        + out["buses_suma"].fillna(0)
        + out["camiones_suma"].fillna(0)
    )
    share_otros_raw = _safe_div(out["otros_suma"], tpd)
    amb = out["autos_suma"].fillna(0) + out["motos_suma"].fillna(0) + out["buses_suma"].fillna(0)
    broken = (share_otros_raw >= 0.5) | ((amb <= 0) & (out["otros_suma"].fillna(0) > 0))
    out["share_autos"] = _safe_div(out["autos_suma"], tpd)
    out["share_motos"] = _safe_div(out["motos_suma"], tpd)
    out["share_buses"] = _safe_div(out["buses_suma"], tpd)
    out["share_camiones"] = _safe_div(out["camiones_suma"], tpd)
    out["share_otros"] = share_otros_raw
    # Autos/motos/buses presentes: se puede rearmar TPD y shares sin "otros".
    usable = broken & (amb > 0)
    out.loc[usable, "tpd_suma"] = tpd_sin_otros.loc[usable]
    out.loc[usable, "share_autos"] = _safe_div(out.loc[usable, "autos_suma"], tpd_sin_otros.loc[usable])
    out.loc[usable, "share_motos"] = _safe_div(out.loc[usable, "motos_suma"], tpd_sin_otros.loc[usable])
    out.loc[usable, "share_buses"] = _safe_div(out.loc[usable, "buses_suma"], tpd_sin_otros.loc[usable])
    out.loc[usable, "share_camiones"] = _safe_div(out.loc[usable, "camiones_suma"], tpd_sin_otros.loc[usable])
    # Solo quedan camiones (o nada): el volumen TPD se conserva; las shares no.
    empty_comp = broken & (amb <= 0)
    for col in ("share_autos", "share_motos", "share_buses", "share_camiones"):
        out.loc[empty_comp, col] = np.nan
    out.loc[broken, "otros_suma"] = np.nan
    out.loc[broken, "share_otros"] = np.nan
    return out


def siniestralidad_features(panel: pd.DataFrame) -> pd.DataFrame:
    tpd = pd.to_numeric(panel["tpd_suma"], errors="coerce")
    return pd.DataFrame(
        {
            "tasa_siniestros": _safe_div(panel["n_siniestros"], tpd) * TASA_ESCALA,
            "tasa_heridos": _safe_div(panel["n_heridos"], tpd) * TASA_ESCALA,
            "tasa_muertos": _safe_div(panel["n_muertos"], tpd) * TASA_ESCALA,
        },
        index=panel.index,
    )


def clima_features(panel: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "precip_mm_acum": pd.to_numeric(panel["precip_mm_media"], errors="coerce"),
            "n_minutos_lluvia_intensa": pd.to_numeric(panel["n_eventos_intensos"], errors="coerce"),
        },
        index=panel.index,
    )


def seasonality_features(panel: pd.DataFrame) -> pd.DataFrame:
    mes = pd.to_numeric(panel["mes"], errors="coerce")
    angle = 2.0 * math.pi * mes / 12.0
    return pd.DataFrame(
        {
            "mes": mes,
            "mes_sin": np.sin(angle),
            "mes_cos": np.cos(angle),
        },
        index=panel.index,
    )


def previous_month(anio: int, mes: int) -> tuple[int, int]:
    if mes == 1:
        return anio - 1, 12
    return anio, mes - 1


def spatial_lag_previous(
    frame: pd.DataFrame,
    y_col: str,
    neighbors: dict[int, list[int]],
    weights: dict[int, list[float]],
) -> pd.Series:
    """W y_{t-1}. No usa el target contemporaneo de las vecinas."""
    lookup: dict[tuple[int, int, int], float] = {}
    for row in frame.itertuples(index=False):
        codigo = int(row.comuna_codigo)
        anio = int(row.anio)
        mes = int(row.mes)
        valor = getattr(row, y_col)
        lookup[(codigo, anio, mes)] = float(valor) if pd.notna(valor) else float("nan")

    lags = []
    for row in frame.itertuples(index=False):
        codigo = int(row.comuna_codigo)
        prev_y, prev_m = previous_month(int(row.anio), int(row.mes))
        neigh = neighbors.get(codigo, [])
        wts = weights.get(codigo, [])
        num = 0.0
        den = 0.0
        for node, weight in zip(neigh, wts, strict=True):
            valor = lookup.get((int(node), prev_y, prev_m), float("nan"))
            if np.isfinite(valor) and np.isfinite(weight):
                num += float(weight) * valor
                den += float(weight)
        lags.append(num / den if den > 0 else float("nan"))
    return pd.Series(lags, index=frame.index, name="lag_espacial_y")


def load_indices_tesis() -> tuple[pd.DataFrame | None, str]:
    """Une el export que sí está en el repo. No rellena con constantes.

    Si el export no está, se intenta la ruta cruda y, si tampoco está, se
    devuelve el motivo en lugar de inventar índices.
    """
    from src.features.indices_disponibles import indices_para_panel
    from src.utils.config import EXTERNAL_DIR, PROCESSED_DIR

    export = EXTERNAL_DIR / "indices_comunas_export_pasantia.csv"
    clima = PROCESSED_DIR / "idx_riesgo_clima_recalculado.parquet"
    if export.exists():
        anios = list(range(2022, 2026))
        monthly, avisos = indices_para_panel(export, clima, anios)
        keep = ["comuna_codigo", "anio", "mes", "idx_habitat", "idx_tejido_social", "idx_pobreza"]
        return monthly[keep], " | ".join(avisos)
    try:
        from src.etl.vulnerabilidad import (
            _standardize_columns,
            expand_annual_to_months,
            normalize_indices,
            require_indices_path,
        )

        path = require_indices_path()
    except FileNotFoundError as exc:
        return None, str(exc)
    raw = pd.read_csv(path, encoding="utf-8-sig")
    annual, _reasons = normalize_indices(_standardize_columns(raw))
    if "idx_riesgo_clima" in annual.columns and annual["idx_riesgo_clima"].nunique(dropna=True) <= 1:
        raise ValueError(
            f"{path} trae idx_riesgo_clima constante. No se copia ese valor. "
            "Hace falta data/processed/idx_riesgo_clima_recalculado.parquet."
        )
    monthly = expand_annual_to_months(annual)
    keep = ["comuna_codigo", "anio", "mes", "idx_habitat", "idx_tejido_social", "idx_pobreza"]
    return monthly[keep], str(path)


def attach_target(panel: pd.DataFrame) -> pd.DataFrame:
    out = panel.copy()
    out[TARGET] = pd.to_numeric(out["indice_congestion_p85_media"], errors="coerce")
    return out


def assert_features_not_circular(frame: pd.DataFrame) -> None:
    """Falla si X contiene el target o transformaciones del TV del mismo mes."""
    x_cols = [col for col in FEATURE_COLS if col in frame.columns]
    leaked = [col for col in x_cols if col in CIRCULAR_FORBIDDEN]
    if leaked:
        raise ValueError(f"Predictoras circulares (target o TV del mismo mes): {leaked}")
    if TARGET in x_cols:
        raise ValueError(f"{TARGET} no puede ser predictora")
    for col in ("n_siniestros", "n_heridos", "n_muertos"):
        if col in x_cols:
            raise ValueError(f"{col} no puede entrar al target ni a X en crudo; usar tasas")
    # El rezago espacial no puede coincidir con un W y_t contemporaneo
    # cuando hay al menos un mes previo con vecinos observados.
    if "lag_espacial_y" in frame.columns and TARGET in frame.columns:
        same = frame.loc[frame[TARGET].notna() & frame["lag_espacial_y"].notna()]
        if not same.empty and np.allclose(
            same["lag_espacial_y"].to_numpy(dtype=float),
            same[TARGET].to_numpy(dtype=float),
            equal_nan=True,
        ):
            raise ValueError("lag_espacial_y coincide con y del mismo mes; posible W y_t")


def build_dataset(panel: pd.DataFrame, gdf) -> tuple[pd.DataFrame, dict[str, int]]:
    base = attach_target(panel)
    base["comuna_codigo"] = pd.to_numeric(base["comuna_codigo"], errors="coerce").astype("Int64")
    base["anio"] = pd.to_numeric(base["anio"], errors="coerce").astype("Int64")
    base["mes"] = pd.to_numeric(base["mes"], errors="coerce").astype("Int64")

    feats = pd.concat(
        [
            aforo_features(base),
            siniestralidad_features(base),
            clima_features(base),
            seasonality_features(base),
        ],
        axis=1,
    )
    for col in ("idx_habitat", "idx_tejido_social", "idx_pobreza"):
        feats[col] = pd.to_numeric(base[col], errors="coerce") if col in base.columns else np.nan

    indices, indices_src = load_indices_tesis()
    n_idx = 0
    if indices is not None:
        n_idx = int(indices["idx_habitat"].notna().sum())
        feats = feats.drop(columns=["idx_habitat", "idx_tejido_social", "idx_pobreza"], errors="ignore")
        merged_idx = base[list(ID_COLS)].merge(indices, on=["comuna_codigo", "anio", "mes"], how="left")
        for col in ("idx_habitat", "idx_tejido_social", "idx_pobreza"):
            feats[col] = merged_idx[col].to_numpy()

    from src.utils.config import PROCESSED_DIR as _PROCESSED

    clima_path = _PROCESSED / "idx_riesgo_clima_recalculado.parquet"
    if clima_path.exists():
        clima = pd.read_parquet(clima_path, columns=["comuna_codigo", "anio", "mes", "idx_riesgo_clima"])
        clima["comuna_codigo"] = pd.to_numeric(clima["comuna_codigo"], errors="coerce")
        merged_clima = base[list(ID_COLS)].merge(clima, on=["comuna_codigo", "anio", "mes"], how="left")
        feats["idx_riesgo_clima"] = merged_clima["idx_riesgo_clima"].to_numpy()
        if feats["idx_riesgo_clima"].notna().sum() == 0:
            raise ValueError(f"{clima_path.name} no cruza con el panel. No se rellena con 0.5.")
    else:
        feats["idx_riesgo_clima"] = np.nan
        print(f"AVISO: no está {clima_path}. idx_riesgo_clima queda vacío; no se usa el 0.5 del export.")

    w = queen_weights(gdf)
    neighbors = {int(k): [int(i) for i in v] for k, v in w.neighbors.items()}
    weights = {int(k): [float(i) for i in v] for k, v in w.weights.items()}
    feats["lag_espacial_y"] = spatial_lag_previous(base, TARGET, neighbors, weights)

    out = pd.concat(
        [
            base[list(ID_COLS)].reset_index(drop=True),
            base[[TARGET]].reset_index(drop=True),
            feats.reset_index(drop=True),
        ],
        axis=1,
    )
    out = out.loc[:, ~out.columns.duplicated()]
    ordered: list[str] = []
    seen: set[str] = set()
    for col in (*ID_COLS, TARGET, *FEATURE_COLS):
        if col in out.columns and col not in seen:
            ordered.append(col)
            seen.add(col)
    out = out[ordered]
    assert_features_not_circular(out)

    stats = {
        "filas": int(len(out)),
        "filas_con_target": int(out[TARGET].notna().sum()),
        "filas_con_lag": int(out["lag_espacial_y"].notna().sum()),
        "filas_con_idx": n_idx,
        "indices_tesis": 0 if indices is None else 1,
    }
    if indices is None:
        stats["indices_motivo"] = indices_src
    return out, stats


def write_dictionary(path: Path) -> None:
    frame = pd.DataFrame(list(DICTIONARY))
    frame.to_csv(path, index=False, encoding="utf-8-sig")


def run() -> pd.DataFrame:
    panel_path = require_panel_path()
    comunas_path = resolve_comunas_path()
    print(f"Panel: {panel_path}")
    print(f"Comunas: {comunas_path}")

    panel = pd.read_parquet(panel_path)
    gdf = load_comunas(comunas_path)
    dataset, stats = build_dataset(panel, gdf)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out_path = assert_not_raw_output(OUT_DATASET)
    dict_path = assert_not_raw_output(OUT_DICT)
    dataset.to_parquet(out_path, index=False)
    write_dictionary(dict_path)

    logs = [
        {
            "archivo": panel_path.name,
            "hoja": "comuna_mes",
            "schema": "dataset_modelo",
            "filas_leidas": int(len(panel)),
            "filas_validas": int(stats["filas_con_target"]),
            "filas_descartadas": 0,
            "motivos": {
                "filas_panel": int(stats["filas"]),
                "filas_con_target": int(stats["filas_con_target"]),
                "filas_con_lag_espacial_t_menos_1": int(stats["filas_con_lag"]),
                "indices_tesis_presentes": int(stats["indices_tesis"]),
                "filas_idx_habitat_no_nulo": int(stats["filas_con_idx"]),
                "target_sin_siniestralidad": 1,
                "lag_espacial_usa_t_menos_1": 1,
                "variables_diccionario": int(len(DICTIONARY)),
            },
        }
    ]
    write_log(logs, assert_not_raw_output(OUT_LOG))
    print(
        f"Escrito {out_path} ({len(dataset)} filas, "
        f"target no nulo={stats['filas_con_target']}, "
        f"lag t-1={stats['filas_con_lag']}, "
        f"indices_tesis={stats['indices_tesis']}). "
        f"Diccionario: {dict_path}"
    )
    if stats["indices_tesis"] == 0:
        print("Indices de tesis ausentes: idx_habitat/tejido/pobreza quedan NaN.")
    return dataset


if __name__ == "__main__":
    run()
