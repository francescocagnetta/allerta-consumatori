"""Lettore finto per i test: legge i JSON in <cartella>/<slug>.json invece di chiamare Azure."""
import json
from pathlib import Path

from allerta.models import ArchiveEntry, PdfContent, VisionFields
from allerta.vision import EstrazioneFallita, da_dict


class LetturaFinta:
    def __init__(self, cartella: Path):
        self.cartella = Path(cartella)

    def __call__(self, entry: ArchiveEntry, pdf: PdfContent) -> VisionFields:
        p = self.cartella / f"{entry.slug}.json"
        if not p.exists():
            raise FileNotFoundError(p.name)
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise EstrazioneFallita(f"{p.name}: JSON non valido: {e}") from e
        return da_dict(d)
