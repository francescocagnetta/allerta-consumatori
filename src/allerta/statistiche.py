from dataclasses import asdict, dataclass
from datetime import date, timedelta

from .episodi import MARCHI_GENERICI as _MARCHI_GENERICI, chiave_episodio as _episodio
from .models import ArchiveEntry
from .schede import Scheda, norm_testo, riconosci

# solo statistiche che dicono qualcosa su questo richiamo: posizione nell'anno e quota della categoria
# ("72 richiami su 245 sono per rischio chimico") sono state tolte perché non aiutano chi legge
_PRIORITA = ["agente", "marchio"]


@dataclass(frozen=True)
class Statistica:
    tipo: str
    valore: str
    testo: str

    def to_dict(self) -> dict:
        return asdict(self)


def calcola_statistiche(richiamo: dict, avvisi: list[ArchiveEntry], estrazioni: list[dict],
                        schede: list[Scheda]) -> list[Statistica]:
    data = date.fromisoformat(richiamo["data_pubblicazione"])
    anno = data.year
    stats = []

    # volte (giorni distinti) in cui lo stesso marchio ha avuto richiami negli ultimi 12 mesi
    marca = norm_testo(richiamo["marca"])
    if marca not in _MARCHI_GENERICI:
        k = len({e.data_pubblicazione for e in avvisi if not e.is_revoca and norm_testo(e.marca) == marca
                 and data - timedelta(days=365) < e.data_pubblicazione <= data})
        if k >= 2:
            stats.append(Statistica("marchio", f"{k}ª", f"è la {k}ª volta in 12 mesi che il marchio "
                                                       f"{richiamo['marca']} ha richiami"))

    # episodi precedenti con lo stesso agente nell'anno, tra le estrazioni disponibili (quindi "almeno");
    # quelli dello stesso giorno non contano: l'ordine tra loro non è noto
    agenti, _ = riconosci((richiamo.get("motivo") or {}).get("valore"), schede)
    if agenti:
        a = agenti[0]
        prima = {_episodio(d, x["marca"], x["prodotto"], x["motivo_categoria"]) for x in estrazioni
                 if (d := date.fromisoformat(x["data_pubblicazione"])).year == anno and d < data
                 and a in riconosci((x.get("motivo") or {}).get("valore"), schede)[0]}
        k = len(prima) + 1
        if k >= 2:
            stats.append(Statistica("agente", f"{k}°", f"almeno il {k}° richiamo del {anno} per {a.nome}"))
    return stats


def scegli_statistiche(stats: list[Statistica], n: int = 2) -> list[Statistica]:
    return sorted(stats, key=lambda s: _PRIORITA.index(s.tipo))[:n]
