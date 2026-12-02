import pytest

from src.utils.config import RAW_DATA_DIR, REPO_ROOT, require_raw_data_dir


def test_raw_data_dir_fuera_del_repo_si_esta_definido():
    if RAW_DATA_DIR is None:
        pytest.skip("RAW_DATA_DIR no está definido; los crudos no vienen en esta copia.")
    repo = REPO_ROOT.resolve()
    try:
        RAW_DATA_DIR.relative_to(repo)
        inside = True
    except ValueError:
        inside = False
    assert not inside


def test_raw_ausente_falla_con_mensaje_claro():
    if RAW_DATA_DIR is not None and RAW_DATA_DIR.is_dir():
        assert any(RAW_DATA_DIR.iterdir())
        return
    with pytest.raises(FileNotFoundError, match="RAW_DATA_DIR"):
        require_raw_data_dir()


def test_repo_layout():
    expected = [
        REPO_ROOT / "data" / "interim",
        REPO_ROOT / "data" / "processed",
        REPO_ROOT / "src" / "etl",
        REPO_ROOT / "src" / "spatial",
        REPO_ROOT / "src" / "features",
        REPO_ROOT / "src" / "modeling",
        REPO_ROOT / "src" / "utils",
        REPO_ROOT / "reports" / "figures",
        REPO_ROOT / "reports" / "tables",
        REPO_ROOT / "tests",
        REPO_ROOT / "config" / "prisma_conteos.json",
    ]
    missing = [str(p) for p in expected if not p.exists()]
    assert not missing, missing


def test_env_example_documenta_raw_sin_ruta_de_usuario():
    text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "RAW_DATA_DIR=" in text
    assert "C:\\Users" not in text
    assert "OneDrive" not in text
