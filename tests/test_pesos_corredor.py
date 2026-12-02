import pandas as pd
from shapely.geometry import LineString, box
import geopandas as gpd

from src.spatial.pesos_corredor import (
    MIN_SHARE,
    SAN_JUAN_AXIS,
    build_pesos,
    compare_vs_manual,
    intersect_comunas,
    is_noise_name,
    match_all_axes,
    match_names,
    normalize_via_name,
    physical_axis,
    search_keys,
    via_token,
)


def test_physical_axis_agrupa_calzadas_mismo_eje():
    assert physical_axis("Calle 44 - San Juan Calzada Norte") == SAN_JUAN_AXIS
    assert physical_axis("Calle 44 - San Juan Calzada Sur") == SAN_JUAN_AXIS
    assert physical_axis("Avenida San Juan") == SAN_JUAN_AXIS
    assert physical_axis("Calle 52 Av La Playa Calzada norte") == "Calle 52 Av La Playa"
    assert physical_axis("Calle 52 Av La Playa Calzada sur") == "Calle 52 Av La Playa"
    assert physical_axis("Av Oriental Calzada este") == "Av Oriental"
    assert physical_axis("Av Oriental Calzada oeste") == "Av Oriental"
    assert physical_axis("Avenida Oriental") == "Avenida Oriental"
    assert physical_axis("Avenida Ferrocarril Calzada este") == "Avenida Ferrocarril"
    assert physical_axis("Calle 58 Av Oriental Calzada norte") == "Calle 58 Av Oriental"
    assert physical_axis("Girardot") == "Girardot"
    assert physical_axis("Carrera 43 - Girardot") == "Carrera 43 - Girardot"


def test_normalize_expande_av_y_quita_sentido():
    assert normalize_via_name("Av. El Poblado >(S)") == "avenida el poblado"
    assert normalize_via_name("Av. San Juan >Oriente") == "avenida san juan"
    assert normalize_via_name("Av. Oriental >(N)") == "avenida oriental"
    assert search_keys("Calle 46 - Bombona") == ["calle 46 bombona", "bombona"]
    assert "calle 46" not in search_keys("Calle 46 - Bombona")
    assert normalize_via_name("Av. Nutibara >NorOccidente") == "avenida nutibara"
    assert via_token("carrera 64c") == ("carrera", "64c")
    assert via_token("carrera 64") == ("carrera", "64")


def test_match_exacto_luego_fuzzy_no_cruza_numeros():
    names = [
        "Av. El Poblado >(S)",
        "Av. El Poblado >(N)",
        "Calle 46",
        "Calle 46A",
        "Avenida 80",
        "Avenida 33",
        "Glorieta San Juan - 80",
        "Salida a Autopista Sur",
        "Autopista Sur",
        "Regional Oriental",
    ]
    poblado = match_names(["avenida el poblado"], names)
    assert {h["sigmov_nombre"] for h in poblado} == {"Av. El Poblado >(S)", "Av. El Poblado >(N)"}
    assert all(h["metodo"] == "exacto" for h in poblado)

    bombona = match_names(["calle 46 bombona", "bombona"], names)
    assert bombona == []
    pichincha = match_names(
        ["calle 48 pichincha", "pichincha"],
        names + ["Calle 48 / Pichincha"],
    )
    assert {h["sigmov_nombre"] for h in pichincha} == {"Calle 48 / Pichincha"}

    av80 = match_names(["avenida 80"], names)
    assert {h["sigmov_nombre"] for h in av80} == {"Avenida 80"}

    sur = match_names(["autopista sur"], names)
    assert {h["sigmov_nombre"] for h in sur} == {"Autopista Sur"}
    assert is_noise_name("Glorieta San Juan - 80")
    assert is_noise_name("Salida a Autopista Sur")


def test_alias_oficial_regional_si_no_hay_exacto():
    hits = match_names(
        ["avenida regional"],
        ["Regional Oriental", "Vía Distribuidora Calzada Oriental"],
        aliases=("Regional Oriental",),
    )
    assert [h["sigmov_nombre"] for h in hits] == ["Regional Oriental"]
    assert hits[0]["metodo"] == "alias_oficial"


def test_sin_match_no_se_descarta_en_silencio():
    canon = pd.DataFrame(
        {
            "canonical_name": ["Calle Fantasma", "Avenida El Poblado"],
            "eje_fisico": ["Calle Fantasma", "Avenida El Poblado"],
        }
    )
    matches, sin_g = match_all_axes(canon, ["Av. El Poblado >(S)"])
    assert "Avenida El Poblado" in set(matches["corredor_canonico"])
    assert "Calle Fantasma" in set(sin_g["corredor_canonico"])
    assert "sin_nombre_candidato" in set(sin_g["motivo"])


def test_intersecta_y_descarta_cruces_menores_a_5pct():
    # Linea de 1000 m: 900 m en comuna 10, 50 m en 14, 50 m fuera.
    line = LineString([(0, 0), (1000, 0)])
    comunas = gpd.GeoDataFrame(
        {
            "comuna_codigo": [10, 14],
            "comuna": ["La Candelaria", "El Poblado"],
            "geometry": [box(-10, -10, 900, 10), box(900, -10, 940, 10)],
        },
        crs="EPSG:9377",
    )
    shares = intersect_comunas(line, comunas, min_share=MIN_SHARE)
    assert list(shares["comuna_codigo"]) == [10]
    assert shares["length_share"].iloc[0] == 0.9
    assert shares["length_km_total"].iloc[0] == 1.0
    assert shares["length_km_en_comuna"].iloc[0] == 0.9


def test_build_pesos_y_qa_reporta_discrepancia_sin_corregirla():
    matches = pd.DataFrame(
        {
            "corredor_canonico": ["Avenida El Poblado", "Avenida El Poblado"],
            "sigmov_nombre": ["Av. El Poblado >(S)", "Av. El Poblado >(N)"],
        }
    )
    # 80% comuna 10, 20% comuna 14. Manual decia Poblado (14).
    segments = gpd.GeoDataFrame(
        {
            "nombre": ["Av. El Poblado >(S)", "Av. El Poblado >(N)"],
            "geometry": [
                LineString([(0, 0), (800, 0)]),
                LineString([(0, 1), (800, 1)]),
            ],
        },
        crs="EPSG:9377",
    )
    comunas = gpd.GeoDataFrame(
        {
            "comuna_codigo": [10, 14],
            "comuna": ["La Candelaria", "El Poblado"],
            "geometry": [box(-10, -10, 640, 10), box(640, -10, 1000, 10)],
        },
        crs="EPSG:9377",
    )
    pesos, sin_g = build_pesos(matches, segments, comunas)
    assert sin_g.empty
    assert set(pesos["comuna_codigo"]) == {10, 14}
    dominant = pesos.sort_values("length_share", ascending=False).iloc[0]
    assert dominant["comuna_codigo"] == 10

    manual = pd.DataFrame(
        {
            "corredor": ["Avenida El Poblado"],
            "comuna": ["El Poblado"],
            "comuna_codigo": [14],
            "incluir": [1],
        }
    )
    qa = compare_vs_manual(pesos, manual, {"Avenida El Poblado": "Avenida El Poblado"})
    assert qa["coincide"].iloc[0] == 0
    assert int(qa["comuna_codigo_dominante"].iloc[0]) == 10
    assert int(qa["comuna_codigo_manual"].iloc[0]) == 14
