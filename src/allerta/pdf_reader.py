import io
import logging
import re

import pypdfium2 as pdfium
from pypdf import PdfReader

from .models import PdfContent

logging.getLogger("pypdf").setLevel(logging.ERROR)
logging.getLogger("pypdfium2").setLevel(logging.ERROR)  # avviso XFA innocuo a ogni modulo

# Etichette stampate del modulo ministeriale: non sono dati, vanno ignorate per capire se c'è testo utile.
ETICHETTE_MODULO = [
    "Data:", "Denominazione di vendita:", "Marchio del prodotto:", "Avvertenze:", "Nome del produttore:",
    "Marchio di identificazione dello stabilimento/del produttore:", "Lotto di produzione:",
    "Nome o ragione sociale dell'OSA", "a nome del quale il prodotto è", "commercializzato:",
    "Data di scadenza o termine minimo di conservazione:", "Descrizione peso/volume unità di vendita:",
    "Motivo del richiamo:", "Sede dello stabilimento:", "Inserire immagine uno:", "Inserire immagine due:",
]
MAX_PAGINE_TOTALI = 4


def _valori_modulo(reader: PdfReader) -> tuple[str, ...]:
    valori = []
    for campo in (reader.get_fields() or {}).values():
        v = campo.get("/V")
        if isinstance(v, str) and v.strip():
            valori.append(v.strip())
    return tuple(valori)


def _testo_utile(testo: str) -> str:
    for etichetta in ETICHETTE_MODULO:
        testo = testo.replace(etichetta, " ")
    return re.sub(r"[\s:]+", " ", testo).strip()


def _pagine_jpg(data: bytes, max_pagine: int, scala: float) -> tuple[tuple[bytes, ...], int]:
    doc = pdfium.PdfDocument(data)
    try:
        doc.init_forms()  # serve per disegnare i campi compilati; su XFA stampa un avviso ma funziona
    except Exception:
        pass
    try:
        pagine, totale = [], len(doc)
        for i in range(min(totale, max_pagine)):
            img = doc[i].render(scale=scala, may_draw_forms=True).to_pil().convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=90)
            pagine.append(buf.getvalue())
        return tuple(pagine), totale
    finally:
        doc.close()


def leggi_pdf(data: bytes, max_pagine: int = MAX_PAGINE_TOTALI, scala: float = 2.0) -> PdfContent:
    reader = PdfReader(io.BytesIO(data))
    valori = _valori_modulo(reader)
    testo = "\n".join(p.extract_text() or "" for p in reader.pages)
    if valori:
        kind = "form"
    elif len(_testo_utile(testo)) >= 20:
        kind = "text"
    else:
        kind = "image"
    pagine, totale = _pagine_jpg(data, max_pagine, scala)
    return PdfContent(kind=kind, form_values=valori, text=testo, pagine_jpg=pagine, pagine_totali=totale)


def unisci_pdf(contenuti: list[PdfContent]) -> PdfContent:
    """Unisce più PDF dello stesso avviso. Se i tipi sono diversi, il risultato è 'misto'."""
    tipi = {c.kind for c in contenuti}
    return PdfContent(
        kind=tipi.pop() if len(tipi) == 1 else "misto",
        form_values=tuple(v for c in contenuti for v in c.form_values),
        text="\n".join(c.text for c in contenuti),
        pagine_jpg=tuple(p for c in contenuti for p in c.pagine_jpg)[:MAX_PAGINE_TOTALI],
        pagine_totali=sum(c.pagine_totali or len(c.pagine_jpg) for c in contenuti),
    )
