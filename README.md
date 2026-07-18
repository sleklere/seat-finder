# seat-finder

Buscador de funciones de cine (**Cinemark/Hoyts + Showcase**, Argentina) que ordena
por **disponibilidad de butacas**, no solo por horario.

Lo hice para mí: quería elegir función mirando qué tan llena está la sala sin tener
que entrar al flujo de compra de cada cadena, una por una. Lo entretenido fue el
*reverse engineering* de las APIs no documentadas de las dos cadenas —una con un BFF
moderno, la otra un ASP.NET viejo— y llegar hasta el mapa de butacas real.

![Cartelera](docs/screenshots/home.png)

![Funciones ordenadas por disponibilidad](docs/screenshots/funciones.png)

![Mapa de butacas](docs/screenshots/butacas.png)

## Cómo funciona

- **Cinemark/Hoyts**: BFF público (`bff.cinemark.com.ar`). JSON limpio y cada función
  ya trae la ocupación (libres / capacidad), así que ordenar por lugar sale gratis.
- **Showcase**: no expone butacas por API. Hay que loguearse y navegar el flujo de
  compra hasta el mapa (sin seleccionar butaca → sin reserva), con `httpx` puro.
- El flujo de Showcase tarda ~5s y no se puede acortar, así que uso **cache en memoria
  con TTL + SWR**: sirve lo cacheado al instante y refresca en background.

Notas del research (endpoints, quirks, mediciones) en [`docs/research.md`](docs/research.md).

## Stack

FastAPI + htmx + Jinja + PicoCSS. Server-rendered, un solo servicio, cero build de
front. Cache en memoria (sin DB). Los parsers y el merge están separados del fetch y
testeados con fixtures reales — los tests no pegan a los endpoints reales.

## Correr

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # opcional: credenciales de Showcase para ver butacas
.venv/bin/uvicorn app.main:app --reload   # http://localhost:8000
.venv/bin/pytest                          # tests
```

Sin `.env` la app anda igual; solo se deshabilita "Ver butacas" de Showcase.
También corre con `docker compose up --build`.

## Nota

Proyecto de uso personal / investigación. Consume APIs no documentadas de forma
acotada y on-demand; no reserva ni compra nada (el flujo se detiene antes de elegir
asiento). No está afiliado a Cinemark, Hoyts ni Showcase.
