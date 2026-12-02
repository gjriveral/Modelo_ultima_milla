from pathlib import Path

import pandas as pd
import pytest

from src.etl.vulnerabilidad import (
    MISSING_FILE_MSG,
    expand_annual_to_months,
    join_to_panel,
    normalize_indices,
    require_indices_path,
    _standardize_columns,
)


def test_falta_archivo_falla_con_mensaje_claro(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="indices de vulnerabilidad") as exc:
        require_indices_path(tmp_path)
    expected = tmp_path / "Tesis" / "indices_comunas.csv"
    assert str(expected) in str(exc.value)
    assert "No se modifica comuna_mes_integrado.parquet" in str(exc.value)
    assert "{path}" not in str(exc.value)


def test_mensaje_plantilla_documenta_ruta_raw():
    assert "RAW_DATA_DIR/Tesis/indices_comunas.csv" in MISSING_FILE_MSG
    assert "{path}" in MISSING_FILE_MSG


def test_normaliza_unidad_con_logica_de_siniestralidad():
    raw = pd.DataFrame(
        {
            "Comuna": ["Belén", "C.16", "12 de octubre", "no encontrado"],
            "Año": [2023, 2023, 2023, 2023],
            "idx_habitat": [0.1, 0.2, 0.3, 0.4],
            "idx_tejido_social": [0.5, 0.6, 0.7, 0.8],
            "idx_pobreza": [0.2, 0.3, 0.4, 0.5],
            "ivc": [0.3, 0.4, 0.5, 0.6],
        }
    )
    standardized = _standardize_columns(raw)
    annual, reasons = normalize_indices(standardized)
    assert reasons["unidad_no_normalizada"] == 1
    codes = set(annual["comuna_codigo"])
    assert codes == {16, 6}
    belen = annual.loc[annual["comuna_codigo"] == 16]
    assert len(belen) == 1
    assert belen["idx_habitat"].iloc[0] == 0.1


def test_expande_anual_a_12_meses_sin_cambiar_ivc():
    annual = pd.DataFrame(
        {
            "comuna_codigo": [10, 10],
            "comuna": ["La Candelaria", "La Candelaria"],
            "comuna_tipo": ["comuna", "comuna"],
            "anio": [2023, 2024],
            "idx_desempleo": [0.1, 0.2],
            "idx_habitat": [0.3, 0.4],
            "idx_educacion": [0.5, 0.6],
            "idx_riesgo_clima": [0.5, 0.5],
            "idx_pobreza": [0.2, 0.3],
            "idx_tejido_social": [0.4, 0.5],
            "ivc": [0.33, 0.44],
        }
    )
    monthly = expand_annual_to_months(annual)
    assert len(monthly) == 24
    assert list(monthly["mes"].unique()) == list(range(1, 13))
    y2023 = monthly.loc[monthly["anio"] == 2023]
    assert y2023["ivc"].nunique() == 1
    assert float(y2023["ivc"].iloc[0]) == pytest.approx(0.33)
    assert y2023["idx_habitat"].nunique() == 1
    assert y2023["idx_tejido_social"].nunique() == 1
    assert y2023["idx_pobreza"].nunique() == 1


def test_une_al_panel_conservando_indices_separados_e_ivc():
    panel = pd.DataFrame(
        {
            "comuna_codigo": [10, 10, 14],
            "anio": [2023, 2023, 2023],
            "mes": [1, 2, 1],
            "n_siniestros": [5, 7, 1],
        }
    )
    monthly = pd.DataFrame(
        {
            "comuna_codigo": [10, 10],
            "anio": [2023, 2023],
            "mes": [1, 2],
            "idx_desempleo": [0.1, 0.1],
            "idx_habitat": [0.2, 0.2],
            "idx_educacion": [0.3, 0.3],
            "idx_riesgo_clima": [0.5, 0.5],
            "idx_pobreza": [0.4, 0.4],
            "idx_tejido_social": [0.6, 0.6],
            "ivc": [0.35, 0.35],
        }
    )
    out = join_to_panel(panel, monthly)
    assert list(out["n_siniestros"]) == [5, 7, 1]
    assert {"idx_habitat", "idx_tejido_social", "idx_pobreza", "ivc"}.issubset(out.columns)
    candelaria = out.loc[out["comuna_codigo"] == 10]
    assert candelaria["ivc"].notna().all()
    assert candelaria["idx_habitat"].notna().all()
    poblado = out.loc[out["comuna_codigo"] == 14].iloc[0]
    assert pd.isna(poblado["ivc"])
