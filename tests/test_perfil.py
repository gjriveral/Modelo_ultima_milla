"""Los perfiles de ciudad no prestan las cifras de Medellín."""

from src.cities.perfil import PerfilSinDatos, cargar, listar
from src.spatial.protocolo import plan as plan_protocolo

PROHIBIDO = ("-0.074", "5/21", "137", "SIGMOV", "medellin.gov", "XGBoost")


def test_solo_medellin_tiene_datos():
    perfiles = listar()
    ids = {perfil.id for perfil in perfiles}
    assert ids == {
        "medellin",
        "bogota",
        "cali",
        "barranquilla",
        "bucaramanga",
        "manizales",
        "cartagena",
        "pereira",
    }
    configurados = [perfil.id for perfil in perfiles if perfil.configurado]
    assert configurados == ["medellin"]


def test_plantillas_no_traen_rutas_ni_cifras_de_medellin():
    for perfil in listar():
        if perfil.id == "medellin":
            continue
        texto = (perfil.nota_unidades or "") + (perfil.transicion_descripcion or "")
        for fuente in perfil.fuentes.values():
            assert fuente.ruta is None
            assert fuente.disponible is False
            assert fuente.fuente_en_su_ciudad == ""
        for marca in PROHIBIDO:
            assert marca not in texto


def test_divisiones_verificadas():
    bogota = cargar("bogota")
    assert bogota.tipo_unidad_administrativa == "localidad"
    assert bogota.numero_unidades == 20
    assert bogota.transicion_activa is False

    cali = cargar("cali")
    assert cali.tipo_unidad_administrativa == "mixto"
    assert cali.numero_unidades is None
    assert "22 comunas" in cali.nota_unidades
    assert "localidades" in cali.nota_unidades
    assert cali.transicion_activa is True

    assert cargar("barranquilla").numero_unidades == 5
    bucaramanga = cargar("bucaramanga")
    assert bucaramanga.numero_unidades == 17
    assert "corregimientos" in bucaramanga.nota_unidades

    manizales = cargar("manizales")
    assert manizales.numero_unidades == 18
    assert "11 comunas" in manizales.nota_unidades
    assert "7 corregimientos" in manizales.nota_unidades

    cartagena = cargar("cartagena")
    assert cartagena.numero_unidades == 3
    assert "Histórica y del Caribe Norte" in cartagena.nota_unidades
    assert cartagena.transicion_activa is True
    assert "Concejo" in (cartagena.transicion_descripcion or "")

    pereira = cargar("pereira")
    assert pereira.numero_unidades is None
    assert "2026" in pereira.nota_unidades
    assert "no están confirmados" in pereira.nota_unidades


def test_medellin_lee_sus_rutas_y_la_plantilla_se_niega():
    medellin = cargar("medellin")
    assert medellin.tipo_unidad_administrativa == "comuna"
    assert medellin.numero_unidades == 21
    assert medellin.fuente("limites_administrativos").ruta.endswith("comunas_medellin.geojson")
    assert medellin.fuente("vulnerabilidad_socioeconomica").requerida is False
    assert medellin.fuente("vulnerabilidad_socioeconomica").disponible is True
    texto = plan_protocolo("medellin")
    assert "comuna" in texto
    assert "[0.5, 2.0]" in texto
    try:
        plan_protocolo("bogota")
    except PerfilSinDatos as exc:
        assert "Bogotá" in str(exc)
        assert "plantilla sin datos" in str(exc)
    else:
        raise AssertionError("Bogotá no debe producir un plan con cifras")
