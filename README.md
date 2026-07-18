# seat-finder

Buscador de funciones de cine (Cinemark/Hoyts + Showcase AR) con foco en
disponibilidad de butacas. Todo on-demand con cache TTL en memoria.

## Correr local

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env  # completar credenciales de Showcase (butacas)
.venv/bin/uvicorn app.main:app --reload
```

Sin `.env` la app funciona igual; solo "Ver butacas" de Showcase devuelve
"no disponible".

Abrir http://localhost:8000.

## Tests

```bash
.venv/bin/pytest
```

Los tests cubren solo los parsers y el merge, con fixtures reales recortadas
en `tests/fixtures/`. No pegan a los endpoints reales.

## Docker

```bash
docker compose up --build
```

Sirve en http://localhost:8000.
