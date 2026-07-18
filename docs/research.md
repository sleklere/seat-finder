# seat-finder — Research inicial (2026-07-13)

Objetivo: buscar funciones de una película en Cinemark/Hoyts y Showcase con buenos
asientos disponibles (filas del medio), on demand, sin scrapear toda la cartelera.

## 1. ¿Existe algo similar?

No. Hay agregadores de **horarios** (SensaCine, carteleras de diarios) pero ninguno
agrega **disponibilidad de asientos** entre cadenas. Cada cadena lo muestra recién
adentro de su flujo de compra. El nicho está libre.

## 2. Cómo obtener los datos (verificado con requests reales)

No hace falta scraping de HTML para lo principal: **las dos cadenas tienen APIs JSON
sin autenticación** que alimentan sus webs. Verificado por curl directo (sin browser,
sin Cloudflare challenge, julio 2026).

### Cinemark/Hoyts — `bff.cinemark.com.ar` (la mejor noticia del research)

Web nueva Next.js (`cinemark.com.ar`, ex cinemarkhoyts.com.ar) con un BFF público.
Todas las requests llevan header `country: AR`.

| Endpoint | Qué devuelve |
|---|---|
| `GET /api/cinema/movies` | cartelera completa (slug, corporateId, formatos, idiomas) |
| `GET /api/cinema/movies/slug/{slug}` | detalle de película |
| `GET /api/cinema/theaters?limit=N` | los ~24 complejos, con id, ciudad, lat/lon |
| `GET /api/cinema/showtimes?movieCorporateId={id}&theater={ids,csv}` | funciones |

**Clave**: cada función de showtimes ya incluye ocupación:

```json
"occupation": { "availableSeats": 150, "capacity": 219, "status": "MEDIUM" }
```

Es lo que la web muestra como "Disponibilidad de butacas: Alta/Media/Baja/Completa".
O sea: el filtro grueso "funciones con lugar" sale gratis, sin tocar el mapa de butacas.

- `sessionId`, sala, horario, formato e idioma vienen por función.
- El mapa de butacas por asiento está detrás del checkout (next-auth, requiere login).
  No lo resolvimos en esta fase — ver Fase 2.

### Showcase — `api.voyalcine.net` (plataforma "Voy al Cine")

`todoshowcase.com` es la vidriera; la boletería es `entradas.todoshowcase.com`
(ASP.NET WebForms) que consume un API público:

| Endpoint | Qué devuelve |
|---|---|
| `GET https://api.voyalcine.net/films/{filmId}/tree/showcase` | días → cines → formatos → funciones (performanceId, showTime) |

- Los `filmId` se sacan del HTML de `todoshowcase.com` (links `pelicula?filmid=NNNN`,
  regex simple; único scraping de HTML necesario).
- Cines vienen en el tree (id + `ewaveId`). ~8 complejos.
- **No expone ocupación** por función públicamente.
- El mapa de butacas (`pelicula.aspx?filmid&perf&cinema&date&show`) redirige a login
  (`ingresar.aspx`). Ver Fase 2.

### Mapa de butacas exacto (filas del medio) — Fase 2

Ambas cadenas lo gatean con login. Plan:

1. Crear cuentas propias en ambas.
2. Automatizar con **Playwright** (ya probado: Chromium headless pasa Cloudflare en
   ambos sitios sin fricción) sólo para el paso de seat-map, on demand.
3. Cachear el resultado unos minutos; nunca barrer toda la cartelera.

MVP sin esto: Cinemark ordena por `availableSeats/capacity`; Showcase lista funciones
sin ocupación (o con conteo si Fase 2 avanza).

### Riesgos

- APIs internas no documentadas: pueden cambiar sin aviso o empezar a pedir tokens.
  Mitigación: aislar cada cadena detrás de una interfaz `Provider`.
- Cloudflare por IP de datacenter: al deployar, el BFF podría rebotar requests desde
  la nube aunque hoy funcione desde IP residencial. Mitigación: cache agresivo,
  y si pasa, correr el fetcher en casa (o proxy residencial).
- ToS: zona gris típica de scraping. Uso personal/amigos, volumen mínimo, on demand.

## 3. Backend: Python (FastAPI)

- El proyecto es 90% integración HTTP + normalización de JSON: el ecosistema de
  Python (httpx, Playwright-python, FastAPI) es el más corto para esto.
- Go (chattui) sería viable, pero acá no hay concurrencia/CPU que lo justifique y
  Playwright en Go es tercero. Java: demasiada ceremonia para un MVP de este tamaño.
- Stack: **FastAPI + httpx + Pydantic**, Playwright sólo cuando llegue Fase 2.
  Sin DB al inicio: cache en memoria con TTL (~5 min) alcanza. SQLite si hiciera falta.

## 4. Frontend: htmx + Jinja (server-rendered)

- La UI es: buscar película → elegir fecha/zona → lista de funciones ordenada por
  disponibilidad. Casi sin estado en el cliente → React es overhead acá.
- **FastAPI + Jinja + htmx**: un solo servicio, un solo deploy, cero build de front.
- Si Fase 2 trae mapa de butacas visual, se dibuja server-side (SVG/tabla) y sigue
  alcanzando. Migrar a React después es posible porque el backend ya expone JSON.

