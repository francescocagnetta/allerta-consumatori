"""Dataset aperto dei richiami: dalle righe dell'archivio, dagli episodi e dallo stato di pubblicazione ai byte di
richiami.json e richiami.csv. Modulo puro (niente rete, niente file). Precisione prima di tutto: un campo dal PDF
si pubblica solo se l'episodio è pubblicato e verificato; nel dubbio resta vuoto."""
import csv
import io
import json
import re

from .episodi import Episodio, Prodotto, marca_mostrata
from .generazione import impronta_dati
from .maiuscole import nome_marca
from .models import ArchiveEntry
from .store import Store
from .testi import BASE_PDF, _voci_scadenza, data_mostrata, tutti_i_lotti

CAMPI = ["id", "published", "title", "brand", "reason_category", "is_revocation", "notice_url", "pdf_urls", "verified",
         "verified_by", "product", "lots", "all_lots", "expiry_dates", "net_quantity", "reason"]
SORGENTE = "Ministero della Salute, www.salute.gov.it (avvisi di richiamo di prodotti alimentari)"
LICENZA = "CC BY 4.0"
AVVISO = "Dati a scopo informativo: fa fede l'avviso ufficiale del Ministero della Salute."

# solo per i testi liberi (non per lotti e scadenze, codici verificati: toglierne uno lascerebbe un elenco incompleto
# con verified vero). Un telefono si riconosce solo con il contesto: una parola da telefono poco prima delle cifre,
# oppure il prefisso +39/0039, oppure un numero verde 800/803; date, regolamenti (1169/2011), EAN, lotti e misure non
# combaciano mai. Le cifre attaccate a lettere non contano. Oppure un indirizzo email
_NUMERO = r"\+?\(?\d(?:[ .\-/()]*\d){5,}(?![\w])"
_TELEFONO = re.compile(
    r"(?<![\w])(?:tel\.?|telefono|telefonare|cell\.?|cellulare|fax|numero verde|n\. ?verde|servizio clienti|chiamare"
    r"|contatt\w*|whatsapp|informazioni|info|rivolgersi|recapito)(?![a-z])[^\d]{0,25}?(?<![\w])" + _NUMERO
    # "numero" da solo vale solo con un numero a forma di telefono (con separatori): "lotto numero 12345678" no
    + r"|(?<![\w])numero(?![a-z])[^\d]{0,25}?(?<![\w])\+?\(?\d{2,}[ .\-/)]+\d(?:[ .\-/()]*\d){3,}(?![\w])"
    + r"|(?<![\w])(?:\+|00)39[ .\-]*\d(?:[ .\-/()]*\d){5,}(?![\w])"
    + r"|(?<![\w/.\-+])80[03][ .\-]\d{3}(?:[ .\-]?\d{2,3})?(?![\w])", re.IGNORECASE)
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+")


def _pulito(testo: str | None) -> str | None:
    """Un testo con un telefono o un'email non si pubblica."""
    if not testo:
        return testo
    return None if _TELEFONO.search(testo) or _EMAIL.search(testo) else testo


def verifiche(store: Store, episodi: list[Episodio]) -> dict[str, str]:
    """Chiave dell'episodio -> "pronto" o "confermato", solo per gli episodi pubblicati e ancora verificati.
    La chiave dell'episodio non contiene gli id degli avvisi: un avviso che si aggiunge nello stesso giorno a un
    episodio "pronto" già pubblicato risulta verificato. La precisione regge perché la verifica è automatica."""
    esito = {}
    for ep in episodi:
        if store.pubblicazione(ep.chiave) is None:
            continue
        if ep.stato == "pronto":
            esito[ep.chiave] = "pronto"
            continue
        c = store.controllo(ep.chiave)
        if c and c["stato"] == "confermato" and c["impronta"] == impronta_dati(ep):
            esito[ep.chiave] = "confermato"
    return esito


def _scadenze(p: Prodotto) -> list[str]:
    """Le scadenze come stampate; una voce vuota si salta, un intervallo a metà mostra solo il lato che c'è."""
    out = []
    for v in _voci_scadenza(p):
        d = [data_mostrata(x) for x in v if x]
        if len(v) == 2 and len(d) == 1:
            out.append(f"dal {d[0]}" if v[0] else f"al {d[0]}")
        elif len(d) == 2:
            out.append(f"dal {d[0]} al {d[1]}")
        elif d:
            out.append(d[0])
    return out


def _campi_pdf(p: Prodotto, verificato_da: str) -> dict:
    r = p.richiamo
    peso = r.get("peso_volume") or {}
    # il peso non è tra i campi che rendono un richiamo "pronto": solo se verificato, o se l'ha visto una persona
    visto = peso.get("stato") == "verificato" or verificato_da == "human"
    net = (peso.get("valore") or "").strip() or None if visto else None
    return {"product": _pulito(p.titolo), "lots": [c["valore"] for c in r["lotti"]],
            "all_lots": tutti_i_lotti(p), "expiry_dates": _scadenze(p), "net_quantity": _pulito(net),
            "reason": _pulito(((r.get("motivo") or {}).get("valore") or "").strip() or None)}


def righe(avvisi: list[ArchiveEntry], episodi: list[Episodio], verifiche: dict[str, str]) -> list[dict]:
    """Una riga per avviso del Ministero (revoche comprese), campi nell'ordine di CAMPI."""
    dove: dict[str, tuple[Episodio, Prodotto]] = {a.id: (ep, p) for ep in episodi for p in ep.prodotti for a in p.avvisi}
    out = []
    for a in sorted(avvisi, key=lambda x: (x.data_pubblicazione, x.id)):
        trovato = dove.get(a.id)
        brand = trovato[0].marca if trovato else nome_marca(marca_mostrata(a.marca, None, a.titolo))
        pdf = {"product": None, "lots": [], "all_lots": False, "expiry_dates": [], "net_quantity": None, "reason": None}
        verificato, da = False, None
        if trovato and trovato[0].chiave in verifiche and trovato[1].richiamo is not None:
            ep, p = trovato
            verificato = True
            da = "pdf_text" if p.richiamo.get("pronto") else "human"
            pdf = _campi_pdf(p, da)
        riga = {"id": a.id, "published": a.data_pubblicazione.isoformat(), "title": _pulito(a.titolo),
                "brand": _pulito(brand), "reason_category": a.motivo_categoria, "is_revocation": a.is_revoca,
                "notice_url": a.url_pagina, "pdf_urls": [BASE_PDF + u if u.startswith("/") else u for u in a.pdf_urls],
                "verified": verificato, "verified_by": da, **pdf}
        out.append({k: riga[k] for k in CAMPI})
    return out


def _cella(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return " | ".join(v)
    return str(v)


def file_dataset(righe: list[dict]) -> dict[str, bytes]:
    """richiami.json e richiami.csv. Nessuna data di generazione: a dati uguali, byte uguali."""
    doc = {"source": SORGENTE, "license": LICENZA, "disclaimer": AVVISO, "fields": CAMPI, "recalls": righe}
    js = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CAMPI)
    for r in righe:
        w.writerow([_cella(r[k]) for k in CAMPI])
    return {"richiami.json": js.encode("utf-8"), "richiami.csv": buf.getvalue().encode("utf-8-sig")}
