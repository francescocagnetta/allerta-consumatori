from .models import ArchiveEntry, Campo, PdfContent, Richiamo, Stato, VisionFields
import re
from dataclasses import replace
from datetime import date

from .normalize import (date_nel_testo, deduci_anno, dividi_elenco, giorno_mese, intervalli_nel_testo,
                        intervallo_date, norm_codice, norm_data)

_MANCANTE = Campo(None, Stato.MANCANTE)


def _corpus(pdf: PdfContent) -> list[str]:
    return [pdf.text, *pdf.form_values]


def _codice_trovato(valore: str, pdf: PdfContent) -> bool:
    """Lotti: il valore deve coincidere con un INTERO valore del modulo, un'INTERA riga del testo o un INTERO
    elemento di un elenco su quella riga ("L1, L2"). Così 'BD149T' o 'LC5 BD149' non risultano trovati quando
    nel PDF c'è 'LC5 BD149T'."""
    v = norm_codice(valore)
    righe = [riga for c in _corpus(pdf) for riga in [c, *c.splitlines()]]
    return bool(v) and any(v == norm_codice(x) for riga in righe for x in [riga, *dividi_elenco(riga)])


_LOTTI_CON_TRATTINI = re.compile(r"[A-Z0-9]+(?:\s+-\s+[A-Z0-9]+)+", re.IGNORECASE)


def _forma(codice: str) -> str:
    """ "260415010" → "999999999", "L0462026" → "A9999999": lotti della stessa serie hanno la stessa forma."""
    return re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", codice.upper()))


def _dividi_trattini(valore: str, pdf: PdfContent) -> list[str]:
    """ "260415010 - 260512010 - 260402010" in una voce sola (gpt-4.1-mini, Biscotti Frolle-Saraceni 23/11/2026):
    un lotto per pezzo. Decide il PDF, non la spaziatura del lettore (che la normalizza): la stessa voce deve
    comparire nel PDF con " - " fra i pezzi, e i pezzi devono essere tutti della stessa forma, con una cifra e almeno
    5 caratteri. Il trattino attaccato ("257502493- ARK03901") fa parte del codice e non divide mai."""
    if not _LOTTI_CON_TRATTINI.fullmatch(valore.strip()):
        return [valore]
    v = norm_codice(valore)
    nel_pdf = next((x.strip() for c in _corpus(pdf) for riga in [c, *c.splitlines()]
                    for x in [riga, *dividi_elenco(riga)]
                    if norm_codice(x) == v and _LOTTI_CON_TRATTINI.fullmatch(x.strip())), None)
    if nel_pdf is None:
        return [valore]
    pezzi = re.split(r"\s+-\s+", nel_pdf)
    if len({_forma(p) for p in pezzi}) == 1 and all(re.search(r"\d", p) and len(p) >= 5 for p in pezzi):
        return pezzi
    return [valore]


def _trovato(valore: str, pdf: PdfContent) -> bool:
    """Testi descrittivi: il valore deve coincidere con una sequenza di PAROLE INTERE consecutive del PDF
    (anche su più righe). Mai pezzi di parola: 'DIPROD' non è 'trovato' in 'di produzione'."""
    v = norm_codice(valore)
    if not v:
        return False
    for testo in _corpus(pdf):
        parole = [norm_codice(p) for p in testo.split()]
        for i in range(len(parole)):
            unite = ""
            for parola in parole[i:]:
                unite += parola
                if unite == v:
                    return True
                if not v.startswith(unite):
                    break
    return False


def _non_trovato(pdf: PdfContent) -> Stato:
    return Stato.DA_VERIFICARE if pdf.kind in ("image", "misto") else Stato.CONFLITTO


def _verifica(valore: str | None, pdf: PdfContent, trovato=_trovato) -> Campo:
    if not valore:
        return _MANCANTE
    if pdf.kind == "image":  # scansione: anche se c'è un po' di testo, la verifica è sempre umana
        return Campo(valore, Stato.DA_VERIFICARE)
    return Campo(valore, Stato.VERIFICATO if trovato(valore, pdf) else _non_trovato(pdf))


