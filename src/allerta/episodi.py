import re
from dataclasses import dataclass
from datetime import date

from .archive import raggruppa
from .maiuscole import frase, nome_marca
from .models import ArchiveEntry
from .schede import norm_testo, punteggiatura

MARCHI_GENERICI = {"", "no brand", "no marchio", "nessun marchio", "senza marchio", "senza marca", "n.d.", "nd"}


def chiave_episodio(giorno: date, marca: str, titolo: str, categoria: str) -> tuple:
    """Un episodio è un richiamo così come lo vive chi legge: stesso giorno, stesso marchio, stessa categoria.
    Più confezioni o più prodotti richiamati insieme contano una volta. Senza marchio vero decide il titolo."""
    m = norm_testo(marca)
    return giorno, (m if m not in MARCHI_GENERICI else "~" + norm_testo(titolo)), norm_testo(categoria)


@dataclass(frozen=True)
class Prodotto:
    titolo: str                       # nome mostrato: titolo dell'archivio, o il nome del modulo se quello è sbagliato
    avvisi: tuple[ArchiveEntry, ...]
    richiamo: dict | None             # estrazione salvata, None se non ancora letta
    titolo_sito: str | None = None    # il titolo dell'archivio, solo quando è stato sostituito


def _parole(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", norm_testo(s)) if len(w) >= 3}


def _somiglia(sito: str, modulo: str) -> bool:
    """Il titolo del sito parla dello stesso prodotto? Basta che un terzo delle sue parole sia nel nome del modulo
    (anche solo come inizio: "surgelat" e "surgelato")."""
    ps, pm = _parole(sito), _parole(modulo)
    if not ps:
        return True
    comuni = {a for a in ps if any(a == b or (min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)))
                                   for b in pm)}
    return len(comuni) / len(ps) >= 1 / 3


def titolo_mostrato(sito: str, richiamo: dict | None) -> tuple[str, str | None]:
    """Il titolo del sito del Ministero, salvo che sia rotto (caratteri come ¿ o �) o non parli del prodotto
    (es. il nome dell'azienda): allora vale la "Denominazione di vendita" del modulo. Restituisce anche il titolo
    sostituito, per dirlo nel controllo."""
    modulo = (((richiamo or {}).get("denominazione") or {}).get("valore") or "").strip()
    rotto = any(c in sito for c in "\u00bf\ufffd")
    if modulo and (rotto or not _somiglia(sito, modulo)):
        return modulo, sito
    return sito, None


def marca_mostrata(sito: str, richiamo: dict | None, titolo_sito: str | None = None) -> str:
    """La marca del sito del Ministero, salvo due casi in cui il modulo mostra che è sbagliata (decisione
    dell'utente, 14/11/2026); si mostra sempre testo del sito, mai una marca che il sito non contiene (nella casella
    del modulo a volte c'è il codice dello stabilimento, ITV5Q2A):
    - la marca del modulo seguita da altro dopo un separatore ("L'ORTOFRUTTICOLA F S.R.L. - 93015 - NISCEMI (CL)"):
      solo la prima parte;
    - campi scambiati, in tutte e due le direzioni: il titolo del sito è la marca del modulo e la marca del sito
      somiglia al nome del prodotto nel modulo (9/11/2026, marca = "Confettura di prugne · Giardiniera · …",
      titolo = "ILENIA TONINELLI - LA STORNAIA"): il titolo. Una direzione sola non basta: il modulo di Pediatrica
      ha il nome del prodotto nella casella marca, uguale al titolo del sito, e lì il sito è giusto."""
    modulo = (((richiamo or {}).get("marchio") or {}).get("valore") or "").split()
    if not modulo:
        return sito
    m = re.match(r"\s*" + r"\s+".join(map(re.escape, modulo)) + r"(?=\s*[-–,(])", sito, re.IGNORECASE)
    if m:
        return m.group(0).strip()
    uguale = lambda a, b: " ".join(a.casefold().split()) == " ".join(b.casefold().split())  # noqa: E731
    prodotto = (((richiamo or {}).get("denominazione") or {}).get("valore") or "").strip()
    if (titolo_sito and uguale(titolo_sito, " ".join(modulo)) and not uguale(sito, titolo_sito)
            and prodotto and _somiglia(sito, prodotto)):
        return titolo_sito.strip()
    return sito


