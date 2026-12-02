from src.etl.siniestralidad import (
    COMUNA_NUM_RE,
    fold_comuna,
    normalize_comuna,
)


def test_fold_mojibake_belen_a_belen():
    assert fold_comuna("BelÃ©n") == "belen"
    assert fold_comuna("Belén") == "belen"
    assert fold_comuna("La AmÃ©rica") == "la america"


def test_belen_va_a_comuna_16():
    parsed = normalize_comuna("BelÃ©n")
    assert parsed == (16, "Belen", "comuna")
    assert normalize_comuna("Belén") == (16, "Belen", "comuna")


def test_patron_numerico_tesis():
    assert COMUNA_NUM_RE.match("comuna 16").group(1) == "16"
    assert COMUNA_NUM_RE.match("Com. 07").group(1) == "7"
    assert COMUNA_NUM_RE.match("C.16").group(1) == "16"
    assert COMUNA_NUM_RE.match("16").group(1) == "16"
    assert normalize_comuna("Comuna 16") == (16, "Belen", "comuna")
    assert normalize_comuna("C.05") == (5, "Castilla", "comuna")


def test_doce_de_octubre_no_cae_en_comuna_12():
    assert normalize_comuna("12 de octubre") == (6, "Doce de Octubre", "comuna")
    assert normalize_comuna("Doce de Octubre") == (6, "Doce de Octubre", "comuna")


def test_cinco_corregimientos():
    assert normalize_comuna("Corregimiento de San CristÃ³bal") == (
        60,
        "San Cristobal",
        "corregimiento",
    )
    assert normalize_comuna("San Sebastian de Palmitas") == (
        50,
        "San Sebastian de Palmitas",
        "corregimiento",
    )
    assert normalize_comuna("Corregimiento de Altavista") == (70, "Altavista", "corregimiento")
    assert normalize_comuna("San Antonio de Prado") == (
        80,
        "San Antonio de Prado",
        "corregimiento",
    )
    assert normalize_comuna("Santa Elena") == (90, "Santa Elena", "corregimiento")


def test_no_normaliza_vacios():
    assert normalize_comuna(None) is None
    assert normalize_comuna("no encontrado") is None
    assert normalize_comuna("") is None