def _verifica_data(raw: str, pdf: PdfContent, sospette: set[str], riferimento: date) -> Campo:
    iso = norm_data(raw)
    if iso is None:
        gm = giorno_mese(raw)
        if gm is None:
            return Campo(raw, Stato.DA_VERIFICARE)  # refuso o formato illeggibile: mai verificato
        # "14 OTT": al pubblico resta com'è stampato; l'anno è dedotto e dichiarato nella nota.
        # Si verifica solo la parte stampata (che deve comparire nel PDF).
        d = deduci_anno(*gm, riferimento)
        nota = f"anno dedotto: {d.isoformat()}" if d else "anno non deducibile"
        if pdf.kind == "image" or d is None or d.isoformat() in sospette:
            return Campo(raw, Stato.DA_VERIFICARE, nota)
        return Campo(raw, Stato.VERIFICATO if _trovato(raw, pdf) else _non_trovato(pdf), nota)
    if pdf.kind == "image" or iso in sospette:
        return Campo(iso, Stato.DA_VERIFICARE)
    date_pdf = set().union(*(date_nel_testo(c) for c in _corpus(pdf)))
    return Campo(iso, Stato.VERIFICATO if iso in date_pdf else _non_trovato(pdf))


def _scadenze(lette: list[str], pdf: PdfContent, sospette: set[str], riferimento: date) -> list[Campo]:
    """Le scadenze lette, con gli intervalli ("dal 26/10/26 al 11/11/26": tutte le date in mezzo). Un intervallo
    vale come tale solo se il testo del PDF lo contiene; nelle scansioni resta da verificare, come ogni valore.
    Se il lettore ha diviso un intervallo in due date, lo si ricompone dal testo del PDF."""
    nel_pdf = set() if pdf.kind == "image" else set().union(*(intervalli_nel_testo(c) for c in _corpus(pdf)))
    campi: list[Campo] = []
    for s in lette:
        coppia = intervallo_date(s)
        if not coppia:
            campi += [_verifica_data(p, pdf, sospette, riferimento) for p in dividi_elenco(s, trattini=True)]
            continue
        a, b = (_verifica_data(p, pdf, sospette, riferimento) for p in coppia)
        if pdf.kind != "image" and (a.valore, b.valore) not in nel_pdf:
            a, b = replace(a, stato=Stato.DA_VERIFICARE), replace(b, stato=Stato.DA_VERIFICARE)
        campi += [replace(a, intervallo="dal"), replace(b, intervallo="al")]
    for inizio, fine in sorted(nel_pdf):
        i = next((k for k, c in enumerate(campi) if c.valore == inizio and not c.intervallo), None)
        j = next((k for k, c in enumerate(campi) if c.valore == fine and not c.intervallo), None)
        if i is not None and j is not None and i != j:
            secondo = replace(campi.pop(j), intervallo="al")
            i = next(k for k, c in enumerate(campi) if c.valore == inizio and not c.intervallo)
            campi[i] = replace(campi[i], intervallo="dal")
            campi.insert(i + 1, secondo)
    return campi


def _unisci_dal_al(lette: list[str]) -> list[str]:
    """ "DAL 24/10/2026" e "AL 12/11/2026" scritti in due caselle (Latteria Chiuro, 29/10): un intervallo solo."""
    fuori, i = [], 0
    while i < len(lette):
        if (i + 1 < len(lette) and re.match(r"\s*(?:dal|da)\b", lette[i], re.IGNORECASE)
                and re.match(r"\s*(?:al|a)\b", lette[i + 1], re.IGNORECASE)
                and intervallo_date(f"{lette[i]} {lette[i + 1]}")):
            fuori.append(f"{lette[i]} {lette[i + 1]}")
            i += 2
        else:
            fuori.append(lette[i])
            i += 1
    return fuori


def _rimando(s: str) -> bool:
    """La casella non ha il valore ma rimanda a un'altra: "LOTTI VARI - VEDI SOTTO", "VEDI SOTTO"."""
    return not re.search(r"\d", s) and bool(re.search(r"\bvedi\b|\bvedere\b", s, re.IGNORECASE))