@dataclass(frozen=True)
class Episodio:
    chiave: str
    data: date
    marca: str
    categoria: str
    prodotti: tuple[Prodotto, ...]
    stato: str                        # "pronto" | "in_attesa" | "da_controllare"
    motivi: tuple[str, ...]

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(sorted(e.id for p in self.prodotti for e in p.avvisi))


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm_testo(s)).strip("-")[:40].strip("-")


def _stato(prodotti: list[Prodotto]) -> tuple[str, tuple[str, ...]]:
    if any(p.richiamo is None for p in prodotti):
        return "in_attesa", ()
    motivi = []
    for p in prodotti:
        r = p.richiamo
        if p.titolo_sito and (r.get("denominazione") or {}).get("stato") != "verificato":
            motivi.append(f"{p.titolo}: nome del prodotto da verificare (sul sito del Ministero: {p.titolo_sito!r})")
        if not r.get("pronto"):
            motivi.append(f"{p.titolo}: lotti o scadenze da verificare")
        if r.get("incompleto"):  # non si può confermare: le note dicono perché
            motivi += [f"{p.titolo}: {n}" for n in r.get("note", [])]
        elif not r.get("scadenze"):  # mai pronto da solo: da una scansione il modello può non aver visto la data
            tolte = [n for n in r.get("note", []) if n.endswith("non è una data: tolta")]
            motivi += ([f"{p.titolo}: {n}" for n in tolte] if tolte else
                       [f"{p.titolo}: scadenza non indicata nel modulo, conferma solo se la casella è vuota "
                        "anche nella foto"])
        for campo in ("motivo", "avvertenze"):
            if (r.get(campo) or {}).get("stato") != "verificato":
                motivi.append(f"{p.titolo}: {campo} da verificare")
    # confronto sul testo come esce nel post (testi.motivo/avvertenze tolgono il punto finale): Poggino Salumi 18/11
    # aveva "tel. 0761 353034" in un modulo e "tel. 0761 353034." nell'altro, e il controllo non si poteva confermare
    for campo in ("motivo", "avvertenze"):
        if len({punteggiatura(norm_testo((p.richiamo.get(campo) or {}).get("valore"))).rstrip(".")
                for p in prodotti}) > 1:
            motivi.append(f"{campo} diversi nello stesso episodio")
    return ("da_controllare", tuple(motivi)) if motivi else ("pronto", ())


def raccogli_episodi(avvisi: list[ArchiveEntry], estrazioni: list[dict], dal: date | None = None) -> list[Episodio]:
    gruppi: dict[tuple, list[Prodotto]] = {}
    for g in raggruppa([e for e in avvisi if not e.is_revoca and (dal is None or e.data_pubblicazione >= dal)]):
        e = g[0]
        # l'estrazione deve coprire tutti gli avvisi (lotti) del prodotto: una vecchia, parziale, non basta;
        # tra quelle valide vince la più completa
        ids = {a.id for a in g}
        valide = [x for x in estrazioni if ids <= set(x["archive_ids"])]
        richiamo = max(valide, key=lambda x: len(x["archive_ids"])) if valide else None
        k = chiave_episodio(e.data_pubblicazione, e.marca, e.titolo, e.motivo_categoria)
        titolo, titolo_sito = titolo_mostrato(e.titolo, richiamo)
        gruppi.setdefault(k, []).append(Prodotto(frase(titolo, e.marca), tuple(g), richiamo, titolo_sito))
    episodi = []
    for prodotti in gruppi.values():
        e = prodotti[0].avvisi[0]
        nome = e.marca if norm_testo(e.marca) not in MARCHI_GENERICI else e.titolo
        cat = re.sub(r"^richiamo per (rischio )?", "", norm_testo(e.motivo_categoria))
        stato, motivi = _stato(prodotti)
        # la chiave resta quella della marca del sito: contenuti, conferme e scarti già fatti non si perdono
        episodi.append(Episodio(f"{e.data_pubblicazione.isoformat()}_{_slug(nome)}_{_slug(cat)}", e.data_pubblicazione,
                                nome_marca(marca_mostrata(e.marca, prodotti[0].richiamo, e.titolo)), e.motivo_categoria,
                                tuple(prodotti), stato, motivi))
    return sorted(episodi, key=lambda x: (x.data, x.chiave))
