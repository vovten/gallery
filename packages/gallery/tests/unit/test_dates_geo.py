"""Birth dates and the place gazetteer maths."""


def test_parse_birth_accepts_the_shapes_people_type(app):
    assert app.parse_birth("14.05.1962") == "1962-05-14"
    assert app.parse_birth("14/05/1962") == "1962-05-14"
    assert app.parse_birth("14,05,1962") == "1962-05-14"
    assert app.parse_birth("1962.05.14") == "1962-05-14"
    assert app.parse_birth("1962-05-14") == "1962-05-14"


def test_parse_birth_without_a_year(app):
    assert app.parse_birth("14.05") == "--05-14"
    assert app.parse_birth("05-14") == "--05-14"


def test_parse_birth_rejects_nonsense(app):
    assert app.parse_birth("") == ""
    assert app.parse_birth("   ") == ""
    assert app.parse_birth("вчера") is None
    assert app.parse_birth("14") is None
    assert app.parse_birth("32.05") is None
    assert app.parse_birth("14.13") is None
    assert app.parse_birth("14.05.1700") is None


def test_city_radius_grows_with_population(app):
    assert app.city_radius(1_000_000) == app.CITY_SPRAWL_KM
    assert app.city_radius(app.CITY_BIG) == app.CITY_MID_KM
    assert app.city_radius(5000) == app.CITY_MAX_KM


def test_dist_km_one_degree_of_latitude(app):
    assert round(app._dist_km(0, 0, 0, 1), 1) == 111.2
    assert app._dist_km(55.0, 73.0, 55.0, 73.0) == 0.0
