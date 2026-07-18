"""Cinemark/Hoyts provider: BFF `bff.cinemark.com.ar`.

Fetchers are thin (just HTTP + json()); all transformation lives in the
parse_* functions so they're testable with plain dicts, no HTTP mocks.
"""
import httpx

from app.models import Movie, Occupancy, Showtime, Theater

BASE_URL = "https://bff.cinemark.com.ar/api"
HEADERS = {
    "country": "AR",
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
}

MOVIES_TTL = 15 * 60
THEATERS_TTL = 60 * 60
SHOWTIMES_TTL = 5 * 60


async def fetch_movies(client: httpx.AsyncClient) -> dict:
    resp = await client.get(f"{BASE_URL}/cinema/movies", headers=HEADERS)
    resp.raise_for_status()
    return resp.json()


async def fetch_theaters(client: httpx.AsyncClient) -> dict:
    resp = await client.get(f"{BASE_URL}/cinema/theaters?limit=100", headers=HEADERS)
    resp.raise_for_status()
    return resp.json()


async def fetch_showtimes(client: httpx.AsyncClient, movie_id: str, theater_ids: list[str]) -> dict:
    theater_csv = ",".join(theater_ids)
    resp = await client.get(
        f"{BASE_URL}/cinema/showtimes",
        params={"movieCorporateId": movie_id, "theater": theater_csv},
        headers=HEADERS,
    )
    resp.raise_for_status()
    return resp.json()


def parse_movies(data: dict) -> list[Movie]:
    """Only SHOWING_NOW movies make it to the unified billboard."""
    movies = []
    for item in data.get("data", []):
        if item.get("status") != "SHOWING_NOW":
            continue
        movies.append(
            Movie(
                chain="cinemark",
                id=item["corporateId"],
                title=item["title"],
                poster_url=item.get("posterUrl"),
                run_time=item.get("runTime"),
                rating=item.get("rating"),
                formats=[f["shortName"] for f in item.get("formats", [])],
                recommended=item.get("recommended", False),
            )
        )
    return movies


# Zone for GBA theaters (API city is just "Buenos Aires"); CABA and Interior
# come straight from the city field.
GBA_ZONES = {
    "Malvinas Argentinas": "gba-norte",
    "Soleil": "gba-norte",
    "Tortugas": "gba-norte",
    "Unicenter": "gba-norte",
    "Alto Avellaneda": "gba-sur",
    "Quilmes": "gba-sur",
    "Temperley": "gba-sur",
    "Moreno": "gba-oeste",
    "Moron": "gba-oeste",
    "San Justo": "gba-oeste",
}


def _zone(name: str, city: str) -> str:
    if city == "CABA":
        return "caba"
    return GBA_ZONES.get(name, "interior")


def parse_theaters(data: dict) -> dict[str, Theater]:
    """Return {theater_id (str): Theater} with zone and coords."""
    theaters = {}
    for t in data.get("data", []):
        tid = str(t["id"])
        theaters[tid] = Theater(
            id=tid,
            name=t["name"],
            zone=_zone(t["name"], t.get("city", "")),
            lat=float(t["latitude"]) if t.get("latitude") else None,
            lon=float(t["longitude"]) if t.get("longitude") else None,
        )
    return theaters


def parse_showtimes(data: dict, theaters: dict[str, Theater], slug: str) -> list[Showtime]:
    """theaters: as returned by parse_theaters. slug: movie slug, for buy_url."""
    showtimes = []
    buy_url = f"https://www.cinemark.com.ar/pelicula/{slug}"
    for item in data.get("data", []):
        theater = theaters.get(str(item["theaterId"]))
        occupation = item.get("occupation")
        occupancy = (
            Occupancy(
                available=occupation["availableSeats"],
                capacity=occupation["capacity"],
                status=occupation["status"],
            )
            if occupation
            else None
        )
        showtimes.append(
            Showtime(
                chain="cinemark",
                theater=theater.name if theater else str(item["theaterId"]),
                room=item.get("theaterRoom"),
                date=item["sessionDisplayDate"],
                # Quirk: sessionDateTime carries a trailing Z but is already local (AR) time.
                time=item["sessionDateTime"][11:16],
                format=item["sessionFormat"],
                language=item.get("language", {}).get("shortName"),
                occupancy=occupancy,
                buy_url=buy_url,
                zone=theater.zone if theater else None,
                lat=theater.lat if theater else None,
                lon=theater.lon if theater else None,
            )
        )
    return showtimes
