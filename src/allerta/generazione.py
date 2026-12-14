"""Generazione di un episodio: card, elenco, testi e manifest in una cartella (spec, sezione 12)."""
import hashlib
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .approfondimento import approfondisci
from .episodi import Episodio, marca_mostrata, titolo_mostrato
from .foto import foto_prodotto
from .grafica import MAX_RIGHE_CARD, RIGHE_PER_ELENCO, VERSIONE_MODELLI, Grafica, TestoTroppoLungo
from .models import ArchiveEntry
from .schede import Scheda, riconosci
from .testi import avvertenze, didascalia_telegram, motivo, parole_vietate_in, testi_post, testo_visibile


@dataclass(frozen=True)
class Contesto:
    schede: list[Scheda]
    avvisi: list[ArchiveEntry]
    estrazioni: list[dict]
    parole_vietate: list[str]
    cartella_avvisi: Path          # dove stanno i PDF (dati/avvisi)


@dataclass(frozen=True)
class Esito:
    stato: str                     # "pronto" | "da_controllare"
    motivi: tuple[str, ...]
    cartella: Path | None


def scegli_approfondimento(ep: Episodio, ctx: Contesto, anteprima: bool = False) -> tuple[Scheda | None, tuple[str, ...]]:
    primo = ep.prodotti[0].richiamo
    trovate, _ = riconosci((primo.get("motivo") or {}).get("valore"), ctx.schede)   # nell'ordine del motivo
    scheda = next((s for s in trovate if anteprima or s.revisionata), None)
    a = approfondisci(primo, ctx.schede, ctx.avvisi, ctx.estrazioni)
    return scheda, tuple(s.testo for s in a.statistiche)


def _richiami(ep: Episodio) -> dict:
    """I dati che contano per le impronte. Il nome letto nel modulo conta solo quando diventa il nome mostrato:
    rileggere un richiamo (ora con il nome del modulo) non cambia nulla se il titolo resta quello del sito."""
    dati = {"ids": list(ep.ids),
            "richiami": [{k: v for k, v in p.richiamo.items() if k not in ("denominazione", "marchio")}
                         if p.richiamo else None for p in ep.prodotti]}
    if any(p.titolo_sito for p in ep.prodotti):
        # il nome come scritto (sito o modulo), non come mostrato: le maiuscole normalizzate non contano
        dati["titoli"] = [titolo_mostrato(p.avvisi[0].titolo, p.richiamo)[0] for p in ep.prodotti]
    # lo stesso per la marca: conta solo quando quella del modulo prende il posto di quella del sito
    e = ep.prodotti[0].avvisi[0]
    sito = e.marca
    if (marca := marca_mostrata(sito, ep.prodotti[0].richiamo, e.titolo)) != sito:
        dati["marca"] = marca
    return dati


def impronta(ep: Episodio, scheda: Scheda | None, statistiche: tuple[str, ...]) -> str:
    dati = {**_richiami(ep),
            "scheda": [scheda.id, scheda.revisionata] if scheda else None, "statistiche": list(statistiche),
            "modelli": VERSIONE_MODELLI}
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# Prefisso dell'impronta delle righe dei contenuti salvate per i dati (in attesa, da controllare): mai uguale a quella
# di un contenuto generato. Senza approfondimento né statistiche le due coincidevano e un richiamo confermato finiva
# tra i "già fatti" senza essere generato mai (difetto trovato il 14/11/2026).
DATI = "dati:"


def impronta_dati(ep: Episodio) -> str:
    """Solo i dati del richiamo: vale per conferme e scarti, che non devono decadere con un nuovo formato dei testi."""
    dati = _richiami(ep)
    return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _esenti(ep: Episodio, scheda: Scheda | None) -> list[str]:
    """Testi ufficiali riportati parola per parola e testi della scheda: non passano dal controllo delle parole."""
    esenti = [motivo(ep), avvertenze(ep), ep.marca, *(p.titolo for p in ep.prodotti)]
    for p in ep.prodotti:
        esenti += [(p.richiamo.get(c) or {}).get("valore") or "" for c in ("produttore", "sede_stabilimento")]
    if scheda:
        esenti += [scheda.nome, scheda.cos_e, scheda.dove_si_trova, scheda.effetti, scheda.quando_rischio,
                   scheda.limite_legge or ""]
    return esenti


