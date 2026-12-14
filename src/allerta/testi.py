"""Testi del post da modelli fissi: nessun testo è scritto dall'AI (spec, sezione 12)."""
import html
import re
from datetime import date
from pathlib import Path

from .episodi import MARCHI_GENERICI, Episodio, Prodotto
from .maiuscole import frase
from .schede import Scheda, norm_testo, punteggiatura

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre"]
BASE_PDF = "https://www.salute.gov.it/new"
MAX_INSTAGRAM = 2200
# quanti prodotti valgono per tutti i lotti (quanti_tutti): mai "solo i lotti indicati" se il modulo dice "TUTTI I LOTTI"
RIGUARDA = {"nessuno": "L'avviso riguarda solo i lotti indicati.", "tutti": "L'avviso riguarda tutti i lotti.",
            "alcuni": "Per alcuni prodotti l'avviso riguarda tutti i lotti."}
NOTA_TELEGRAM = {"nessuno": "Riguarda solo i lotti indicati.", "tutti": "Riguarda tutti i lotti.",
                 "alcuni": "Per alcuni prodotti riguarda tutti i lotti."}


def _iso(valore: str) -> date | None:
    try:
        return date.fromisoformat(valore)
    except (TypeError, ValueError):
        return None


def _mese_anno(valore: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d{4})-(\d{2})", valore or "")      # "FEBBRAIO 2027" normalizzata dalla tappa 1
    return (int(m.group(2)), int(m.group(1))) if m and 1 <= int(m.group(2)) <= 12 else None


def data_mostrata(valore: str) -> str:
    d = _iso(valore)
    if d:
        return d.strftime("%d/%m/%Y")
    ma = _mese_anno(valore)
    return f"{ma[0]:02d}/{ma[1]}" if ma else valore


def formato(valore: str) -> str:
    return re.sub(r"(\d)\s*(kg|g|ml|l)\b", r"\1 \2", valore, flags=re.IGNORECASE)


# ---------------- dati dell'episodio (solo campi verificati) ----------------
def _verificato(r: dict, campo: str) -> str | None:
    c = r.get(campo) or {}
    return (c.get("valore") or "").strip() or None if c.get("stato") == "verificato" else None


def _unici(valori: list[str]) -> list[str]:
    return list(dict.fromkeys(valori))


def lotti(p: Prodotto) -> list[str]:
    return [c["valore"] for c in p.richiamo["lotti"]]


def scadenze(p: Prodotto) -> list[str]:
    return [c["valore"] for c in p.richiamo["scadenze"]]


def _voci_scadenza(p: Prodotto) -> list[tuple]:
    """Date singole (v,) e intervalli (inizio, fine): un intervallo vale per tutte le date in mezzo."""
    campi, voci, i = p.richiamo["scadenze"], [], 0
    while i < len(campi):
        if campi[i].get("intervallo") == "dal" and i + 1 < len(campi) and campi[i + 1].get("intervallo") == "al":
            voci.append((campi[i]["valore"], campi[i + 1]["valore"]))
            i += 2
        else:
            voci.append((campi[i]["valore"],))
            i += 1
    return voci


SCADENZA_NON_INDICATA = "non indicata nell'avviso"   # casella vuota nel modulo (es. ortaggi freschi)
_TUTTI = {"tutti i lotti", "tutti"}


def tutti_i_lotti(p: Prodotto) -> bool:
    """Il modulo dice che il richiamo vale per tutti i lotti (9/11/2026: "TUTTI I LOTTI"): niente frasi "solo"."""
    ll = lotti(p)
    return bool(ll) and all(" ".join((v or "").lower().split()) in _TUTTI for v in ll)


def quanti_tutti(ep: Episodio) -> str:
    """ "tutti", "alcuni" o "nessuno": quanti prodotti dell'episodio valgono per tutti i lotti."""
    n = sum(tutti_i_lotti(p) for p in ep.prodotti)
    return "nessuno" if n == 0 else "tutti" if n == len(ep.prodotti) else "alcuni"


