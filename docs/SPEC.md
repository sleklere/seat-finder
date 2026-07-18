# seat-finder — Spec MVP

App web para buscar funciones de cine en Cinemark/Hoyts y Showcase (Argentina) y ver
cuáles tienen mejor disponibilidad de butacas. Todo on-demand con cache TTL; nunca
crawlear de fondo. Contexto e investigación de endpoints: `docs/research.md`.

## Stack

- Python 3.12, FastAPI, httpx (async), Jinja2, htmx (via CDN), PicoCSS (via CDN).
- Sin base de datos. Cache TTL en memoria (dict + asyncio.Lock).
- pytest para tests de parsers.
- `requirements.txt` (no poetry/uv): fastapi, uvicorn[standard], httpx, jinja2,
  beautifulsoup4. Dev: pytest.

## Convenciones (importantes)

- Código conciso, sin overengineering. Nada de capas extra "por si acaso".
- **Separar fetch de parseo**: los métodos que hacen HTTP son triviales (pedir y
  devolver JSON/HTML crudo); toda la transformación va en funciones puras
  (`parse_*`) testeables sin mocks. Los tests testean SOLO los parsers con fixtures.
- UI en castellano (es-AR). Comentarios/código en inglés.
- Type hints en firmas públicas. Pydantic solo para los modelos normalizados.

## Estructura

```
app/
  main.py              # FastAPI app + rutas + templates
  models.py            # Movie, Theater, Showtime, Occupancy (pydantic)
  cache.py             # get_or_fetch(key, ttl, fetch_fn) async
  merge.py             # matching de películas entre cadenas por título normalizado
  providers/
    cinemark.py        # fetch_* + parse_* + constantes de endpoints
    showcase.py        # idem
  templates/           # base.html, index.html, _movies.html, movie.html, _showtimes.html
  static/style.css     # mínimo; PicoCSS hace el resto
tests/
  fixtures/            # JSON/HTML reales capturados (recortados a lo necesario)
  test_cinemark.py
  test_showcase.py
  test_merge.py
requirements.txt
Dockerfile
docker-compose.yml
README.md              # cómo correr local y con docker (breve)
```

## Modelos normalizados

```python
class Occupancy(BaseModel):
    available: int
    capacity: int
    status: str          # HIGH/MEDIUM/LOW/FULL o equivalente

    @property  # ratio libre 0..1
    def free_ratio(self) -> float: ...

class Movie(BaseModel):
    chain: str           # "cinemark" | "showcase"
    id: str              # cinemark: corporateId; showcase: filmId
    title: str
    poster_url: str | None

class Showtime(BaseModel):
    chain: str
    theater: str         # nombre legible ("Abasto", "Showcase Norcenter")
    room: str | None
    date: str            # YYYY-MM-DD (fecha local de la función)
    time: str            # HH:MM local
    format: str          # "2D", "3D", "XD", "2D-Subtitulado", etc.
    language: str | None # CAST/SUB si se conoce
    occupancy: Occupancy | None   # solo Cinemark en el MVP
    buy_url: str
```

## Provider Cinemark

Base: `https://bff.cinemark.com.ar/api`. SIEMPRE headers
`country: AR` y un User-Agent de browser real.

- `GET /cinema/movies` → cartelera. Campos útiles: `corporateId`, `slug`, `title`,
  `posterUrl`, `status` (`SHOWING_NOW` — filtrar solo estos).
- `GET /cinema/theaters?limit=100` → `data[]: {id, name, city}`. Cachear 1h.
- `GET /cinema/showtimes?movieCorporateId={id}&theater={csv_de_TODOS_los_ids}` →
  verificado: acepta los 24 ids juntos y devuelve todas las fechas futuras.
  Campos por sesión: `theaterId`, `theaterRoom`, `sessionId`, `sessionFormat`,
  `sessionDateTime`, `sessionDisplayDate`, `isLateNightSession`,
  `language.shortName`, `occupation: {availableSeats, capacity, status}`.

**Quirk horario**: `sessionDateTime` viene con `Z` pero ES hora local argentina
(verificado: función de las 22:00 local → `"...T22:00:00.000Z"`). Parsear como
naive/local: `time = sessionDateTime[11:16]`, `date = sessionDisplayDate`.

`buy_url`: `https://www.cinemark.com.ar/pelicula/{slug}` (alcanza para el MVP).

TTLs: movies 15 min, theaters 1h, showtimes 5 min.

## Provider Showcase

