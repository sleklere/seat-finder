# seat-finder — Spec: butacas reales de Cinemark (mapa visual)

Objetivo: dar para Cinemark lo mismo que ya existe para Showcase — el **mapa visual
de butacas por asiento** con chips "libres N/M" y "filas del medio X/Y", reusando
`render_seat_map_svg` / `seat_summary` / `middle_rows`. Hoy Cinemark solo muestra la
ocupación **agregada** (`availableSeats`/`capacity`) del BFF público; el mapa por
butaca está detrás del login. Este doc es el plan para conseguir ese dato.

Referencia del equivalente ya hecho: `app/providers/showcase_seats.py` +
`docs/research.md § Fase 2` (Showcase). Este spec lo espeja para Cinemark.

---

## 1. Hallazgos de la investigación (verificado 2026-07-15, SIN cuenta)

Todo por httpx directo contra el sitio real. Lo confirmado:

- **El BFF público (`bff.cinemark.com.ar`) NO tiene las butacas.** Solo rutea
  `/api/cinema/*` (movies, theaters, showtimes, movie, movies/slug, formats,
  locations). Cualquier otra ruta da **502** (gateway), no 404 → no es que "exista y
  pida auth": directamente no está ahí. La ocupación por asiento no sale del BFF.
- **El dato de butacas lo sirve el server de Next.js (`www.cinemark.com.ar`)** con la
  sesión de next-auth, vía **RSC (React Server Components)** — no hay route handler
  JSON (`/api/seats`, `/api/booking`, `/api/cinema/seats` → 404 de Next). El único
  route handler propio no-auth que existe es `/api/health` (200).
- **Auth = next-auth, provider `credentials`** (verificado en `/api/auth/providers`).
  Flujo reproducible con httpx:
  1. `GET https://www.cinemark.com.ar/api/auth/csrf` → `{csrfToken}` + setea cookie
     `__Host-next-auth.csrf-token`.
  2. `POST https://www.cinemark.com.ar/api/auth/callback/credentials`
     (`Content-Type: application/x-www-form-urlencoded`) con
     `csrfToken`, `email`, `password`, `callbackUrl`, `json=true`.
     - Creds inválidas → **401** (verificado). Éxito esperado → setea
       `__Secure-next-auth.session-token` (cookie de sesión JWT).
  3. Requests siguientes van con esa cookie. `GET /api/auth/session` devuelve el
     usuario logueado (con creds; sin login devuelve `{}`).
- **Rutas del flujo de compra** (del bundle): `/compra-entradas`, `/asientos`,
  `/seats`, `/checkout`, `/confiteria`. Todas devuelven 200 (shell SPA) aún sin login;
  el gate real es server-side al pedir el RSC con datos.
- **Cloudflare "waiting room"**: aparece cookie `__cfwaitingroom`. Hoy no bloquea,
  pero bajo carga o desde IP datacenter podría meter cola (ver Riesgos).
- El store del checkout (bundle) tiene `session`, `flux`, `tickets`, `seats`,
  `oldSeats`, **`timers`** y `discountGroups`. La presencia de `flux` (id de orden) y
  `timers` sugiere fuerte que **entrar a elegir asientos crea una orden con timer de
  hold**. A confirmar con cuenta (ver §7, es el riesgo clave).

Conclusión: el camino no es "un endpoint más del BFF" (como fue Showcase con
`butacas.aspx`), sino **loguearse en next-auth y manejar el flujo RSC de
`www.cinemark.com.ar`**. Dos estrategias posibles en §4.

---

## 2. Alcance

**Incluye**: traer el mapa real de una función de Cinemark on-demand, parsearlo a la
misma estructura que Showcase (`list[(row, seat, state)]`), y mostrarlo con el SVG y
los chips ya existentes, detrás de un botón "Ver mapa" en las filas de Cinemark.

**No incluye**: comprar/seleccionar (nunca pasar del paso de ver butacas, para no
dejar holds). Tampoco el warmer de fondo (eso es Fase 2 general del backlog).

---

## 3. Modelo de datos (reutilizado, no se toca)

El contrato de butacas ya es genérico: `list[tuple[int, int, str]]` = `(row, seat,
state)`, `row` 1-based (1 = fila pegada a PANTALLA), `state` en el vocabulario de
`_STATE_CLASS`: `AvSeat` (libre), `SoldSeat`/`NotAvSeat`/`SelSeat` (ocupada/bloqueada),
`HandSeat` (especial). **El provider de Cinemark debe emitir esta misma tupla** para
enchufar sin cambios en `render_seat_map_svg`, `seat_summary`, `middle_rows` y el
fragmento `_butacas.html`.

→ El trabajo real es **mapear el vocabulario de estados de Cinemark** (sus nombres/flags
de asiento: `SpecialSeats`, `CustomSeats`, disponible/ocupado) a esos 5 estados.
Documentar el mapping como un dict, igual que `_STATE_CLASS`.

