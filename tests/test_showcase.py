import json
from pathlib import Path

from app.providers.showcase import parse_movies, parse_tree

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_movies_dedupes_by_filmid():
    html = (FIXTURES / "showcase_home.html").read_text()
    movies = parse_movies(html)
    # fixture has 4 cards but "La Odisea" (5875) appears twice
    assert len(movies) == 3
    by_id = {m.id: m for m in movies}
    assert set(by_id) == {"5735", "5875", "5845"}
    assert by_id["5735"].title == "Obsesión"
    assert by_id["5845"].title == "Spider-Man: un nuevo día"
    assert by_id["5735"].chain == "showcase"
    assert by_id["5735"].poster_url == "https://static.voyalcine.net/Uploads/i5735.jpg"


def test_current_card_excludes_format_and_rating_from_title():
    html = """<a class="tarjeta" href="/pelicula/6137/avengers-doomsday">
 <span class="etiquetas formatos">
  <span class="etiqueta manual etiqueta-infinity-vision">
   Infinity Vision
  </span>
 </span>
 <span class="afiche">
  <img alt="" decoding="async" fetchpriority="high" height="356" loading="eager" src="https://static.voyalcine.net/Uploads/i6137.jpg" width="240"/>
  <span class="calificacion">
   SP
  </span>
 </span>
 <span class="tarjeta-titulo">
  Avengers: doomsday
 </span>
</a>"""
    movie, = parse_movies(html)
    assert movie.id == "6137"
    assert movie.title == "Avengers: doomsday"
    assert movie.poster_url == "https://static.voyalcine.net/Uploads/i6137.jpg"


def test_parse_tree():
    tree = json.loads((FIXTURES / "showcase_tree.json").read_text())
    showtimes = parse_tree(tree, "5735")
    assert len(showtimes) == 7
    first = showtimes[0]
    assert first.chain == "showcase"
    assert first.theater == "Showcase Haedo"
    assert first.date == "2026-07-14"
    assert first.time == "19:50"
    assert first.format == "2D-Subtitulado"
    assert first.occupancy is None
    # venue zone/coords from the hardcoded VENUES map (keyed by ewaveId)
    assert first.zone == "gba-oeste"
    assert first.lat == -34.6389
    norcenter = next(s for s in showtimes if s.theater == "Showcase Norcenter")
    assert norcenter.zone == "gba-norte"
    assert first.buy_url == (
        "https://entradas.todoshowcase.com/showcase/pelicula.aspx"
        "?filmid=5735&perf=433886&cinema=11&date=2026-07-14&show=86652A"
    )


def test_parse_tree_late_night_prefix_stripped():
    tree = json.loads((FIXTURES / "showcase_tree.json").read_text())
    showtimes = parse_tree(tree, "5735")
    late = next(s for s in showtimes if "433888" in s.buy_url)
    assert late.time == "01:00"  # "N 01:00" → "01:00"


def test_parse_tree_no_days():
    tree = json.loads((FIXTURES / "showcase_tree_empty.json").read_text())
    assert parse_tree(tree, "5861") == []
