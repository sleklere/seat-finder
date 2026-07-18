from app.merge import merge_movies, normalize_title
from app.models import Movie


def cm(id: str, title: str, poster: str | None = "cm.jpg") -> Movie:
    return Movie(chain="cinemark", id=id, title=title, poster_url=poster)


def sc(id: str, title: str, poster: str | None = "sc.jpg") -> Movie:
    return Movie(chain="showcase", id=id, title=title, poster_url=poster)


def test_normalize_title():
    assert normalize_title("OBSESIÓN") == "obsesion"
    assert normalize_title("  Moana (2026)  ") == "moana 2026"
    assert normalize_title("Spider-Man: un nuevo día") == "spider man un nuevo dia"


def test_merge_exact_match_ignoring_accents_and_case():
    merged = merge_movies([cm("110136", "OBSESIÓN")], [sc("5735", "Obsesión")])
    assert len(merged) == 1
    m = merged[0]
    assert m.cinemark_id == "110136"
    assert m.showcase_id == "5735"
    assert m.poster_url == "cm.jpg"  # cinemark poster wins


def test_merge_containment_match():
    merged = merge_movies([cm("109303", "MOANA (2026)")], [sc("5800", "Moana")])
    assert len(merged) == 1
    assert merged[0].cinemark_id == "109303"
    assert merged[0].showcase_id == "5800"


def test_merge_unmatched_kept_and_both_chains_first():
    merged = merge_movies(
        [cm("1", "SOLO CINEMARK"), cm("2", "EN AMBAS")],
        [sc("10", "En Ambas"), sc("11", "Solo Showcase")],
    )
    assert len(merged) == 3
    assert merged[0].cinemark_id == "2" and merged[0].showcase_id == "10"
    remaining = {(m.cinemark_id, m.showcase_id) for m in merged[1:]}
    assert remaining == {("1", None), (None, "11")}


def test_merge_prefers_showcase_poster_when_cinemark_missing():
    merged = merge_movies([cm("1", "Peli", poster=None)], [sc("10", "Peli")])
    assert merged[0].poster_url == "sc.jpg"