## 5. Arquitectura propuesta

```
seat-finder/
  app/
    providers/          # una clase por cadena, misma interfaz
      base.py           # Provider: search_movie(), get_showtimes()
      cinemark.py       # BFF bff.cinemark.com.ar
      showcase.py       # api.voyalcine.net + parse de filmids
    models.py           # Movie, Theater, Showtime, Occupancy (normalizados)
    cache.py            # TTL cache en memoria
    web/                # rutas FastAPI + templates Jinja + htmx
  docs/research.md
```

Modelo normalizado mínimo: `Showtime {chain, movie, theater, room, datetime, format,
language, occupancy?{available, capacity, status}, buy_url}`.

"Buenos asientos" (Fase 2): filas centrales = tercio medio de las filas de la sala,
butacas centrales = mitad central de cada fila; configurable después.

## 6. MVP

1. Buscar película por nombre (match contra ambas carteleras).
2. Elegir cines/fecha (configurable, default: todos los de CABA/GBA... o los tuyos).
3. Lista unificada de funciones; Cinemark ordenado por % de butacas libres.
4. Todo on demand con cache TTL — nunca crawling de fondo.

Fase 2: login + seat-map por Playwright → filtro real "filas del medio".
Fase 3: deploy (Docker en VPS/fly.io) + compartir con amigos.

## Apéndice: comandos de verificación

```bash
# Cinemark: cartelera
curl -s "https://bff.cinemark.com.ar/api/cinema/movies" -H "country: AR"
# Cinemark: funciones con ocupación (Obsesión en Abasto)
curl -s "https://bff.cinemark.com.ar/api/cinema/showtimes?movieCorporateId=110136&theater=103" -H "country: AR"
# Showcase: árbol de funciones de un film
curl -s "https://api.voyalcine.net/films/5735/tree/showcase"
```