# una voce "lotto + scadenza" di un elenco ("L0462026 TMC 31/03/2027"): il lotto apre la voce (inizio, o dopo
# parentesi, trattino, virgola, punto e virgola, due punti), così non si prende mai un pezzo di codice
_COPPIA = re.compile(r"(?:^|(?<=[(,;:\-]))\s*(?P<lotto>[A-Z0-9](?:[A-Z0-9./]*[A-Z0-9])?)\s+"
                     r"(?:T\.?M\.?C\.?|SCAD(?:ENZA|\.)?)\s*:?\s*(?P<data>\d{1,2}[./]\d{1,2}[./](?:\d{4}|\d{2}))(?!\d)",
                     re.IGNORECASE)


def _elenco_nelle_avvertenze(visto: VisionFields, avvertenze: Campo, pdf: PdfContent,
                             sospette: set[str]) -> tuple[list[Campo], list[Campo], Campo] | None:
    """Caselle lotto e scadenza che rimandano altrove e l'elenco "L0462026 TMC 31/03/2027 - L0662026 TMC …" scritto
    nelle avvertenze (Candyness, 23/11/2026): lotti e scadenze dall'elenco, nello stesso ordine, e le avvertenze
    senza l'elenco. Solo se le avvertenze sono nel PDF e l'elenco si legge tutto (fra una voce e l'altra solo
    separatori, nessuna cifra prima o dopo): altrimenti None e tutto resta com'era.
    Vale anche quando il lettore ha già preso lotti (e scadenze) dall'elenco, come fa gpt-4.1-mini: purché siano
    esattamente quelli dell'elenco, nello stesso ordine."""
    if not visto.lotti or avvertenze.stato not in (Stato.VERIFICATO, Stato.DA_VERIFICARE):
        return None
    testo = avvertenze.valore
    coppie = list(_COPPIA.finditer(testo))
    if not coppie or re.search(r"\d", testo[:coppie[0].start()]) or re.search(r"\d", testo[coppie[-1].end():]):
        return None
    if any(not re.fullmatch(r"\s*[-,;]\s*", testo[a.end():b.start()]) for a, b in zip(coppie, coppie[1:])):
        return None
    date_iso = [norm_data(m["data"]) for m in coppie]
    if None in date_iso:
        return None
    scadenze_rimandano = all(map(_rimando, visto.scadenze))
    rimandano = all(map(_rimando, visto.lotti)) and scadenze_rimandano
    letti = [norm_codice(p) for l in visto.lotti for p in dividi_elenco(l)]
    espansi = (letti == [norm_codice(m["lotto"]) for m in coppie]
               and (scadenze_rimandano or [norm_data(s) for s in visto.scadenze] == date_iso))
    if not (rimandano or espansi):
        return None
    lotti = [Campo(m["lotto"], avvertenze.stato) for m in coppie]
    scadenze = [Campo(d, Stato.DA_VERIFICARE if d in sospette else avvertenze.stato) for d in date_iso]
    prima = re.sub(r"(?:\b(?:elenco\s+)?lott[oi]\b\s*:?\s*)?\(?\s*$", "", testo[:coppie[0].start()],
                   flags=re.IGNORECASE)
    dopo = re.sub(r"^\s*\)?\s*\.?", "", testo[coppie[-1].end():])
    resto = f"{prima.strip()} {dopo.strip()}".strip()
    return lotti, scadenze, (_verifica(resto, pdf) if resto else avvertenze)


def _notifica_rasff(testo: str) -> bool:
    """Il rapporto della notifica europea (iRASFF) allegato al posto del modulo: lo riconoscono le sue voci fisse,
    non la parola RASFF, che un modulo vero può citare nel motivo."""
    t = testo.lower()
    return "notification number:" in t and "notification reference:" in t


