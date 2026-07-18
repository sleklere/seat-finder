# seat-finder

Buscador de funciones de cine (Cinemark/Hoyts + Showcase AR) con foco en
disponibilidad de butacas. On-demand con cache TTL; refresco en background
permitido pero acotado (ver Convenciones).

- `docs/research.md` — endpoints descubiertos, quirks (timezone falso Z de Cinemark,
  prefijo "N " trasnoche de Showcase), riesgos.
- `docs/SPEC.md` — spec del MVP: estructura, modelos, rutas, tests.

## Convenciones

- Fetch separado de parseo: HTTP trivial, transformación en funciones puras testeables.
- Tests de funciones puras: parsers/merge con fixtures reales, y lógica no trivial
  (`swr` del cache, `is_past`). No testear rutas ni el TTL trivial.
- UI en castellano (es-AR), código y comentarios en inglés. Código conciso.
- Cache: en memoria (`cache.py`). No Redis salvo multi-proceso futuro.
- No pegarle a los endpoints reales al iterar: usar fixtures de `tests/fixtures/`.
- **Refresco en background permitido, pero acotado**: solo funciones ya vistas
  (set caliente), nunca vencidas, con cap+LRU; pool chico de sesiones (2-3). No
  barrer toda la cartelera. (El warmer en sí es Fase 2; hoy hay SWR on-demand.)

## Features implementadas

- MVP: cartelera unificada con merge por título, funciones por fecha con ocupación
  de Cinemark, orden por hora/disponibilidad, htmx + PicoCSS, Docker.
- **Filtro por horario**: params `desde`/`hasta` (HH:MM) en `/pelicula`; soporta
  rango que cruza medianoche (`desde > hasta` → OR). Lógica en `app/filters.py`
  (`time_in_range`), selects de paso 30 min en la barra de filtros.
- **Filtro por ubicación**: zona por complejo (caba / gba-norte / gba-sur /
  gba-oeste / interior). Cinemark: coords del API + mapping GBA hardcodeado en el
  provider; Showcase: `VENUES` hardcodeado por `ewaveId` (coords via Nominatim).
  "Cerca mío": `navigator.geolocation` → params `lat`/`lon`/`radio` (5/10/20/50 km),
  haversine en `app/geo.py`, distancia mostrada junto al complejo.

- **Butacas reales de Showcase** (`providers/showcase_seats.py`): flujo de compra
  autenticado hasta butacas.aspx (sin seleccionar butaca → sin hold), httpx puro.
  Credenciales en `.env` (`email`/`password`; env vars en Docker via `env_file`).
  Login lazy + re-login si vence la sesión (señal: `resumen.aspx` en el HTML —
  ojo: `cerrar.aspx` NO sirve, aparece en un JS de todas las páginas). Lock global:
  el flujo vive en la sesión ASP.NET server-side, no paralelizar (una sesión). El
  flujo son ~5s = 4 renders secuenciales de ASP.NET (medido: pelicula.aspx 1.5s +
  entradas.aspx 2s + POST 0.2s + butacas.aspx 1.4s); no hay atajo por endpoint.
  Fragmento `/funcion/butacas` con chips "libres N/M" + "filas del medio X/Y"
  (tercio medio de filas, mín. 3; HandSeat excluida). Tres esquemas de `title`:
  `F{fila}-A{asiento}`, por letra (`{letra}-{asiento}`, La Odisea/cinema 18) y
  numérico (`{fila}-{asiento}`, cinema 12) — `parse_seat_page` soporta los tres.
- **Mapa visual de butacas** (`render_seat_map_svg`): SVG server-side dentro de un
  `<details>` "ver mapa" en el fragmento; colores por clase CSS (`.seat-*`), banda
  violeta resaltando las filas del medio, barra PANTALLA. X = número real de butaca.
- **Fase 1 velocidad butacas** (2026-07-15): (a) **loading state** — botón "Ver
  butacas" muestra spinner + "buscando…" durante los ~5s (`hx-disabled-elt`, clases
  `.btn-butacas`/`.spinner`). (b) **SWR** — `cache.swr` sirve butacas cacheadas al
  instante y refresca en background si están stale (TTL 15 min); dedupe por key.
  Fragmento muestra "actualizado hace X" + botón **actualizar** (`?force=1`, refetch
  sincrónico). (c) **Descarte de vencidas** — `is_past(date,time,now)` en `filters.py`
  (hora AR, UTC-3): funciones ya empezadas ocultan el botón ("función finalizada") y
  el route no dispara el flujo (necesita `&t=HH:MM` en el hx-get).

## Backlog / ideas

- **Verificar cómo se traen y mapean las filas**: revisar si el orden/mapeo es
  correcto. Dudas concretas: (a) ¿la fila A/1 es la del frente (pegada a PANTALLA)
  o la del fondo? El render asume A=frente=arriba; si está invertido, "filas del
  medio" y la orientación de la pantalla quedan mal. (b) ¿"especial" (HandSeat) es
  realmente silla de ruedas o algo más? (c) validar que el tercio medio dé las
  butacas que uno esperaría a ojo en una sala real.
- **Centrar las filas del mapa**: hoy X = `seat - min_seat`, así las filas cortas
  quedan "tiradas a la izquierda". Investigar cómo centrarlas para que la sala se
  vea como es de verdad (¿centrar cada fila? ¿usar posición real si el HTML la trae?).
- **Butacas reales de Cinemark (mapa visual)** — spec listo en
  `docs/SPEC_cinemark_seats.md` (investigado 2026-07-15). El dato NO está en el BFF
  público (solo ocupación agregada); vive detrás de next-auth vía RSC en
  `www.cinemark.com.ar`. Plan: `providers/cinemark_seats.py` (login next-auth + flujo
  RSC, httpx; Playwright fallback), emitir la misma tupla `(row, seat, state)` y
  reusar `render_seat_map_svg`/`seat_summary` + botón "Ver mapa" en filas Cinemark.
  **Bloqueantes**: requiere cuenta propia; reversear el shape del payload y confirmar
  si ver el mapa crea un hold (store con `flux`/`timers` lo sugiere). Ver research §
  "Seat map de Cinemark".
- **Fase 2: warmer de fondo** para butacas — `asyncio.Task` que refresca el set
  caliente (funciones ya vistas, no vencidas, cap+LRU) con un **pool de 2-3 sesiones**
  logueadas. Paralelo verificado: misma cuenta banca ≥2 sesiones concurrentes, 2
  flujos en paralelo ~1.92x (5.76s vs 11.06s serial). Ver `docs/research.md § Fase 2`.
- Fase 3: deploy (Docker en VPS/fly.io). Riesgo Cloudflare vs IP datacenter.
