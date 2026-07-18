"""Match movies across chains by normalized title."""
import re
import unicodedata

from pydantic import BaseModel

from app.models import Movie


class MergedMovie(BaseModel):
    title: str
    poster_url: str | None = None
    cinemark_id: str | None = None
    showcase_id: str | None = None
    # Display meta (from Cinemark when available)
    run_time: int | None = None
    rating: str | None = None
    formats: list[str] = []
    recommended: bool = False


def normalize_title(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _titles_match(a: str, b: str) -> bool:
    return a == b or a in b or b in a


def merge_movies(cinemark: list[Movie], showcase: list[Movie]) -> list[MergedMovie]:
    """Pair movies whose normalized titles match exactly or contain each other.
    Movies present in both chains come first. Cinemark poster wins."""
    merged: list[MergedMovie] = []
    used_showcase: set[str] = set()

    for cm in cinemark:
        cm_norm = normalize_title(cm.title)
        match = next(
            (
                sc for sc in showcase
                if sc.id not in used_showcase and _titles_match(cm_norm, normalize_title(sc.title))
            ),
            None,
        )
        if match:
            used_showcase.add(match.id)
        merged.append(
            MergedMovie(
                title=cm.title,
                poster_url=cm.poster_url or (match.poster_url if match else None),
                cinemark_id=cm.id,
                showcase_id=match.id if match else None,
                run_time=cm.run_time,
                rating=cm.rating,
                formats=cm.formats,
                recommended=cm.recommended,
            )
        )

    for sc in showcase:
        if sc.id not in used_showcase:
            merged.append(
                MergedMovie(title=sc.title, poster_url=sc.poster_url, showcase_id=sc.id)
            )

    merged.sort(key=lambda m: not (m.cinemark_id and m.showcase_id))
    return merged