def genera_episodio(ep: Episodio, ctx: Contesto, uscite: Path, grafica: Grafica, anteprima: bool = False) -> Esito:
    scheda, statistiche = scegli_approfondimento(ep, ctx, anteprima)
    # quale allergene manca (dal motivo ufficiale): si nomina nella card 2 e nel post
    allergeni = tuple(riconosci(motivo(ep), ctx.schede)[1]) if scheda else ()
    testi = testi_post(ep, scheda, statistiche, allergeni)
    # Telegram: un messaggio solo, album di al massimo 10 immagini e didascalia di al massimo 1.024 caratteri
    didascalia = didascalia_telegram(ep, scheda, statistiche, allergeni)
    if didascalia is None:
        return Esito("da_controllare", ("didascalia Telegram oltre 1.024 caratteri anche senza elenco",), None)
    n = len(ep.prodotti)
    immagini = 1 + bool(scheda) + (-(-n // RIGHE_PER_ELENCO) if n > MAX_RIGHE_CARD else 0)
    if immagini > 10:
        return Esito("da_controllare", (f"più di 10 immagini per Telegram ({immagini})",), None)
    testi = {**testi, "didascalia_telegram": didascalia}
    tutto = "\n".join(testo_visibile(v) if k == "didascalia_telegram" else v for k, v in testi.items())
    vietate = parole_vietate_in(tutto, ctx.parole_vietate, _esenti(ep, scheda))
    if vietate:
        return Esito("da_controllare", (f"parole vietate: {', '.join(vietate)}",), None)

    foto = []
    for p in ep.prodotti:
        pdf = ctx.cartella_avvisi / f"{p.avvisi[0].slug}.pdf"
        try:
            foto.append(foto_prodotto(pdf.read_bytes()) if pdf.exists() else None)
        except Exception:          # PDF rovinato: la card esce senza foto, mai con una foto sbagliata
            foto.append(None)

    finale, tmp = uscite / ep.chiave, uscite / f"{ep.chiave}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        compatta = False
        try:
            card = grafica.card_avviso(ep, foto, anteprima)
        except TestoTroppoLungo:
            if not 1 < len(ep.prodotti) <= MAX_RIGHE_CARD:
                raise
            # fino a 4 prodotti che non ci stanno (foto e testi lunghi): 3 nella card, tutti nell'immagine dell'elenco
            compatta = True
            card = grafica.card_avviso(ep, foto, anteprima, compatta=True)
        (tmp / "card_1_avviso.png").write_bytes(card)
        if scheda:
            (tmp / "card_2_approfondimento.png").write_bytes(grafica.card_approfondimento(scheda, statistiche, anteprima, allergeni))
        for k, png in enumerate(grafica.elenco(ep, anteprima, compatta=compatta), 1):
            (tmp / f"elenco_{k}.png").write_bytes(png)
        for nome, testo in testi.items():
            (tmp / f"{nome}.txt").write_text(testo, encoding="utf-8")
    except TestoTroppoLungo as e:
        shutil.rmtree(tmp, ignore_errors=True)
        return Esito("da_controllare", (f"testo troppo lungo: {e}",), None)

    file = sorted(p.name for p in tmp.iterdir())
    manifest = {"chiave": ep.chiave, "ids": list(ep.ids), "impronta": impronta(ep, scheda, statistiche),
                "generato_il": datetime.now(timezone.utc).isoformat(timespec="seconds"), "file": file,
                "approfondimento": scheda.id if scheda else None, "anteprima": anteprima}
    (tmp / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.rmtree(finale, ignore_errors=True)
    tmp.rename(finale)
    return Esito("pronto", (), finale)
