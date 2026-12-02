import json
from pathlib import Path

import pytest

from src.figures.prisma_conteos import cargar_conteos, validar_conteos

CONFIG = Path(__file__).resolve().parents[1] / "config" / "prisma_conteos.json"


def test_el_724_sale_del_archivo_de_configuracion():
    conteos = cargar_conteos(CONFIG)
    assert conteos["n_texto_completo"] == 724
    validar_conteos(conteos)
    assert conteos["n_evaluados"] - conteos["n_texto_completo"] == conteos["n_solo_titulo"]


def test_sin_archivo_el_diagrama_no_inventa_el_724(tmp_path: Path):
    missing = tmp_path / "no_esta.json"
    with pytest.raises(FileNotFoundError, match="724"):
        cargar_conteos(missing)


def test_un_conteo_incoherente_falla(tmp_path: Path):
    payload = json.loads(CONFIG.read_text(encoding="utf-8"))
    payload["n_texto_completo"] = 1
    path = tmp_path / "roto.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="texto completo"):
        validar_conteos(cargar_conteos(path))