def senza_scadenze(ep: Episodio) -> bool:
    return not any(scadenze(p) for p in ep.prodotti)


def scadenze_mostrate(p: Prodotto) -> list[str]:
    """ "29/05/2027" oppure "dal 26/10/2026 al 11/11/2026"; "?" per un valore mancante (solo nei controlli);
    nessuna scadenza nel modulo: "non indicata nell'avviso" (decisione dell'utente, 14/11/2026)."""
    if not p.richiamo["scadenze"]:
        return [SCADENZA_NON_INDICATA]
    d = lambda v: data_mostrata(v) if v else "?"  # noqa: E731
    return [f"dal {d(v[0])} al {d(v[1])}" if len(v) == 2 else d(v[0]) for v in _voci_scadenza(p)]


def formato_di(p: Prodotto) -> str | None:
    """Il formato verificato, se non è già scritto nel titolo ("Snack Sticks, 80g" non diventa "… 80g (80 g)")."""
    v = _verificato(p.richiamo, "peso_volume")
    if not v:
        return None
    compatto = lambda t: re.sub(r"\s+", "", t).lower()  # noqa: E731
    return None if compatto(v) in compatto(p.titolo) else formato(v)


def riga_allergeni(allergeni: tuple[str, ...]) -> str | None:
    if not allergeni:
        return None
    etich = "Allergene non dichiarato" if len(allergeni) == 1 else "Allergeni non dichiarati"
    return f"{etich} in questo richiamo: {', '.join(allergeni)}"


def motivo(ep: Episodio) -> str:
    """Il motivo ufficiale parola per parola; se è tutto in maiuscolo, con le maiuscole di una frase normale."""
    return frase(punteggiatura(ep.prodotti[0].richiamo["motivo"].get("valore")).strip().rstrip("."), ep.marca)  # vuoto solo in anteprima


def avvertenze(ep: Episodio) -> str:
    return frase(punteggiatura(ep.prodotti[0].richiamo["avvertenze"].get("valore")).strip().rstrip("."), ep.marca)


def marca_vera(ep: Episodio) -> str | None:
    """Il marchio, se ce n'è uno vero: "No brand" non si mostra e non si legge come marca."""
    return None if norm_testo(ep.marca) in MARCHI_GENERICI else ep.marca


def data_con_articolo(iso: str) -> str:
    """"il 13 ottobre 2026", "l'8 ottobre 2026", "l'11 ottobre 2026", "il 1° ottobre 2026"."""
    d = date.fromisoformat(iso)
    giorno = "1°" if d.day == 1 else str(d.day)
    articolo = "l'" if d.day in (8, 11) else "il "
    return f"{articolo}{giorno} {MESI[d.month - 1]} {d.year}"


def _hashtag(ep: Episodio) -> str:
    tag = ["#richiamoalimentare", "#sicurezzaalimentare"]
    marca = re.sub(r"\W", "", ep.marca)
    if norm_testo(ep.marca) not in MARCHI_GENERICI and marca:
        tag.append("#" + marca)
    return " ".join(tag[:5])


def _riga_prodotto(p: Prodotto) -> str:
    f = formato_di(p)
    return (f"• {p.titolo}{f' ({f})' if f else ''} – lotto {', '.join(lotti(p))} – "
            f"scadenza {', '.join(scadenze_mostrate(p))}")


def _produttori(ep: Episodio) -> list[str]:
    def riga(p):
        prod, sede = _verificato(p.richiamo, "produttore"), _verificato(p.richiamo, "sede_stabilimento")
        return f"{prod}{f' – {sede}' if sede else ''}" if prod else None
    righe = [(p.titolo, riga(p)) for p in ep.prodotti]
    valori = _unici([r for _, r in righe if r])
    if not valori:
        return []
    if len(valori) == 1 and all(r for _, r in righe):
        return [f"Produttore: {valori[0]}"]
    return [f"Produttore ({t}): {r}" for t, r in righe if r]