- Cartelera: `GET https://www.todoshowcase.com/` (User-Agent de browser). Parsear con
  BeautifulSoup: cards `.boxfilm`, título en `.titulo-pelicula h2 a`, filmid del href
  (`pelicula?filmid=(\d+)`), poster = `https://static.voyalcine.net/Uploads/i{filmId}.jpg`
  (patrón verificado; igualmente tomar el src del `<img>` si está). Dedupe por filmid.
- Funciones: `GET https://api.voyalcine.net/films/{filmId}/tree/showcase` →
  `{id, name, days: {"YYYY-MM-DD": [{id, name, ewaveId, formats: [{formatDescription,
  showId, performances: [{performanceId, showTime}]}]}]}}`.
  - `showTime` puede venir `"N 01:00"` = trasnoche: quitar el prefijo `N `.
- Sin ocupación pública en el MVP → `occupancy = None`.
- `buy_url`: `https://entradas.todoshowcase.com/showcase/pelicula.aspx?filmid={filmId}&perf={performanceId}&cinema={cinemaId}&date={YYYY-MM-DD}&show={showId}`

TTLs: cartelera 15 min, tree 5 min.

## Merge de películas (merge.py)

`normalize_title(s)`: lowercase, sin acentos (unicodedata), solo `[a-z0-9 ]`,
espacios colapsados. Agrupar películas de ambas cadenas cuando el título normalizado
coincide exacto O uno contiene al otro (ej: "moana 2026" vs "moana"). Resultado:
`MergedMovie {title, poster_url, cinemark_id?, showcase_id?}` — preferir poster de
Cinemark. Ordenar dejando primero las que están en ambas cadenas.

## Rutas / UI (htmx)

- `GET /` → página con buscador y la grilla de cartelera unificada (cards con poster,
  título, badges "Cinemark"/"Showcase"). El buscador filtra con
  `hx-get="/buscar" hx-trigger="input changed delay:300ms" hx-target="#movies"`.
- `GET /buscar?q=` → fragmento `_movies.html` (filtra por substring del título
  normalizado; sin q devuelve todo).
- `GET /pelicula?cm={id}&sc={id}` (ambos opcionales, al menos uno) → página de la
  película: título, poster, tabs de fecha (las próximas 7 con funciones), y por
  fecha la lista de funciones de ambas cadenas **ordenada por hora**, cada fila:
  hora, cadena (badge), complejo, sala, formato, idioma, ocupación y link "Comprar".
  - Ocupación (solo cinemark): badge de color según `free_ratio`:
    verde ≥ 0.5 ("muchas libres, N/M"), amarillo ≥ 0.2, rojo < 0.2, gris "agotada"
    si available == 0. Mostrar siempre `N/M` cuando exista.
  - Toggle (link/botón htmx) "ordenar por disponibilidad" que reordena poniendo
    primero mayor `free_ratio` (las sin dato al final).
  - Cambiar de fecha = `hx-get` que devuelve fragmento `_showtimes.html`.
- Errores de upstream: mostrar aviso amigable por cadena ("Showcase no respondió")
  sin romper la otra cadena. `asyncio.gather(..., return_exceptions=True)`.

Diseño: PicoCSS dark, grilla de posters responsive (CSS grid), badges chicos. Nada
elaborado, pero que no parezca roto.

## Docker

- `Dockerfile`: python:3.12-slim, instalar requirements, copiar app, correr
  `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
- `docker-compose.yml`: un servicio `web`, `ports: 8000:8000`, `restart: unless-stopped`.

## Cache

`cache.py`: `async def get_or_fetch(key: str, ttl: int, fetch)` — dict global
`{key: (expires_at, value)}` + lock por key para no duplicar fetches concurrentes.
Suficiente; no usar Redis.

## Tests

- Fixtures: capturar respuestas reales (curl) y recortarlas (2-3 items) a
  `tests/fixtures/*.json` / `.html`.
- Testear: parsers de cada provider (casos: ocupación presente/ausente, trasnoche
  `N `, quirk del timezone, película sin funciones), `normalize_title` y el merge.
- NO testear rutas FastAPI ni el cache (trivialidades).

## Verificación (obligatoria antes de terminar)

1. `pytest` verde.
2. Levantar server y comprobar con curl:
   - `GET /` responde 200 con películas reales de ambas cadenas.
   - `GET /pelicula?...` de una película que esté en ambas cadenas muestra funciones
     reales con badges de ocupación de Cinemark.
3. `docker compose up --build` levanta y sirve `GET /` OK (si docker está disponible;
   si no, dejarlo anotado).
4. Ojo con el volumen: durante el desarrollo pegarle a los endpoints reales pocas
   veces (usar las fixtures para iterar).
