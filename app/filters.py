"""Pure showtime filters (time range, zone, radius) — testable without HTTP."""
from datetime import datetime, timedelta, timezone

from app.geo import haversine_km
from app.models import Showtime

# America/Argentina/Buenos_Aires is UTC-3 year-round (no DST).
AR_TZ = timezone(timedelta(hours=-3))


def now_ar() -> datetime:
    """Current local time in Argentina (tz-aware)."""
    return datetime.now(AR_TZ)


def is_past(date: str, time: str, now: datetime) -> bool:
    """True if a showtime's date (YYYY-MM-DD) + time (HH:MM) is strictly before
    `now` (a tz-aware AR datetime). Malformed input is treated as not-past so we
    never hide a showtime on a parsing glitch. Trasnoche note: the tree strips the
    'N ' prefix, so a 01:00 late-night show is compared against the calendar date
    the tree filed it under — good enough; edge cases around midnight may misjudge."""
    try:
        dt = datetime.strptime(f"{date} {time}", "%Y-%m-%d %H:%M").replace(tzinfo=now.tzinfo)
    except ValueError:
        return False
    return dt < now


def humanize_age(seconds: float | None) -> str:
    """Human 'freshness' label in es-AR: 'recién' (<1 min), 'hace N min', 'hace N h'.
    None (no cached value) -> ''."""
    if seconds is None:
        return ""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "recién"
    if minutes < 60:
        return f"hace {minutes} min"
    return f"hace {minutes // 60} h"


def time_in_range(time: str, desde: str | None, hasta: str | None) -> bool:
    """HH:MM lexicographic comparison. If desde > hasta the range crosses
    midnight (e.g. 22:00-02:00) and matches time >= desde OR time <= hasta.
    Empty/None bounds mean no limit on that side."""
    if desde and hasta and desde > hasta:
        return time >= desde or time <= hasta
    return (not desde or time >= desde) and (not hasta or time <= hasta)


def filter_by_time(showtimes: list[Showtime], desde: str | None, hasta: str | None) -> list[Showtime]:
    return [s for s in showtimes if time_in_range(s.time, desde, hasta)]


def filter_by_zone(showtimes: list[Showtime], zone: str) -> list[Showtime]:
    return [s for s in showtimes if s.zone == zone]


def filter_by_radius(
    showtimes: list[Showtime], lat: float, lon: float, radius_km: float
) -> list[Showtime]:
    """Keep showtimes within radius_km of (lat, lon), attaching distance_km.
    Showtimes without coords are dropped (distance unknown)."""
    out = []
    for s in showtimes:
        if s.lat is None or s.lon is None:
            continue
        d = haversine_km(lat, lon, s.lat, s.lon)
        if d <= radius_km:
            out.append(s.model_copy(update={"distance_km": d}))
    return out
