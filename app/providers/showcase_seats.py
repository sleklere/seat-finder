"""Showcase seat availability via the authenticated purchase flow
(entradas.todoshowcase.com, ASP.NET WebForms). See docs/research.md § Fase 2.

Flow state lives in the server-side ASP.NET session, so the whole 2-request
flow runs under a global lock — never in parallel. We stop at butacas.aspx:
no seat is ever selected, so no hold is created.
"""
import asyncio
import os
import re
from pathlib import Path

import httpx

BASE = "https://entradas.todoshowcase.com"
LOGIN_URL = f"{BASE}/ingresar.aspx"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126 Safari/537.36"
    ),
}
SEATS_TTL = 15 * 60  # served stale-while-revalidate (see cache.swr)

_HIDDEN_RE = re.compile(r'name="(__[A-Z_]+[a-zA-Z]*)"[^>]*value="([^"]*)"')
# Seat inputs carry the coords in `title` and the state in `src="img/<state>.jpg"`.
# Three title schemes exist in the wild, all "<row>-<seat>" (row first):
#   F/A rooms:      title="F<row>-A<seat>"     e.g. F1-A14  (Obsesión, cinema 11)
#   lettered rooms: title="<row letter>-<seat>" e.g. A-21    (La Odisea, cinema 18)
#   numeric rooms:  title="<row>-<seat>"        e.g. 5-12    (La Odisea, cinema 12)
_SEAT_RE = re.compile(r'<input type="image"[^>]*title="([^"]+)"[^>]*src="img/(\w+)\.jpg"')
_SEAT_FA_RE = re.compile(r'^F(\d+)-A(\d+)$')
_SEAT_RC_RE = re.compile(r'^([A-Za-z]+|\d+)-(\d+)$')  # row (letters or digits)-seat
_QUANTITY_RE = re.compile(
    r'<select name="([^"]*(?:cboTickQuantity|cboPromQuantity|cboSuperQuantity)[^"]*)"'
)

_client: httpx.AsyncClient | None = None
_lock = asyncio.Lock()


def _credentials() -> tuple[str, str]:
    """From env vars (docker: env_file) or the project's .env file."""
    email, password = os.environ.get("email"), os.environ.get("password")
    if email and password:
        return email, password
    env_path = Path(__file__).parents[2] / ".env"
    env = {}
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k] = v
    return env["email"], env["password"]


# --- pure parsing helpers ----------------------------------------------------

def parse_hidden_fields(html: str) -> dict[str, str]:
    """ASP.NET hidden form fields (__VIEWSTATE etc.)."""
    return dict(_HIDDEN_RE.findall(html))


def is_logged_in(html: str) -> bool:
    """The account label links to resumen.aspx when logged in, ingresar.aspx
    when not. (Note: 'cerrar.aspx' appears in a JS snippet on EVERY page,
    including the login one, so it can't be used as the signal.)"""
    return "resumen.aspx" in html


def _row_to_int(row: str) -> int:
    """Letter row label to 1-based index (A→1 … Z→26, AA→27). Numeric passthrough."""
    if row.isdigit():
        return int(row)
    n = 0
    for ch in row:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def parse_seat_page(html: str) -> list[tuple[int, int, str]]:
    """[(row, seat, state)] from butacas.aspx, rows as 1-based ints. Supports both
    the numeric (F<row>-A<seat>) and lettered (<row letter>-<seat>) title schemes.
    States: AvSeat (free), SoldSeat / NotAvSeat / SelSeat (taken/blocked),
    HandSeat (wheelchair)."""
    seats = []
    for title, state in _SEAT_RE.findall(html):
        m = _SEAT_FA_RE.match(title) or _SEAT_RC_RE.match(title)
        if m:
            seats.append((_row_to_int(m.group(1)), int(m.group(2)), state))
    return seats