def _cosa(ep: Episodio) -> str:
    return ep.prodotti[0].titolo if len(ep.prodotti) == 1 else f"{len(ep.prodotti)} prodotti"


def _testata(ep: Episodio) -> str:
    m = marca_vera(ep)
    return f"RICHIAMO – {m}: {_cosa(ep)}" if m else f"RICHIAMO – {_cosa(ep)}"


def testi_post(ep: Episodio, scheda: Scheda | None, statistiche: tuple[str, ...],
               allergeni: tuple[str, ...] = ()) -> dict[str, str]:
    def componi(elenco: list[str], link: bool) -> str:
        parti = [_testata(ep), "", *elenco, "", f"Motivo: {motivo(ep)}.", f"Avvertenze: {avvertenze(ep)}."]
        if scheda:
            parti += ["", f"ℹ️ {scheda.nome} – {scheda.cos_e}"]
            parti += [f"{riga_allergeni(allergeni)}."] if allergeni else []
            parti += [f"Dove si trova: {scheda.dove_si_trova}"]
            parti += [scheda.limite_legge] if scheda.limite_legge else []
            parti += [f"📊 {s}." for s in statistiche]
        parti += ["", *_produttori(ep),
                  f"Fonte: Ministero della Salute, avviso pubblicato {data_con_articolo(ep.data.isoformat())}."]
        if link:
            parti += [f"Avviso ufficiale: {BASE_PDF}{u}" for p in ep.prodotti for e in p.avvisi for u in e.pdf_urls]
        parti += ["", f"{RIGUARDA[quanti_tutti(ep)]}\nGiralo a chi potrebbe averlo in casa.", "", _hashtag(ep)]
        return "\n".join(parti)

    elenco = ["Riguarda solo:" if quanti_tutti(ep) == "nessuno" else "Riguarda:",
              *(_riga_prodotto(p) for p in ep.prodotti)]
    instagram = componi(elenco, link=False)
    if len(instagram) > MAX_INSTAGRAM:
        instagram = componi(["Elenco completo nelle immagini."], link=False)
    return {"post_completo": componi(elenco, link=True), "post_instagram": instagram}


# ---------------- parole vietate ----------------
def carica_parole_vietate(percorso: Path) -> list[str]:
    righe = Path(percorso).read_text(encoding="utf-8").splitlines()
    return [r.strip() for r in righe if r.strip() and not r.strip().startswith("#")]


def parole_vietate_in(testo: str, elenco: list[str], esenti: list[str]) -> list[str]:
    """Parole o frasi intere vietate nel testo, dopo aver tolto i brani esenti (testi ufficiali e schede)."""
    t = norm_testo(testo)
    for brano in sorted((norm_testo(x) for x in esenti if x), key=len, reverse=True):
        t = t.replace(brano, " ")
    return [v for v in elenco if re.search(rf"(?<!\w){re.escape(norm_testo(v))}(?!\w)", t)]


# ---------------- didascalia Telegram (un messaggio solo, al massimo 1.024 caratteri visibili) ----------------
MAX_DIDASCALIA = 1024
e = html.escape          # ogni dato va protetto: la didascalia è in HTML (grassetto, lotto copiabile, link)


def lunghezza_telegram(testo: str) -> int:
    """Telegram conta in unità UTF-16: un'emoji come 📊 vale 2."""
    return len(testo.encode("utf-16-le")) // 2


def testo_visibile(didascalia: str) -> str:
    """Quello che si legge: senza tag e senza indirizzi dei link (il limite di 1.024 conta solo questo)."""
    return html.unescape(re.sub(r"<[^>]+>", "", didascalia))


def _maiuscola(t: str) -> str:
    return t[:1].upper() + t[1:]


