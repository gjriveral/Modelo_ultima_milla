import pandas as pd

from src.modeling.particion import (
    CODIGO_BELEN,
    CODIGO_LAURELES,
    splits_sin_fuga,
    splits_una_comuna,
)


def _panel():
    filas = []
    for codigo, n in ((10, 4), (8, 4), (14, 3), (11, 3), (16, 3)):
        for i in range(n):
            filas.append({"comuna_codigo": codigo, "anio": 2024, "mes": i + 1})
    return pd.DataFrame(filas)


def test_belen_y_laureles_salen_en_el_mismo_pliegue():
    splits = splits_sin_fuga(_panel())
    assert [nombre for nombre, _, _ in splits] == [
        "la_candelaria",
        "villa_hermosa",
        "el_poblado",
        "belen_laureles",
    ]
    gemelas = splits[-1]
    codigos = set(_panel().iloc[gemelas[2]]["comuna_codigo"])
    assert codigos == {CODIGO_BELEN, CODIGO_LAURELES}
    train_codigos = set(_panel().iloc[gemelas[1]]["comuna_codigo"])
    assert CODIGO_BELEN not in train_codigos
    assert CODIGO_LAURELES not in train_codigos


def test_la_particion_de_una_comuna_separa_a_las_gemelas():
    splits = splits_una_comuna(_panel())
    assert len(splits) == 5
    for _, train, test in splits:
        assert len(set(train) & set(test)) == 0
    pruebas = [set(_panel().iloc[test]["comuna_codigo"]) for _, _, test in splits]
    assert {CODIGO_BELEN} in pruebas
    assert {CODIGO_LAURELES} in pruebas