Referencias: la web de Cinemark expone la config del BFF en el HTML inicial
(`CLIENT_BFF_BASE_URL`); el endpoint de showtimes y su parámetro `theater` se
capturaron con Playwright interceptando la request real. Showcase: la URL del API
está inline en la página (`op_apiURL`) y la lógica en `templates/vac/js/pelicula.js`.
Proyecto previo relacionado: [InfoCines](https://github.com/ldellisola/InfoCines)
(wrapper .NET de APIs de cines argentinos, hoy desactualizado — la web de Cinemark cambió).

## Fase 2 — Seat map de Showcase (verificado 2026-07-13, con cuenta)

Flujo completo automatizable con httpx (sin browser), cookies de sesión mediante:

1. **Login**: GET `entradas.todoshowcase.com/ingresar.aspx` → tomar `__VIEWSTATE`,
   `__VIEWSTATEGENERATOR`, `__EVENTVALIDATION`. POST al mismo URL con esos campos +
   `ctl00$Contenido$txtIdOrMail`, `ctl00$Contenido$txtpass`,
   `__EVENTTARGET=ctl00$Contenido$btnGet`. Éxito = redirect a `boleteria.aspx` y
   aparece `cerrar.aspx` en el HTML. Credenciales en `.env` (email/password).
2. **Entrar al flujo**: GET `showcase/pelicula.aspx?filmid=&perf=&cinema=&date=&show=`
   (params del tree de voyalcine) → redirige a `entradas.aspx` (selección de entradas).
3. **Pedir 1 entrada**: POST a `entradas.aspx` con hidden fields frescos +
   `ctl00$Contenido$gridPrices$ctl02$cboTickQuantity=1` (promos/supers en 0) +
   `__EVENTTARGET=ctl00$Contenido$btnContinue` → responde `butacas.aspx`.
4. **Parsear butacas**: cada butaca es
   `<input type="image" title="{coords}" src="img/{estado}.jpg">` con
   estados: `AvSeat` libre, `SoldSeat` vendida, `NotAvSeat` no disponible,
   `SelSeat` seleccionada, `HandSeat` silla de ruedas. Regex directo, ~212 butacas.

   **Tres esquemas de `title` según la sala** (verificado 2026-07-13/14), siempre
   `<fila>-<asiento>` (fila primero):
   - F/A: `title="F{fila}-A{asiento}"` — ej. Obsesión, cinema 11.
   - por letra: `title="{letra}-{asiento}"`, fila = letra A..M — ej. La Odisea, cinema 18.
   - numérico: `title="{fila}-{asiento}"` ambos números — ej. La Odisea, cinema 12
     (Rosario); los asientos pueden saltar (1..8, 101..) = pasillo entre bloques.
   `parse_seat_page` soporta los tres (letra→índice A=1…; número passthrough).
   El `lblDiaFuturo` + doble fila de precios (gridPrices) de las funciones de fecha
   futura/preventa NO afecta el parseo de butacas: es solo la grilla de precios en
   entradas.aspx; el flujo llega igual a butacas.aspx con las butacas presentes.

Notas:
- No se reserva nada: sin seleccionar butaca no hay hold. No avanzar más allá de
  butacas.aspx.
- El estado del flujo vive en la sesión ASP.NET server-side → **serializar** los
  fetches de seat map (lock global), no paralelizar dos funciones con la misma sesión.
- Costo: ~2 requests por función consultada (+1 login inicial cacheado) → solo
  on-demand por función + cache TTL.
- "Filas del medio": tercio medio de las filas parseadas (ej. 16 filas → F6-F11).

**No hay atajo por API para las butacas** (verificado 2026-07-14). Medido: cada
request al ewave tarda ~2-4s; el flujo tibio son 2 requests secuenciales
(pelicula.aspx setea el show en sesión → POST devuelve butacas.aspx) ≈ 5s. No se
puede recortar:
- Auth = cookie de sesión `ASP.NET_SessionId` (+ `AWSALB` del LB). NO hay JWT/token
  reusable contra endpoints.
- La API pública `api.voyalcine.net` NO expone butacas ni ocupación (la función solo
  trae `performanceId`/`showTime`).
- butacas.aspx es HTML server-rendered; no hay web-service JSON (ashx/asmx/svc/api)
  detrás ni fetch client-side de asientos.
- Saltear el GET a pelicula.aspx no sirve: `entradas.aspx?params` en sesión fresca
  cae en boleteria.aspx (carrito vacío) — pelicula.aspx es obligatorio.
→ Dentro de UNA sesión no hay atajo: la palanca es **ocultar latencia** + **cachear**.
  Implementado en Fase 1: SWR (sirve stale al instante + refresh en background,
  TTL 15 min) + loading state + descarte de funciones vencidas.

**Paralelismo entre sesiones (verificado 2026-07-15)** — habilita un warmer de fondo:
- La **misma cuenta permite ≥2 sesiones logueadas concurrentes**: el 2do login NO
  invalida la sesión del 1ro (ambas siguen logueadas). Cada sesión = su propio
  `AsyncClient` con su cookie `ASP.NET_SessionId` + su propio login.
- Dos flujos de butacas en sesiones distintas corren **en paralelo**: medido
  **5.76s** (2 funciones a la vez) vs **11.06s** serial → **~1.92x**, casi lineal.
- Desglose del flujo tibio (~5.2s, login ya cacheado): `pelicula.aspx`→302 1.49s +
  `entradas.aspx` 2.07s + POST→302 0.21s + `butacas.aspx` (173KB) 1.44s. Son 4
  renders secuenciales de ASP.NET; el costo es el server del ewave, no la red.
- → Fase 2: pool chico (2-3) de sesiones para paralelizar el warmer. NO acelera un
  click frío individual (siguen ~5s), sí la throughput del set caliente. Cuidado con
  la carga sobre el ewave y el techo de sesiones por cuenta (probado N=2).

## Fase 2 — Seat map de Cinemark (investigado 2026-07-15, SIN cuenta)

Objetivo: el mapa por butaca de Cinemark (hoy solo tenemos la ocupación agregada
`occupation.{availableSeats,capacity,status}` del BFF público). Plan completo en
`docs/SPEC_cinemark_seats.md`. Lo verificado por httpx directo contra el sitio real:

- **El BFF público `bff.cinemark.com.ar` NO tiene butacas.** Solo rutea `/api/cinema/*`
  (movies, movie, movies/slug, theaters, showtimes, formats, locations). Cualquier otra
  ruta da **502** de gateway (no 404) → no es "existe y pide auth", no está ahí.
- **El dato lo sirve el server de Next.js `www.cinemark.com.ar`** con la sesión de
  next-auth, vía **RSC** — no hay route handler JSON propio (`/api/seats`,
  `/api/booking`, `/api/cinema/seats` → 404 de Next). Único route handler no-auth:
  `/api/health` (200).
- **Auth = next-auth provider `credentials`** (`GET /api/auth/providers` lo confirma).
  Reproducible con httpx: (1) `GET /api/auth/csrf` → `csrfToken` + cookie; (2) `POST
  /api/auth/callback/credentials` (form-urlencoded) con `csrfToken/email/password/
  callbackUrl/json=true` — creds inválidas dan **401** (verificado), éxito setea
  `__Secure-next-auth.session-token`; (3) `GET /api/auth/session` refleja el login.
- Rutas del flujo (del bundle): `/compra-entradas`, `/asientos`, `/seats`, `/checkout`,
  `/confiteria`. El store del checkout trae `session/flux/tickets/seats/timers` →
  **sospecha fuerte: entrar a elegir asientos crea una orden con timer de hold**
  (a confirmar con cuenta — es el riesgo bloqueante, ver SPEC §7).
- Aparece cookie Cloudflare `__cfwaitingroom` (waiting room); hoy no bloquea.

→ El camino NO es "un endpoint más del BFF" (como fue `butacas.aspx` en Showcase),
sino **loguearse en next-auth y manejar el flujo RSC de `www.cinemark.com.ar`**
(httpx + parseo del flight; Playwright como fallback). El `sessionId` de cada showtime
del BFF es el identificador de la función para entrar al flujo. Falta reversear con
cuenta real el shape exacto del payload y si se crea hold. Detalle: SPEC de Cinemark.