def middle_rows(rows: list[int]) -> set[int]:
    """Middle third of the sorted row numbers, at least 3 rows (or all if fewer)."""
    n = len(rows)
    if n <= 3:
        return set(rows)
    third = n // 3
    lo, hi = third, n - third
    if hi - lo < 3:
        lo = max(0, n // 2 - 1)
        hi = min(n, lo + 3)
    return set(rows[lo:hi])


SEAT_CELL = 14  # px per seat in the rendered map

_STATE_CLASS = {
    "AvSeat": "av", "SoldSeat": "sold", "NotAvSeat": "notav",
    "SelSeat": "sel", "HandSeat": "hand",
}


def render_seat_map_svg(seats: list[tuple[int, int, str]]) -> str:
    """Server-side SVG of the auditorium. Row 1 sits nearest the screen (top); the
    middle-third rows (the 'good seats') get a highlight band. Seats keep their real
    numbers as x, so aisles and the room shape show through. Colors live in
    style.css (.seat-*) — this only emits structure, so it stays theme-agnostic
    and unit-testable."""
    if not seats:
        return ""
    rows = sorted({r for r, _, _ in seats})
    min_seat = min(s for _, s, _ in seats)
    max_seat = max(s for _, s, _ in seats)
    c = SEAT_CELL
    pad_x, top = 24, 26  # room for row labels / screen bar
    cols = max_seat - min_seat + 1
    w = pad_x + cols * c + 4
    h = top + len(rows) * c + 4
    row_y = {r: top + i * c for i, r in enumerate(rows)}
    p = [
        f'<svg class="seat-map" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'xmlns="http://www.w3.org/2000/svg">',
        f'<rect class="screen" x="{pad_x}" y="6" width="{cols * c}" height="10" rx="3"/>',
        f'<text class="screen-label" x="{pad_x + cols * c // 2}" y="14" '
        f'text-anchor="middle">PANTALLA</text>',
    ]
    mid = middle_rows(rows)
    if mid:
        lo = min(row_y[r] for r in mid)
        hi = max(row_y[r] for r in mid) + c
        p.append(f'<rect class="mid-band" x="0" y="{lo}" width="{w}" height="{hi - lo}"/>')
    for row, seat, state in seats:
        x = pad_x + (seat - min_seat) * c
        cls = _STATE_CLASS.get(state, "sold")
        p.append(
            f'<rect class="seat seat-{cls}" x="{x}" y="{row_y[row]}" '
            f'width="{c - 2}" height="{c - 2}" rx="2"/>'
        )
    for r in rows:
        p.append(
            f'<text class="row-label" x="{pad_x - 6}" y="{row_y[r] + c - 3}" '
            f'text-anchor="end">{r}</text>'
        )
    p.append("</svg>")
    return "".join(p)


def seat_summary(seats: list[tuple[int, int, str]]) -> dict | None:
    """{free, total, mid_free, mid_total}; HandSeat excluded from all counts."""
    regular = [s for s in seats if s[2] != "HandSeat"]
    if not regular:
        return None
    mid = middle_rows(sorted({row for row, _, _ in regular}))
    free = [s for s in regular if s[2] == "AvSeat"]
    return {
        "free": len(free),
        "total": len(regular),
        "mid_free": sum(1 for row, _, _ in free if row in mid),
        "mid_total": sum(1 for row, _, _ in regular if row in mid),
    }


# --- authenticated fetch ------------------------------------------------------

async def _login(client: httpx.AsyncClient) -> None:
    resp = await client.get(LOGIN_URL)
    email, password = _credentials()
    data = {
        **parse_hidden_fields(resp.text),
        "ctl00$Contenido$txtIdOrMail": email,
        "ctl00$Contenido$txtpass": password,
        "__EVENTTARGET": "ctl00$Contenido$btnGet",
        "__EVENTARGUMENT": "",
    }
    resp = await client.post(LOGIN_URL, data=data)
    if not is_logged_in(resp.text):
        raise RuntimeError("Showcase login failed")


async def fetch_seat_page(filmid: str, perf: str, cinema: str, date: str, show: str) -> str:
    """Run the purchase flow up to butacas.aspx and return its HTML.
    Logs in lazily on first use and re-logs in if the session expired."""
    global _client
    async with _lock:
        if _client is None:
            _client = httpx.AsyncClient(headers=HEADERS, follow_redirects=True, timeout=30)

        url = (
            f"{BASE}/showcase/pelicula.aspx"
            f"?filmid={filmid}&perf={perf}&cinema={cinema}&date={date}&show={show}"
        )
        resp = await _client.get(url)
        if not is_logged_in(resp.text):
            await _login(_client)
            resp = await _client.get(url)

        # entradas.aspx: ask for exactly 1 regular ticket, everything else 0.
        quantities = _QUANTITY_RE.findall(resp.text)
        ticket = next((q for q in quantities if "cboTickQuantity" in q), None)
        if ticket is None:
            raise RuntimeError("ticket selector not found (unexpected page)")
        data = {
            **parse_hidden_fields(resp.text),
            **{q: "0" for q in quantities},
            ticket: "1",
            "__EVENTTARGET": "ctl00$Contenido$btnContinue",
            "__EVENTARGUMENT": "",
        }
        resp = await _client.post(str(resp.url), data=data)
        return resp.text
