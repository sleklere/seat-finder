import json
from pathlib import Path

from app.providers.cinemark import parse_movies, parse_showtimes, parse_theaters

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def test_parse_movies_filters_showing_now():
    movies = parse_movies(load("cinemark_movies.json"))
    assert len(movies) == 2  # fixture has 3; one is COMING_SOON
    ids = {m.id for m in movies}
    assert ids == {"109144", "110136"}
    m = next(m for m in movies if m.id == "110136")
    assert m.chain == "cinemark"
    assert m.title == "OBSESIÓN"
    assert m.poster_url == "https://cdn.cinemark.com.ar/content/posters/HO00012289.jpg"


def test_parse_theaters():
    theaters = parse_theaters(load("cinemark_theaters.json"))
    assert set(theaters) == {"103", "2015", "734", "104", "732"}
    abasto = theaters["103"]
    assert abasto.name == "Abasto"
    assert abasto.lat == -34.603
    assert abasto.lon == -58.4108


def test_parse_theaters_zones():
    theaters = parse_theaters(load("cinemark_theaters.json"))
    assert theaters["103"].zone == "caba"  # city CABA
    assert theaters["2015"].zone == "gba-sur"  # Alto Avellaneda
    assert theaters["104"].zone == "gba-norte"  # Unicenter
    assert theaters["732"].zone == "interior"  # Mendoza


def test_parse_showtimes_timezone_quirk():
    # sessionDateTime carries a fake Z: "22:50Z" is actually 22:50 local time.
    theaters = parse_theaters(load("cinemark_theaters.json"))
    showtimes = parse_showtimes(load("cinemark_showtimes.json"), theaters, "obsesion")
    first = showtimes[0]
    assert first.time == "22:50"
    assert first.date == "2026-07-13"
    assert first.buy_url == "https://www.cinemark.com.ar/pelicula/obsesion"


def test_parse_showtimes_late_night_uses_display_date():
    # Late-night session: sessionDateTime is past midnight but sessionDisplayDate
    # keeps the "cinema day"; we follow sessionDisplayDate.
    theaters = parse_theaters(load("cinemark_theaters.json"))
    showtimes = parse_showtimes(load("cinemark_showtimes.json"), theaters, "obsesion")
    late = showtimes[1]
    assert late.time == "00:40"
    assert late.date == "2026-07-17"
    assert late.occupancy is not None
    assert late.occupancy.status == "LOW"
    assert late.occupancy.free_ratio == 12 / 250


def test_parse_showtimes_occupancy_absent():
    theaters = parse_theaters(load("cinemark_theaters.json"))
    showtimes = parse_showtimes(load("cinemark_showtimes.json"), theaters, "obsesion")
    no_occ = showtimes[2]
    assert no_occ.occupancy is None
    assert no_occ.theater == "Abasto"  # theaterId 103 resolved to name
    assert no_occ.language == "CAST"
    # theater zone/coords propagated to the showtime
    assert no_occ.zone == "caba"
    assert no_occ.lat == -34.603
    assert no_occ.lon == -58.4108


def test_parse_showtimes_unknown_theater_falls_back_to_id():
    showtimes = parse_showtimes(load("cinemark_showtimes.json"), {}, "obsesion")
    assert showtimes[0].theater == "730"
    assert showtimes[0].zone is None
    assert showtimes[0].lat is None
