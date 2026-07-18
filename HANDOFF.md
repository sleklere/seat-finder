# Handoff — sesión seat-finder (desechable)

> Contexto: esta sesión continuó trabajo de otra cuenta que se quedó sin uso.
> Todo lo de abajo YA está aplicado en el repo (raíz del proyecto)
> y con tests verdes. Borrá este archivo cuando ya no lo necesites.

## Qué se hizo en esta sesión

### 1. Fix: La Odisea (y cinema 12) daban "no disponible" — 3 esquemas de butacas
El parser de Showcase (`app/providers/showcase_seats.py`) solo soportaba
`title="F{fila}-A{asiento}"`. Descubrimos que hay **3 esquemas** de `title` en
butacas.aspx, siempre `<fila>-<asiento>`:
- **F/A**: `F1-A14` — ej. Obsesión, cinema 11.
- **por letra**: `A-21` (fila = letra A..M) — ej. La Odisea, cinema 18 (Haedo).
- **numérico**: `5-12` (ambos números; asientos pueden saltar 1..8, 101.. = pasillo)
  — ej. La Odisea, cinema 12 (Rosario).

`parse_seat_page` ahora soporta los tres (helper `_row_to_int`: letra→índice A=1…,
número passthrough). Verificado contra HTML real: Obsesión 212, Odisea 391,
Rosario 345 butacas.

**Ojo (gotcha):** el server de dev NO tiene autoreload por defecto. La otra sesión
veía "no disponible" porque el uvicorn corría código viejo (arrancado antes del fix).
Ahora corre con `--reload`.

### 2. Feature: mapa visual de butacas
- `render_seat_map_svg(seats)` en `showcase_seats.py`: SVG server-side, colores por
  clase CSS (theme-agnostic, testeable), banda violeta = filas del medio, barra
  PANTALLA. X = número real de butaca.
- Fragmento `app/templates/_butacas.html`: chips + `<details>` "ver mapa" con leyenda.
- Estilos `.seat-*` / `.day-header` / `.date-hint` en `app/static/style.css`.
- Route `/funcion/butacas` en `app/main.py`: ahora cachea los seats parseados y calcula
  summary + SVG a partir de eso.

### 3. Días: destapados + multi-select
- **Bug**: `dates = sorted(...)[:7]` en `_showtimes_context` cortaba a 7 días (por eso
  Odisea se veía "hasta el 22" cuando el tree tiene hasta el 29). Sacado.
- **Multi-select**: `fecha` es ahora `list[str]` (`Query(None)`) en rutas `/pelicula`
  y `/pelicula/funciones`. Los chips de fecha son toggle; se muestran varios días
  juntos, agrupados por header de día. Helper `qs_toggle_date` en el context.
- `_showtimes.html`: un `<input hidden name="fecha">` por día seleccionado; tabs
  multi-toggle; lista agrupada por `groups`. `movie.html`: `collectParams` usa
  `append` (no `set`) para juntar varias fechas.

### 4. Investigación: "ver butacas" más rápido (NO implementado aún — ver Pendiente)
Medido: cada request al ewave tarda ~2-4s; flujo tibio = 2 requests secuenciales
(pelicula.aspx setea el show en sesión → POST devuelve butacas.aspx) ≈ 5s.
**No se puede acelerar el proceso en sí:**
- Auth = cookie de sesión `ASP.NET_SessionId` (+ `AWSALB`). NO hay JWT/token reusable.
- `api.voyalcine.net` NO expone butacas (probados todos los paths razonables → 404;
  solo sirve el tree de cartelera/horarios).
- butacas.aspx es HTML server-rendered; no hay web-service JSON (ashx/asmx/svc/api).
- Saltear el GET a pelicula.aspx no sirve (sesión fresca cae en boleteria.aspx).
- Tampoco hay API pública/de terceros ni de la app mobile que sirva butacas sin la
  misma auth/backend. (App: `showcase.ARG` en Play, mismo ewave detrás.)
→ Única palanca real: **ocultar latencia (preload al hover) + cachear más tiempo**.

## Archivos tocados
- `app/providers/showcase_seats.py` — 3 esquemas, `_row_to_int`, `render_seat_map_svg`.
- `app/main.py` — route butacas (cachea seats), `fecha: list[str]`, `_showtimes_context`
  reescrito (sin `[:7]`, multi-select, `groups`, `qs_toggle_date`), import `Query`.
- `app/templates/_butacas.html`, `_showtimes.html`, `movie.html`.
- `app/static/style.css` — mapa + day-header + date-hint.
- `tests/test_showcase_seats.py` (+ fixtures `showcase_butacas_alpha.html`,
  `showcase_butacas_numrows.html`).
- `docs/research.md`, `CLAUDE.md` — documentado todo lo de arriba + backlog.

## Estado
- **Tests: 34 passing** (`.venv/bin/python -m pytest -q`).
- Server dev en `:8000` con `--reload` (podés matarlo/reiniciarlo libremente).
- Las capturas de HTML de esta sesión vivían en un tmp efímero del job → **la otra
  sesión las va a tener que recapturar** (el flujo está en `docs/research.md` § Fase 2;
  credenciales en `.env`, keys `email`/`password`). No pegarle al sitio real más que
  lo mínimo; nunca seleccionar butaca (evita holds en la cuenta).

## Pendiente / próximo paso
1. **Velocidad "ver butacas"** (decidido pero sin implementar): preload-on-hover +
   subir TTL de butacas de 5 → ~15 min. Es lo único que mueve la aguja.
2. Backlog (en `CLAUDE.md`): (a) verificar orden/mapeo de filas — ¿fila A es frente o
   fondo? afecta "filas del medio" y orientación de PANTALLA; ¿"especial"/HandSeat es
   silla de ruedas? (b) centrar las filas del mapa (hoy quedan tiradas a la izquierda,
   X = seat - min_seat); (c) mapa visual para Cinemark; (d) explorar API de la app
   mobile (expectativa baja).
