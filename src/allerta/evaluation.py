import csv
from dataclasses import dataclass
from pathlib import Path

from .normalize import norm_codice, norm_data


@dataclass(frozen=True)
class Esito:
    chiave: str
    campo: str
    atteso: str
    ottenuto: str | None
    stato: str
    corretto: bool


def _confronta_lista(chiave, campo, estratti: list[dict], attesi: list[str], norm, pronto: bool) -> list[Esito]:
    per_norma = {norm(e["valore"] or ""): e for e in estratti}
    esiti, usati = [], set()
    for a in attesi:
        k = norm(a)
        e = per_norma.get(k)
        if e:
            usati.add(k)
            esiti.append(Esito(chiave, campo, a, e["valore"], e["stato"], True))
        else:
            # un lotto saltato in un richiamo segnato "pronto" uscirebbe incompleto senza revisione
            esiti.append(Esito(chiave, campo, a, None, "mancante_in_pronto" if pronto else "mancante", False))
    for k, e in per_norma.items():
        if k not in usati:
            esiti.append(Esito(chiave, campo, "", e["valore"], e["stato"], False))
    return esiti


def _norm_scadenza(s: str) -> str:
    return norm_data(s) or norm_codice(s)


def confronta(chiave: str, estratto: dict, lotti_attesi: list[str], scadenze_attese: list[str]) -> list[Esito]:
    pronto = bool(estratto.get("pronto"))
    return (_confronta_lista(chiave, "lotto", estratto["lotti"], lotti_attesi, norm_codice, pronto)
            + _confronta_lista(chiave, "scadenza", estratto["scadenze"], scadenze_attese, _norm_scadenza, pronto))


_SILENZIOSI = ("verificato", "mancante_in_pronto")


def riepilogo(esiti: list[Esito]) -> dict:
    sbagliati = [e for e in esiti if not e.corretto]
    return {
        "totale": len(esiti),
        "corretti": sum(e.corretto for e in esiti),
        "segnalati": sum(e.stato not in _SILENZIOSI for e in sbagliati),
        "errori_silenziosi": sum(e.stato in _SILENZIOSI for e in sbagliati),
    }


def valuta_golden(righe: list[dict], per_id: dict, cartella: Path, estrattore) -> tuple[list[Esito], list[str]]:
    """Ricostruisce ogni richiamo del golden dai file locali e lo confronta. Restituisce esiti e avvisi."""
    from .pipeline import estrai_gruppo
    esiti, avvisi = [], []
    for riga in righe:
        ids = riga["chiave"].split("|")
        mancanti = [i for i in ids if i not in per_id]
        if mancanti:
            avvisi.append(f"chiave {riga['chiave']!r} non presente nell'archivio locale: saltata")
            continue
        r = estrai_gruppo([per_id[i] for i in ids], cartella, estrattore)
        esiti += confronta(riga["chiave"], r.to_dict(), riga["lotti"], riga["scadenze"])
    return esiti, avvisi


def _lista(s: str) -> list[str]:
    return [x.strip() for x in s.split("|") if x.strip()]


def leggi_golden(path: Path) -> list[dict]:
    """Righe del golden compilate (con almeno un lotto). Separatore ';', più valori separati da '|'."""
    with open(path, encoding="utf-8", newline="") as f:
        righe = list(csv.DictReader(f, delimiter=";"))
    return [{"chiave": r["chiave"], "lotti": _lista(r["lotti"]), "scadenze": _lista(r["scadenze"])}
            for r in righe if _lista(r["lotti"])]
