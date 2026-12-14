from dataclasses import dataclass

from .models import ArchiveEntry
from .schede import Scheda, riconosci
from .statistiche import Statistica, calcola_statistiche, scegli_statistiche


@dataclass(frozen=True)
class Approfondimento:
    schede: tuple[Scheda, ...]
    allergeni: tuple[str, ...]
    statistiche: tuple[Statistica, ...]
    note: tuple[str, ...]

    def to_dict(self) -> dict:
        return {"schede": [s.to_dict() for s in self.schede], "allergeni": list(self.allergeni),
                "statistiche": [s.to_dict() for s in self.statistiche], "note": list(self.note)}


def approfondisci(richiamo: dict, schede: list[Scheda], avvisi: list[ArchiveEntry],
                  estrazioni: list[dict]) -> Approfondimento:
    motivo = (richiamo.get("motivo") or {}).get("valore")
    trovate, allergeni = riconosci(motivo, schede)
    note = []
    if not trovate:
        note.append(f"agente di rischio non riconosciuto nel motivo {motivo!r}: nessuna scheda")
    note += [f"scheda '{s.id}' non ancora revisionata" for s in trovate if not s.revisionata]
    stats = scegli_statistiche(calcola_statistiche(richiamo, avvisi, estrazioni, schede))
    return Approfondimento(tuple(trovate), tuple(allergeni), tuple(stats), tuple(note))