def _blocco_telegram(p: Prodotto, con_nome: bool) -> str:
    righe = [e(p.titolo + (f" ({formato_di(p)})" if formato_di(p) else ""))] if con_nome else []
    righe += [f"🔢 Lotto {' · '.join(f'<code>{e(x)}</code>' for x in lotti(p))}",
              f"📅 Scadenza {e(' · '.join(scadenze_mostrate(p)))}"]
    return "\n".join(righe)


def didascalia_telegram(ep: Episodio, scheda: Scheda | None, statistiche: tuple[str, ...],
                        allergeni: tuple[str, ...] = ()) -> str | None:
    """Parte "sempre" (spec, sezione 13), poi i facoltativi in ordine finché ci stanno; None se la parte
    "sempre" non entra neppure con l'elenco spostato nelle immagini. Stile (decisione dell'utente, 21/10/2026):
    messaggio principale in testa, grassetto solo su titolo ed etichette, un'icona per riga chiave, righe
    collegate attaccate e blocchi separati da una riga vuota, link su una riga sua."""
    m, uno = marca_vera(ep), len(ep.prodotti) == 1
    p0 = ep.prodotti[0]
    cosa = (p0.titolo + (f" ({formato_di(p0)})" if formato_di(p0) else "")) if uno else f"{len(ep.prodotti)} prodotti"
    titolo = f"⚠️ <b>Richiamo{' ' + e(m) if m else ''}: {e(cosa)}</b>"
    if scheda:                   # il motivo in breve, da dati verificati: l'allergene riconosciuto o il nome della scheda
        breve = (f"{' e '.join(allergeni)} non dichiarat{'o' if len(allergeni) == 1 else 'i'}" if allergeni
                 else scheda.nome)
        titolo += f"\n<i>{e(_maiuscola(breve))}</i>"
    cosa_fare = f"<b>Motivo:</b> {e(motivo(ep))}.\n<b>Cosa fare:</b> {e(avvertenze(ep))}."
    primo_pdf = next((u for p in ep.prodotti for a in p.avvisi for u in a.pdf_urls), "")
    link = f"📄 <a href=\"{e(BASE_PDF + primo_pdf)}\">Avviso ufficiale del Ministero</a> · {ep.data:%d/%m/%Y}"
    hashtag = e(_hashtag(ep).replace(" #sicurezzaalimentare", ""))
    if uno:
        elenchi = [_blocco_telegram(p0, False), "📋 Elenco completo nelle immagini."]
    else:
        elenchi = ["\n\n".join(_blocco_telegram(p, True) for p in ep.prodotti), "📋 Elenco completo nelle immagini."]

    def componi(elenco: str, statistica: bool, giralo: bool, tag: bool) -> str:
        nota = NOTA_TELEGRAM[quanti_tutti(ep)] + (" Giralo a chi potrebbe averlo in casa." if giralo else "")
        parti = [titolo, elenco, cosa_fare]
        if statistica:
            parti.append(f"📊 {e(_maiuscola(statistiche[0]))}.")
        parti.append(f"{link}\n<i>{nota}</i>" + (f"\n{hashtag}" if tag else ""))
        return "\n\n".join(parti)

    lunga = lambda t: lunghezza_telegram(testo_visibile(t)) > MAX_DIDASCALIA  # noqa: E731
    elenco = next((x for x in elenchi if not lunga(componi(x, False, False, False))), None)
    if elenco is None:
        return None
    scelti: list[bool] = []
    # in ordine: se uno non entra, non entrano neppure i successivi (statistica, "Giralo", hashtag)
    for disponibile in (bool(scheda and statistiche), True, True):
        if not disponibile or lunga(componi(elenco, *(scelti + [True] + [False] * (2 - len(scelti))))):
            break
        scelti.append(True)
    scelti += [False] * (3 - len(scelti))
    return componi(elenco, *scelti)
