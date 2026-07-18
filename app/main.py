"""FastAPI app: routes + htmx fragments."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import cache
from app.filters import (
    filter_by_radius,
    filter_by_time,
    filter_by_zone,
    humanize_age,
    is_past,
    now_ar,
)
from app.merge import MergedMovie, merge_movies, normalize_title
from app.providers import cinemark, showcase, showcase_seats


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await client.aclose()


app = FastAPI(title="seat-finder", lifespan=lifespan)

BASE_DIR = Path(__file__).parent
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")

CHAIN_ERROR_MSGS = {
    "cinemark": "Cinemark no respondió; mostrando solo Showcase.",
    "showcase": "Showcase no respondió; mostrando solo Cinemark.",
}

ZONAS = [
    ("", "Todas"),
    ("cerca", "Cerca mío"),
    ("caba", "CABA"),
    ("gba-norte", "GBA Norte"),
    ("gba-sur", "GBA Sur"),
    ("gba-oeste", "GBA Oeste"),
    ("interior", "Interior"),
]
RADIOS_KM = (5, 10, 20, 50)
TIME_OPTIONS = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]

client = httpx.AsyncClient(timeout=15, follow_redirects=True)


# --- data helpers -----------------------------------------------------------

async def _cinemark_movies_raw() -> dict:
    return await cache.get_or_fetch(
        "cinemark:movies", cinemark.MOVIES_TTL, lambda: cinemark.fetch_movies(client)
    )


async def _cinemark_theaters() -> dict[str, str]:
    raw = await cache.get_or_fetch(
        "cinemark:theaters", cinemark.THEATERS_TTL, lambda: cinemark.fetch_theaters(client)
    )
    return cinemark.parse_theaters(raw)


async def _showcase_home() -> str:
    return await cache.get_or_fetch(
        "showcase:home", showcase.MOVIES_TTL, lambda: showcase.fetch_home(client)
    )


async def get_billboard() -> tuple[list[MergedMovie], list[str]]:
    """Merged billboard + list of user-facing error messages per failed chain."""
    cm_raw, sc_html = await asyncio.gather(
        _cinemark_movies_raw(), _showcase_home(), return_exceptions=True
    )
    errors = []
    cm_movies = []
    sc_movies = []
    if isinstance(cm_raw, BaseException):
        errors.append(CHAIN_ERROR_MSGS["cinemark"])
    else:
        cm_movies = cinemark.parse_movies(cm_raw)
    if isinstance(sc_html, BaseException):
        errors.append(CHAIN_ERROR_MSGS["showcase"])
    else:
        sc_movies = showcase.parse_movies(sc_html)
    return merge_movies(cm_movies, sc_movies), errors


async def _cinemark_showtimes(movie_id: str) -> list:
    movies_raw, theaters = await asyncio.gather(_cinemark_movies_raw(), _cinemark_theaters())
    slug = next(
        (m["slug"] for m in movies_raw.get("data", []) if m["corporateId"] == movie_id),
        movie_id,
    )
    raw = await cache.get_or_fetch(
        f"cinemark:showtimes:{movie_id}",
        cinemark.SHOWTIMES_TTL,
        lambda: cinemark.fetch_showtimes(client, movie_id, list(theaters.keys())),
    )
    return cinemark.parse_showtimes(raw, theaters, slug)


async def _showcase_showtimes(film_id: str) -> list:
    raw = await cache.get_or_fetch(
        f"showcase:tree:{film_id}", showcase.TREE_TTL, lambda: showcase.fetch_tree(client, film_id)
    )
    return showcase.parse_tree(raw, film_id)


async def get_showtimes(cm_id: str | None, sc_id: str | None) -> tuple[list, list[str]]:
    """All showtimes for a movie across chains + per-chain error messages."""
    tasks = {}
    if cm_id:
        tasks["cinemark"] = _cinemark_showtimes(cm_id)
    if sc_id:
        tasks["showcase"] = _showcase_showtimes(sc_id)
    results = await asyncio.gather(*tasks.values(), return_exceptions=True)
    showtimes = []
    errors = []
    for chain, result in zip(tasks.keys(), results):
        if isinstance(result, BaseException):
            errors.append(CHAIN_ERROR_MSGS[chain])
        else:
            showtimes.extend(result)
    return showtimes, errors


def _showtimes_context(
    showtimes: list,
    cm_id: str | None,
    sc_id: str | None,
    fechas: list[str] | None,
    orden: str,
    desde: str | None = None,
    hasta: str | None = None,
    zona: str = "",
    lat: float | None = None,
    lon: float | None = None,
    radio: float = 10,
) -> dict:
    """Template context for _showtimes.html: filters, date tabs, rows grouped by
    day. Dates are multi-select; with none picked we default to the first day."""
    if zona == "cerca" and lat is not None and lon is not None:
        showtimes = filter_by_radius(showtimes, lat, lon, radio)
    elif zona and zona != "cerca":
        showtimes = filter_by_zone(showtimes, zona)
    showtimes = filter_by_time(showtimes, desde, hasta)

    dates = sorted({s.date for s in showtimes})
    selected = [d for d in dates if d in (fechas or [])]
    if not selected:
        selected = dates[:1]
    sel_set = set(selected)

    def sort_key(s):
        if orden == "disponibilidad":
            return (s.occupancy is None, -(s.occupancy.free_ratio if s.occupancy else 0))
        return s.time

    groups = [
        {"date": d, "rows": sorted((s for s in showtimes if s.date == d), key=sort_key)}
        for d in selected
    ]

    params = {
        "cm": cm_id or "",
        "sc": sc_id or "",
        "fecha": selected,
        "orden": orden,
        "desde": desde or "",
        "hasta": hasta or "",
        "zona": zona,
        "lat": lat if lat is not None else "",
        "lon": lon if lon is not None else "",
        "radio": radio,
    }

    def qs(**overrides) -> str:
        merged = {**params, **overrides}
        items = []
        for k, v in merged.items():
            if isinstance(v, list):
                items.extend((k, x) for x in v if x != "")
            elif v != "":
                items.append((k, v))
        return urlencode(items)

    def qs_toggle_date(d: str) -> str:
        new = [x for x in selected if x != d] if d in sel_set else [*selected, d]
        return qs(fecha=new)

    now = now_ar()

    return {
        "dates": dates,
        "selected_dates": sel_set,
        "groups": groups,
        "qs_toggle_date": qs_toggle_date,
        "is_past": lambda s: is_past(s.date, s.time, now),
        "orden": orden,
        "cm": cm_id or "",
        "sc": sc_id or "",
        "desde": desde or "",
        "hasta": hasta or "",
        "zona": zona,
        "lat": params["lat"],
        "lon": params["lon"],
        "radio": radio,
        "zonas": ZONAS,
        "radios": RADIOS_KM,
        "time_options": TIME_OPTIONS,
        "qs": qs,
    }


# --- routes -----------------------------------------------------------------

@app.get("/")
async def index(request: Request):
    movies, errors = await get_billboard()
    both = [m for m in movies if m.cinemark_id and m.showcase_id]
    hero = next((m for m in both if m.recommended), None) or (
        both[0] if both else (movies[0] if movies else None)
    )
    return templates.TemplateResponse(
        request, "index.html", {"movies": movies, "errors": errors, "hero": hero}
    )


@app.get("/buscar")
async def buscar(request: Request, q: str = ""):
    movies, errors = await get_billboard()
    q_norm = normalize_title(q)
    if q_norm:
        movies = [m for m in movies if q_norm in normalize_title(m.title)]
    return templates.TemplateResponse(
        request, "_movies.html", {"movies": movies, "errors": errors}
    )


@app.get("/pelicula")
async def pelicula(
    request: Request,
    cm: str | None = None,
    sc: str | None = None,
    fecha: list[str] | None = Query(None),
    orden: str = "hora",
    desde: str | None = None,
    hasta: str | None = None,
    zona: str = "",
    lat: float | None = None,
    lon: float | None = None,
    radio: float = 10,
):
    if not cm and not sc:
        raise HTTPException(status_code=400, detail="Falta cm o sc")
    movies, _ = await get_billboard()
    movie = next(
        (
            m for m in movies
            if (cm and m.cinemark_id == cm) or (sc and m.showcase_id == sc)
        ),
        None,
    )
    showtimes, errors = await get_showtimes(cm, sc)
    ctx = _showtimes_context(showtimes, cm, sc, fecha, orden, desde, hasta, zona, lat, lon, radio)
    ctx.update({
        "movie": movie,
        "title": movie.title if movie else "Película",
        "errors": errors,
    })
    return templates.TemplateResponse(request, "movie.html", ctx)


@app.get("/funcion/butacas")
async def butacas(
    request: Request, filmid: str, perf: str, cinema: str, date: str, show: str,
    t: str | None = None, force: bool = False,
):
    # `t` (HH:MM) lets us skip the ~5s flow for a showtime that already started.
    base = {
        "filmid": filmid, "perf": perf, "cinema": cinema,
        "date": date, "show": show, "t": t or "",
    }
    if t and is_past(date, t, now_ar()):
        return templates.TemplateResponse(
            request, "_butacas.html", {**base, "finished": True}
        )

    async def fetch():
        html = await showcase_seats.fetch_seat_page(filmid, perf, cinema, date, show)
        seats = showcase_seats.parse_seat_page(html)
        if not seats:
            raise RuntimeError("no seats parsed")
        return seats

    summary, svg, age, refreshing = None, "", None, False
    try:
        seats, age, refreshing = await cache.swr(
            f"showcase:seats:{perf}", showcase_seats.SEATS_TTL, fetch, force=force
        )
        summary = showcase_seats.seat_summary(seats)
        svg = showcase_seats.render_seat_map_svg(seats)
    except Exception:  # login/flow/parse failure: degrade, never 500
        pass
    return templates.TemplateResponse(
        request, "_butacas.html",
        {**base, "s": summary, "svg": svg,
         "age_label": humanize_age(age), "refreshing": refreshing},
    )


@app.get("/pelicula/funciones")
async def funciones(
    request: Request,
    cm: str | None = None,
    sc: str | None = None,
    fecha: list[str] | None = Query(None),
    orden: str = "hora",
    desde: str | None = None,
    hasta: str | None = None,
    zona: str = "",
    lat: float | None = None,
    lon: float | None = None,
    radio: float = 10,
):
    if not cm and not sc:
        raise HTTPException(status_code=400, detail="Falta cm o sc")
    showtimes, errors = await get_showtimes(cm, sc)
    ctx = _showtimes_context(showtimes, cm, sc, fecha, orden, desde, hasta, zona, lat, lon, radio)
    ctx["errors"] = errors
    return templates.TemplateResponse(request, "_showtimes.html", ctx)