**Fila/orientación**: aplicar el mismo criterio que Showcase (fila 1 = frente =
PANTALLA arriba). Si el payload de Cinemark trae coordenada/orden de fila explícito,
usarlo; si no, ordenar por el label de fila. Anotar en el código de qué lado quedó la
pantalla (ver también el ítem de backlog "verificar cómo se traen y mapean las filas").

---

## 4. Estrategia de fetch — dos caminos, recomendación

### Camino A (recomendado primero): httpx + RSC, espejando `showcase_seats.py`

Encaja con el proyecto (sin dep pesada nueva, mismo patrón de módulo). Nuevo
`app/providers/cinemark_seats.py`:

- Cliente `httpx.AsyncClient` global con cookie jar, **login lazy + re-login** si la
  sesión venció (señal: `GET /api/auth/session` devuelve `{}` en vez del usuario).
- `_login()`: los 2 pasos de §1 (csrf → callback/credentials). Credenciales de `.env`
  (ver §8).
- Manejar el flujo de compra hasta la pantalla de asientos y **pedir el RSC** de la
  página de asientos (`GET` con header `RSC: 1`, o el `?_rsc=` que use la app) con la
  cookie de sesión, y **parsear el flight payload** para sacar los asientos.
- Como en Showcase, el estado del flujo (orden/`flux`) vive server-side y **no es
  paralelizable con una sola sesión** → `asyncio.Lock` global.

Riesgo de este camino: el payload RSC (flight) es un formato interno y algo frágil.
Mitigación: fixture real recortado + parser puro con regex/estructura acotada, y
degradar a "no disponible" ante cualquier cambio (nunca 500), igual que Showcase.

### Camino B (fallback): Playwright headless

El plan original de `research.md` (Chromium headless pasa Cloudflare, ya probado).
Loguea, navega el flujo, lee el mapa del DOM ya renderizado. Más robusto ante RSC
interno, pero agrega dependencia pesada (browser) y es lo que el proyecto venía
evitando. **Usar solo si A resulta demasiado frágil o si el flujo obliga a JS que no
se puede reproducir con httpx.**

> Decisión: arrancar por A. Si tras el Paso 0 (§9) el flight resulta impracticable,
> cambiar a B — el resto del spec (modelo, UI, cache, ruta) no cambia.

---

## 5. Ruta y UI (htmx)

Espeja el patrón de Showcase en `_showtimes.html` (botón "Ver butacas" →
`hx-get` → fragmento `_butacas.html` con `hx-swap="outerHTML"`), con una diferencia:
**las filas de Cinemark ya muestran la ocupación agregada**. El botón nuevo es un
"Ver mapa" que **agrega** el detalle por butaca (lo que el agregado no da: filas del
medio + mapa visual).

- **Ruta nueva**: `GET /funcion/butacas-cinemark?sessionId={id}&t={HH:MM}` (o reusar
  `/funcion/butacas` con un `chain` param; preferible ruta separada por claridad, el
  fetch es totalmente distinto). Devuelve el fragmento `_butacas.html` **tal cual**
  (ya es agnóstico de cadena: recibe `s` = summary y `svg`).
- **Identificador de función**: Cinemark identifica la sesión con `sessionId` (está en
  cada showtime del BFF, ej. `102242`). Propagarlo al `Showtime` (hoy no se guarda) →
  agregar `session_id: str | None` al modelo `Showtime` y setearlo en
  `cinemark.parse_showtimes` desde `item["sessionId"]`. El botón lo usa en el `hx-get`.
- **Botón** en la rama `s.chain == "cinemark"` de `_showtimes.html`: junto al badge de
  ocupación, un botón chico "Ver mapa" con el mismo loading state que Showcase
  (`btn-butacas`, spinner, `hx-disabled-elt="this"`). Respetar `is_past(s)` para no
  disparar el flujo en funciones ya empezadas.
- **Degradación**: cualquier fallo de login/flujo/parseo → fragmento "no disponible",
  nunca 500 (igual que la ruta de Showcase, ver `main.py:284`).

---

## 6. Cache y concurrencia

- Reusar `cache.swr` (stale-while-revalidate) igual que Showcase: respuesta instantánea
  con posible refresh en background, "actualizado hace X" + botón actualizar
  (`?force=1`). Key: `cinemark:seats:{sessionId}`.
- TTL sugerido 15 min (como Showcase). El mapa cambia poco entre refrescos.
- **Lock global** (una sesión next-auth ↔ un flujo a la vez). Si más adelante se hace
  el warmer, aplicaría el mismo enfoque de pool de sesiones del backlog Fase 2.

---

## 7. Riesgo CLAVE a validar con cuenta: ¿se crea un hold?

En Showcase se verificó que **sin seleccionar butaca no hay hold** (uno se queda en
`butacas.aspx`). En Cinemark, el store con `flux` + `timers` sugiere que **entrar a la
pantalla de asientos podría crear una orden con timer de reserva**. Antes de dejar
esto corriendo hay que confirmar (con la cuenta real):

