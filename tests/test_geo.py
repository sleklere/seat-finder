from app.filters import filter_by_radius, filter_by_zone
from app.geo import haversine_km
from app.models import Showtime

OBELISCO = (-34.6037, -58.3816)
ABASTO = (-34.603, -58.4108)
UNICENTER = (-34.5088, -58.5238)


def st(theater: str, zone: str | None = None, coords: tuple | None = None) -> Showtime:
    lat, lon = coords if coords else (None, None)
    return Showtime(
        chain="cinemark", theater=theater, date="2026-07-14", time="20:00",
        format="2D", buy_url="http://x", zone=zone, lat=lat, lon=lon,
    )


def test_haversine_known_distance():
    # Obelisco → Abasto: ~2.7 km
    d = haversine_km(*OBELISCO, *ABASTO)
    assert 2.4 < d < 3.0


def test_filter_by_zone():
    shows = [st("Abasto", zone="caba"), st("Unicenter", zone="gba-norte"), st("X", zone=None)]
    assert [s.theater for s in filter_by_zone(shows, "caba")] == ["Abasto"]
    assert [s.theater for s in filter_by_zone(shows, "gba-norte")] == ["Unicenter"]


def test_filter_by_radius():
    shows = [
        st("Abasto", coords=ABASTO),        # ~2.7 km from Obelisco
        st("Unicenter", coords=UNICENTER),  # ~17 km from Obelisco
        st("SinCoords"),                    # no coords: dropped
    ]
    near = filter_by_radius(shows, *OBELISCO, radius_km=5)
    assert [s.theater for s in near] == ["Abasto"]
    assert 2.4 < near[0].distance_km < 3.0

    wider = filter_by_radius(shows, *OBELISCO, radius_km=20)
    assert [s.theater for s in wider] == ["Abasto", "Unicenter"]