def riconcilia(entry: ArchiveEntry, pdf: PdfContent | None, visto: VisionFields | None) -> Richiamo:
    base = dict(archive_ids=(entry.id,), marca=entry.marca, prodotto=entry.titolo,
                data_pubblicazione=entry.data_pubblicazione, motivo_categoria=entry.motivo_categoria)
    if pdf is None or visto is None:
        return Richiamo(**base, tipo_avviso="sconosciuto", pdf_kind="assente", lotti=[], scadenze=[],
                        peso_volume=_MANCANTE, produttore=_MANCANTE, sede_stabilimento=_MANCANTE,
                        motivo=_MANCANTE, avvertenze=_MANCANTE, note=["nessun PDF leggibile allegato all'avviso"],
                        incompleto=True, da_rileggere=True)
    note, incompleto = [], False
    if visto.marchio and norm_codice(visto.marchio) != norm_codice(entry.marca):
        note.append(f"marca diversa: archivio {entry.marca!r}, modulo {visto.marchio!r}")
    # la data del modulo e quella di pubblicazione sono le confusioni tipiche con la scadenza
    sospette = {d for d in (norm_data(visto.data_modulo or ""), entry.data_pubblicazione.isoformat()) if d}
    iso_modulo = norm_data(visto.data_modulo or "")
    riferimento = date.fromisoformat(iso_modulo) if iso_modulo and len(iso_modulo) == 10 else entry.data_pubblicazione
    lette = []
    for s in visto.scadenze:
        # una scadenza senza cifre è una data solo se dice "tutte" (La Quercia, 26/10: nella casella "AVVERTENZE")
        if not re.search(r"\d", s) and not s.strip().lower().startswith("tutt"):
            note.append(f"scadenza {s!r} non è una data: tolta")
        else:
            lette.append(s)
    scadenze = _scadenze(_unisci_dal_al(lette), pdf, sospette, riferimento)
    for c in scadenze:
        if c.nota and c.nota.startswith("anno dedotto"):
            note.append(f"scadenza {c.valore!r} senza anno: {c.nota} (dalla data del modulo)")
    if any(c.valore in sospette for c in scadenze):
        note.append("scadenza uguale alla data del modulo o di pubblicazione: da controllare")
    lotti = []
    letti = [p for l in visto.lotti for p in dividi_elenco(l)]  # "L1; L2" in una voce → due lotti
    for l in dict.fromkeys(letti, None):  # stesso lotto ripetuto nella lettura: una voce sola
        if any(norm_codice(l) == norm_codice(c.valore) for c in lotti):
            continue
        campo = _verifica(l, pdf, _codice_trovato)
        if visto.codice_stabilimento and norm_codice(l) == norm_codice(visto.codice_stabilimento):
            campo = Campo(l, Stato.DA_VERIFICARE)
            note.append(f"il lotto {l!r} coincide con il codice dello stabilimento: caselle forse scambiate")
        if re.match(r"\s*[-/.]", l):  # "V262871-019, -020, -021" (Salame magro, 24/11/2026): pezzo, non lotto intero
            campo = Campo(l, Stato.DA_VERIFICARE)
            note.append(f"lotto abbreviato {l!r}: è il pezzo finale di un codice precedente, da verificare")
        pezzi = _dividi_trattini(l, pdf)  # la casella si verifica intera, i pezzi ne prendono lo stato
        lotti += ([Campo(p, campo.stato) for p in pezzi
                   if not any(norm_codice(p) == norm_codice(c.valore) for c in lotti)] if len(pezzi) > 1 else [campo])
    avvertenze = _verifica(visto.avvertenze, pdf)
    elenco = _elenco_nelle_avvertenze(visto, avvertenze, pdf, sospette)
    if elenco:
        lotti, scadenze, avvertenze = elenco
        note = [n for n in note if not n.endswith("non è una data: tolta")]
        note.append(f"lotti e scadenze dall'elenco nelle avvertenze (casella lotto: {visto.lotti[0]!r})")
    if _notifica_rasff(pdf.text):
        incompleto = True
        note.append("l'allegato è la notifica RASFF, non il modulo del Ministero: la scadenza non c'è "
                    "(la data accanto al lotto è quella di produzione)")
    if pdf.pagine_totali > len(pdf.pagine_jpg):
        incompleto = True
        note.append(f"il PDF ha {pdf.pagine_totali} pagine, lette solo {len(pdf.pagine_jpg)}: possibili lotti mancanti")
    return Richiamo(
        **base, tipo_avviso=visto.tipo_avviso, pdf_kind=pdf.kind,
        lotti=lotti, scadenze=scadenze,
        peso_volume=_verifica(visto.peso_volume, pdf), produttore=_verifica(visto.produttore, pdf),
        sede_stabilimento=_verifica(visto.sede_stabilimento, pdf), motivo=_verifica(visto.motivo, pdf),
        avvertenze=avvertenze, note=note, incompleto=incompleto,
        denominazione=_verifica(visto.denominazione, pdf) if visto.denominazione else None,
        marchio=_verifica(visto.marchio, pdf) if visto.marchio else None,
    )
