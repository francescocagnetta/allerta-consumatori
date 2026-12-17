import logging
from datetime import date
from pathlib import Path

from .archive import ids_ritirati, parse_nodes, raggruppa, unisci
from .models import ArchiveEntry, PdfContent, Richiamo
from .pdf_reader import leggi_pdf, unisci_pdf
from .reconcile import riconcilia
from .store import Store
from .vision import EstrazioneFallita

log = logging.getLogger(__name__)


def sincronizza(store: Store, fonte) -> list[ArchiveEntry]:
    nodi = fonte.archivio()
    store.aggiorna_ritirati(*ids_ritirati(nodi))     # solo il dataset li esclude, il resto del programma non cambia
    return store.registra_avvisi(parse_nodes(nodi))


def gruppi_da_estrarre(store: Store, dal: date | None, rileggi_complete: bool = True) -> list[list[ArchiveEntry]]:
    """Ciò che non è "pronto" si ritenta (lettura corretta, servizio di lettura raggiungibile, PDF arrivato). Il giro orario non rilegge
    le letture complete ma da rivedere: stesso PDF e stesso modello, e l'utente può averle già confermate o scartate."""
    fatti = store.ids_pronti() | (set() if rileggi_complete else store.ids_letti_completi())
    return raggruppa([e for e in store.avvisi(dal) if not e.is_revoca and e.id not in fatti])


def _nome_pdf(e: ArchiveEntry, i: int) -> str:
    return f"{e.slug}.pdf" if i == 0 else f"{e.slug}_{i + 1}.pdf"


def scarica_avviso(e: ArchiveEntry, fonte, cartella: Path) -> None:
    cartella.mkdir(parents=True, exist_ok=True)
    nuovi = False
    for i, url in enumerate(e.pdf_urls):
        p = cartella / _nome_pdf(e, i)
        if not p.exists():
            p.write_bytes(fonte.pdf(url))
            nuovi = True
    if e.pdf_urls and (nuovi or not (cartella / f"{e.slug}_p1.jpg").exists()):
        pdf = carica_pdf(e, cartella)
        for n, jpg in enumerate(pdf.pagine_jpg if pdf else (), start=1):
            (cartella / f"{e.slug}_p{n}.jpg").write_bytes(jpg)


def carica_pdf(e: ArchiveEntry, cartella: Path) -> PdfContent | None:
    percorsi = [cartella / _nome_pdf(e, i) for i in range(len(e.pdf_urls))]
    if not percorsi or not all(p.exists() for p in percorsi):
        return None
    contenuti = []
    for p in percorsi:
        try:
            contenuti.append(leggi_pdf(p.read_bytes()))
        except Exception as err:  # PDF troncato o corrotto: lo si elimina perché venga riscaricato
            log.warning("PDF illeggibile %s (%s): eliminato, verrà riscaricato", p.name, err)
            p.unlink(missing_ok=True)
            return None
    return unisci_pdf(contenuti)


def _estrai_avviso(e: ArchiveEntry, cartella: Path, estrattore) -> Richiamo:
    pdf = carica_pdf(e, cartella)
    if pdf is None:
        return riconcilia(e, None, None)
    try:
        visto = estrattore(e, pdf)
    except EstrazioneFallita as err:
        r = riconcilia(e, None, None)
        r.pdf_kind = pdf.kind
        r.note = [f"lettura inutilizzabile: {err}"]
        return r
    return riconcilia(e, pdf, visto)


def estrai_gruppo(gruppo: list[ArchiveEntry], cartella: Path, estrattore) -> Richiamo:
    return unisci([_estrai_avviso(e, cartella, estrattore) for e in gruppo])
