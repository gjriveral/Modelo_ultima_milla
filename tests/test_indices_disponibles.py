from pathlib import Path

import pandas as pd

from src.features.indices_disponibles import cargar_export, indices_para_panel


def test_el_clima_constante_no_se_copia(tmp_path: Path):
    path = tmp_path / "indices.csv"
    pd.DataFrame(
        {
            "id_territorio": [10, 10],
            "anio": [2023, 2024],
            "idx_habitat": [0.1, 0.2],
            "idx_tejido_social": [0.3, 0.4],
            "idx_pobreza": [0.5, 0.6],
            "idx_riesgo_clima": [0.5, 0.5],
            "ivc": [0.3, 0.4],
        }
    ).to_csv(path, index=False)
    annual, avisos = cargar_export(path)
    assert annual["idx_riesgo_clima"].isna().all()
    assert annual["idx_habitat"].notna().all()
    assert any("constante" in aviso for aviso in avisos)


def test_el_anio_sin_export_queda_vacio(tmp_path: Path):
    export = tmp_path / "indices.csv"
    pd.DataFrame(
        {
            "id_territorio": [10],
            "anio": [2024],
            "idx_habitat": [0.2],
            "idx_tejido_social": [0.4],
            "idx_pobreza": [0.6],
            "idx_riesgo_clima": [0.5],
            "ivc": [0.4],
        }
    ).to_csv(export, index=False)
    monthly, avisos = indices_para_panel(export, tmp_path / "no_esta.parquet", [2024, 2025])
    y2025 = monthly.loc[monthly["anio"] == 2025, "idx_habitat"]
    y2024 = monthly.loc[monthly["anio"] == 2024, "idx_habitat"]
    assert y2025.isna().all()
    assert y2024.notna().all()
    assert any("2025" in aviso for aviso in avisos)
