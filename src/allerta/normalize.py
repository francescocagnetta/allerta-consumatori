import re
from datetime import date

_SPAZI = re.compile(r"\s+")
_SOSTITUZIONI = str.maketrans({"–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"'})
_DATA = re.compile(r"(?<![\d./-])(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?![\d./-])")
_MESE_ANNO = re.compile(r"(?<![\d./-])(\d{1,2})[./-](\d{4})(?![\d./-])")
_MESI = {"gen": 1, "gennaio": 1, "feb": 2, "febbraio": 2, "mar": 3, "marzo": 3, "apr": 4, "aprile": 4,
         "mag": 5, "maggio": 5, "giu": 6, "giugno": 6, "lug": 7, "luglio": 7, "ago": 8, "agosto": 8,
         "set": 9, "sett": 9, "settembre": 9, "ott": 10, "ottobre": 10, "nov": 11, "novembre": 11,
         "dic": 12, "dicembre": 12}
_NOMI_MESI = "|".join(sorted(_MESI, key=len, reverse=True))
# "FEBBRAIO 2027", "Feb. 2027", "29 ottobre 2026" (l'anno è obbligatorio: "14 OTT" resta illeggibile)
_DATA_PAROLE = re.compile(rf"(?<!\w)(?:(\d{{1,2}})\s+)?({_NOMI_MESI})\.?\s+(\d{{4}})(?!\d)", re.IGNORECASE)
# separatori di elenco: virgola, punto e virgola, " e ", " / " (con spazi); " - " solo per le date
_SEPARATORI = re.compile(r"\s*[,;]\s*|\s+e\s+|\s+/\s+", re.IGNORECASE)
_SEPARATORI_DATE = re.compile(r"\s*[,;]\s*|\s+e\s+|\s+/\s+|\s+-\s+", re.IGNORECASE)
# due o più date complete (giorno, mese, anno con / o .) attaccate con il trattino; "7-8-9/10/26" no
_DATA_PIENA = r"\d{1,2}[./]\d{1,2}[./](?:\d{4}|\d{2})"
_DATE_ATTACCATE = re.compile(rf"{_DATA_PIENA}(?:-{_DATA_PIENA})+")
# "14 OTT", "14 ott.", "3 Gennaio": giorno e mese senza anno
_GIORNO_MESE = re.compile(rf"(\d{{1,2}})\s*[./-]?\s*({_NOMI_MESI})\.?", re.IGNORECASE)
_ETICHETTA = re.compile(r"^(?:lott[oi]|n\.|nr\.?|num\.?|numero)\s*[:.]?\s+", re.IGNORECASE)


def norm_codice(s: str) -> str:
    """Forma canonica per confrontare lotti, codici e testi: maiuscolo, senza spazi, simboli uniformati."""
    return _SPAZI.sub("", s.translate(_SOSTITUZIONI).upper())


def _anno(a: str) -> int:
    return 2000 + int(a) if len(a) == 2 else int(a)


def _iso_giorno(g: str, m: str, a: str) -> str | None:
    try:
        return date(_anno(a), int(m), int(g)).isoformat()
    except ValueError:
        return None


def _iso_mese(m: str, a: str) -> str | None:
    return f"{int(a):04d}-{int(m):02d}" if 1 <= int(m) <= 12 else None


def norm_data(raw: str) -> str | None:
    """Data in formato ISO ('YYYY-MM-DD' o 'YYYY-MM'); None se illeggibile. Non inventa mai il giorno."""
    s = (raw or "").strip()
    if m := _DATA.fullmatch(s):
        return _iso_giorno(*m.groups())
    if m := _MESE_ANNO.fullmatch(s):
        return _iso_mese(*m.groups())
    if m := _DATA_PAROLE.fullmatch(s):
        return _iso_parole(*m.groups())
    return None


def _iso_parole(g: str | None, mese: str, a: str) -> str | None:
    m = str(_MESI[mese.lower()])
    return _iso_giorno(g, m, a) if g else _iso_mese(m, a)


def date_nel_testo(testo: str) -> set[str]:
    """Tutte le date (giorno o mese/anno) presenti in un testo, in formato ISO."""
    trovate = {_iso_giorno(*m.groups()) for m in _DATA.finditer(testo or "")}
    trovate |= {_iso_mese(*m.groups()) for m in _MESE_ANNO.finditer(testo or "")}
    trovate |= {_iso_parole(*m.groups()) for m in _DATA_PAROLE.finditer(testo or "")}
    trovate.discard(None)
    return trovate


def dividi_elenco(s: str, trattini: bool = False) -> list[str]:
    """Divide un elenco scritto in una sola casella ("L1, L2", "L1 e L2", "Lotto L1 / L2") e toglie le etichette
    ("Lotto", "N."). Le notazioni compresse ("07 - 08 - 09 ottobre", "7-8-9/10/26") restano intere: dividerle
    vorrebbe dire inventare valori. Con trattini=True (date) anche " - " separa."""
    pezzi = (_SEPARATORI_DATE if trattini else _SEPARATORI).split(s or "")
    if trattini:   # date complete attaccate con il trattino ("28/10/26-29/10/26-…", Salumi Emmedue): nulla da inventare
        pezzi = [d for x in pezzi for d in (x.strip().split("-") if _DATE_ATTACCATE.fullmatch(x.strip()) else [x])]
    return [p for p in (_ETICHETTA.sub("", x.strip()).strip() for x in pezzi) if p]


def giorno_mese(raw: str) -> tuple[int, int] | None:
    """(giorno, mese) per scadenze scritte senza anno, es. "14 OTT"; None altrimenti."""
    m = _GIORNO_MESE.fullmatch((raw or "").strip())
    if not m:
        return None
    giorno = int(m.group(1))
    return (giorno, _MESI[m.group(2).lower()]) if 1 <= giorno <= 31 else None


def deduci_anno(giorno: int, mese: int, riferimento: date) -> date | None:
    """Prima data con quel giorno e mese a partire dalla data di riferimento (il modulo di richiamo),
    entro 12 mesi: un richiamo del 20/12 con scadenza "14 GEN" è gennaio dell'anno dopo."""
    for anno in (riferimento.year, riferimento.year + 1):
        try:
            d = date(anno, mese, giorno)
        except ValueError:
            continue
        if d >= riferimento:
            return d
    return None


_GIORNO = r"\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2})"
_INTERVALLO = re.compile(rf"(?:\b(?:dal|da)\b\s*:?\s*)?({_GIORNO})\s+(?:fino\s+)?(?:\bal\b|\ba\b)\s*({_GIORNO})(?![\d./-])",
                         re.IGNORECASE)


def intervallo_date(raw: str) -> tuple[str, str] | None:
    """ "dal 26/10/26 al 11/11/26" → le due date com'erano scritte; None se la voce non è un intervallo.
    Un trattino non basta: negli elenchi separa date diverse."""
    s = re.sub(r"^\s*scadenz[ae]\b\s*", "", (raw or "").strip(), flags=re.IGNORECASE)
    m = _INTERVALLO.fullmatch(s.strip())
    return (m.group(1), m.group(2)) if m else None


def intervalli_nel_testo(testo: str) -> set[tuple[str, str]]:
    """Gli intervalli di date scritti nel testo del PDF, in ISO (anche spezzati su più righe)."""
    trovati = set()
    for m in _INTERVALLO.finditer(re.sub(r"\s+", " ", testo or "")):
        a, b = norm_data(m.group(1)), norm_data(m.group(2))
        if a and b:
            trovati.add((a, b))
    return trovati