1. ¿Pedir el mapa de asientos crea una orden/hold? ¿Baja el `availableSeats` del BFF
   mientras la orden está viva?
2. Si crea hold: ¿expira solo (timer)? ¿Se puede cancelar (endpoint de "liberar"/salir
   del flujo) para no ensuciar disponibilidad? ¿Hay un paso previo (ver mapa) que NO
   reserve, y el hold recién ocurre al elegir butaca?

Si resultara que **ver el mapa ya reserva**, hay que: (a) elegir el punto del flujo que
no reserva, o (b) liberar explícitamente al terminar, o (c) reconsiderar la feature.
**Este es bloqueante**: no shippear un flujo que deje reservas colgadas en un cine real.

---

## 8. Credenciales / config

- Crear una cuenta propia en cinemark.com.ar (como se hizo con Showcase).
- Guardar en `.env` con claves separadas de las de Showcase, p.ej.
  `cinemark_email` / `cinemark_password` (Showcase usa `email` / `password`).
  Actualizar `.env.example`. En Docker entran por `env_file` (ya configurado).
- `_credentials()` análogo al de `showcase_seats.py` (env var o `.env` parseado).

---

## 9. Plan de implementación (para el agente)

**Paso 0 — Reversing con cuenta real (bloqueante, hacer primero).** Con la cuenta,
capturar el flujo real navegando cinemark.com.ar con las devtools / mitmproxy:
- Confirmar los pasos exactos: login → cómo se entra al mapa de una `sessionId`
  concreta, qué requests server-side/RSC devuelven las butacas, y su shape.
- Guardar **fixtures reales recortados** en `tests/fixtures/`
  (`cinemark_seatmap.<ext>`, + variantes de sala si hay más de un esquema, como pasó
  con Showcase: F/A, letra, numérico).
- **Responder §7** (hold sí/no) y dejarlo anotado en `research.md`.

**Paso 1 — Parser puro.** `parse_seat_page`/`parse_seat_map` en
`cinemark_seats.py`: del fixture → `list[(row, seat, state)]`. Dict de mapping de
estados Cinemark → vocabulario común. Sin HTTP. **Testeable con el fixture.**

**Paso 2 — Fetch autenticado.** `_login()` + `fetch_seat_map(session_id)` (httpx,
lock global, login lazy + re-login). Separado del parseo (convención del proyecto).

**Paso 3 — Modelo + provider catálogo.** Agregar `session_id` a `Showtime` y setearlo
en `cinemark.parse_showtimes`. Test del parser de showtimes cubriendo el campo nuevo.

**Paso 4 — Ruta + UI.** Ruta `/funcion/butacas-cinemark`, botón "Ver mapa" en las
filas Cinemark de `_showtimes.html`, reusando `_butacas.html`, `swr`, loading state y
`is_past`.

**Paso 5 — Verificación** (§10).

Convenciones a respetar: fetch separado de parseo; tests solo de funciones puras
(parser de butacas + parser de showtimes con el campo nuevo), con fixtures reales
recortados; no testear rutas ni cache trivial; código y comentarios en inglés, UI
es-AR; degradar siempre, nunca 500. No pegarle al endpoint real al iterar: usar el
fixture.

---

## 10. Tests

- `test_cinemark_seats.py`: `parse_seat_map` sobre el/los fixture(s) → cuenta de
  libres/ocupadas/especiales esperada, filas parseadas, mapping de estados. Si hay
  varios esquemas de sala, un fixture por esquema.
- Extender `test_cinemark.py`: `parse_showtimes` setea `session_id`.
- Reusar los tests existentes de `seat_summary` / `middle_rows` / `render_seat_map_svg`
  (ya cubren la parte visual, es agnóstica de cadena).

## 11. Verificación (antes de terminar)

1. `pytest` verde.
2. Con cuenta real: levantar server, en una película de Cinemark tocar "Ver mapa" de
   una función futura → aparece el SVG + chips "libres N/M" y "filas del medio X/Y",
   consistente con la ocupación agregada que muestra la misma fila.
3. Confirmar §7: tras ver el mapa, **no queda ninguna reserva/hold** en la cuenta (o si
   el flujo lo crea, que se libere/expire y esté documentado).
4. Función ya empezada → botón oculto ("función finalizada"), no dispara el flujo.
5. Cortar credenciales / simular fallo → degrada a "no disponible", sin 500.

## 12. Riesgos

- **Hold/reserva** al ver el mapa (§7) — el más importante.
- **RSC frágil**: el flight payload puede cambiar de forma sin aviso → parser acotado
  + degradación; fallback Playwright (§4 Camino B).
- **Cloudflare waiting room / IP datacenter**: al deployar podría meter cola o bloquear
  (mismo riesgo ya anotado para el BFF). Mitigación: cache agresivo, on-demand, y si
  hace falta correr el fetcher desde IP residencial.
- **next-auth**: rotación de cookies/expiración de sesión → re-login lazy ya previsto.
- **ToS**: uso personal/amigos, volumen mínimo, on-demand (igual que el resto).
