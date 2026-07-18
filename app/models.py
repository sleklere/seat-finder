"""Normalized data models shared across providers."""
from pydantic import BaseModel


class Occupancy(BaseModel):
    available: int
    capacity: int
    status: str  # HIGH/MEDIUM/LOW/FULL o equivalente

    @property
    def free_ratio(self) -> float:
        if self.capacity <= 0:
            return 0.0
        return self.available / self.capacity


class Movie(BaseModel):
    chain: str  # "cinemark" | "showcase"
    id: str  # cinemark: corporateId; showcase: filmId
    title: str
    poster_url: str | None = None
    # Display meta (Cinemark only; Showcase's homepage doesn't expose it)
    run_time: int | None = None  # minutes
    rating: str | None = None
    formats: list[str] = []
    recommended: bool = False


class Theater(BaseModel):
    id: str
    name: str
    zone: str  # "caba" | "gba-norte" | "gba-sur" | "gba-oeste" | "interior"
    lat: float | None = None
    lon: float | None = None


class Showtime(BaseModel):
    chain: str
    theater: str  # nombre legible ("Abasto", "Showcase Norcenter")
    room: str | None = None
    date: str  # YYYY-MM-DD (fecha local de la funcion)
    time: str  # HH:MM local
    format: str  # "2D", "3D", "XD", "2D-Subtitulado", etc.
    language: str | None = None  # CAST/SUB si se conoce
    occupancy: Occupancy | None = None  # solo Cinemark en el MVP
    buy_url: str
    zone: str | None = None  # zone of the theater (see Theater.zone)
    lat: float | None = None  # theater coords
    lon: float | None = None
    distance_km: float | None = None  # set when filtering by user location
