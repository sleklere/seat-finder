"""Showcase provider: billboard scraped from todoshowcase.com, showtimes from
the public voyalcine.net API. No public occupancy data in the MVP.
"""
import re

import httpx
from bs4 import BeautifulSoup

from app.models import Movie, Showtime

HOME_URL = "https://www.todoshowcase.com/"
API_BASE = "https://api.voyalcine.net"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
}

MOVIES_TTL = 15 * 60
TREE_TTL = 5 * 60

# (lat, lon, zone) per venue, keyed by ewaveId — the API exposes no coords.
# Coords geocoded via Nominatim (approximate, shopping-level precision).
# IMAX Theatre shares Norcenter's ewaveId (3204) so it inherits its location.
VENUES: dict[int, tuple[float, float, str]] = {
    3200: (-34.6389, -58.5802, "gba-oeste"),  # Showcase Haedo
    3202: (-31.3804, -64.2139, "interior"),   # Showcase Cordoba (Villa Cabrera)
    3204: (-34.5152, -58.5238, "gba-norte"),  # Showcase Norcenter (+ IMAX)
    3206: (-34.5535, -58.4533, "caba"),       # Showcase Belgrano
    3208: (-34.7251, -58.2556, "gba-sur"),    # Showcase Quilmes
    3210: (-32.9280, -60.6679, "interior"),   # Showcase Rosario
    3220: (-31.3060, -64.2550, "interior"),   # Showcase Villa Allende
}

_FILMID_RE = re.compile(r"pelicula(?:/|\?filmid=)(\d+)\b")


async def fetch_home(client: httpx.AsyncClient) -> str:
    resp = await client.get(HOME_URL, headers=HEADERS)
    resp.raise_for_status()
    return resp.text


async def fetch_tree(client: httpx.AsyncClient, film_id: str) -> dict:
    resp = await client.get(f"{API_BASE}/films/{film_id}/tree/showcase", headers=HEADERS)
    resp.raise_for_status()
    return resp.json()


def parse_movies(html: str) -> list[Movie]:
    """Parse current and legacy movie cards from the homepage; dedupe by filmid."""
    soup = BeautifulSoup(html, "html.parser")
    movies: dict[str, Movie] = {}
    for box in soup.select("a.tarjeta, .boxfilm"):
        if box.name == "a":
            link = box
            title = box.select_one(".tarjeta-titulo")
        else:
            title = link = box.select_one(".titulo-pelicula h2 a")
        if title is None or not title.get_text(strip=True):
            continue
        m = _FILMID_RE.search(link.get("href", ""))
        if not m:
            continue
        film_id = m.group(1)
        if film_id in movies:
            continue
        img = box.select_one(".afiche img, .afiche-pelicula img")
        poster = (
            img["src"] if img and img.get("src")
            else f"https://static.voyalcine.net/Uploads/i{film_id}.jpg"
        )
        movies[film_id] = Movie(
            chain="showcase",
            id=film_id,
            title=title.get_text(strip=True),
            poster_url=poster,
        )
    return list(movies.values())


def parse_tree(data: dict, film_id: str) -> list[Showtime]:
    showtimes = []
    for date, cinemas in data.get("days", {}).items():
        for cinema in cinemas:
            cinema_id = cinema["id"]
            lat, lon, zone = VENUES.get(cinema.get("ewaveId"), (None, None, None))
            for fmt in cinema.get("formats", []):
                show_id = fmt.get("showId", "")
                for perf in fmt.get("performances", []):
                    # "N 01:00" = late-night session; strip the "N " prefix.
                    time = perf["showTime"].removeprefix("N ")
                    buy_url = (
                        "https://entradas.todoshowcase.com/showcase/pelicula.aspx"
                        f"?filmid={film_id}&perf={perf['performanceId']}"
                        f"&cinema={cinema_id}&date={date}&show={show_id}"
                    )
                    showtimes.append(
                        Showtime(
                            chain="showcase",
                            theater=cinema["name"],
                            room=None,
                            date=date,
                            time=time,
                            format=fmt.get("formatDescription", ""),
                            language=None,
                            occupancy=None,
                            buy_url=buy_url,
                            zone=zone,
                            lat=lat,
                            lon=lon,
                        )
                    )
    return showtimes
