import logging
import re
from dataclasses import replace
from datetime import datetime

from .models import ArchiveEntry, Campo, Richiamo
from .normalize import norm_codice

log = logging.getLogger(__name__)


def parse_nodes(nodes: list[dict]) -> list[ArchiveEntry]:
    """Converte i nodi dell'archivio del Ministero; salta depubblicati, senza data o con data malformata."""
    out = []
    for n in nodes:
        if n.get("field_depubblicato") or not n.get("dataPubblicazione"):
            continue
        try:
            data = datetime.strptime(n["dataPubblicazione"], "%d/%m/%Y").date()
        except ValueError:
            log.warning("data malformata per %s: %r", n.get("id"), n["dataPubblicazione"])
            continue
        rel = n.get("relationships") or {}
        files = rel.get("field_file_allegato") or []
        try:
            id_, percorso = n["id"], n["path"]["alias"].rstrip("/")
            slug = percorso.rsplit("/", 1)[-1]
        except (KeyError, TypeError, AttributeError):
            log.warning("nodo d'archivio senza id o percorso, saltato: %r", n.get("title"))
            continue
        out.append(ArchiveEntry(
            id=id_, slug=slug, percorso=percorso,
            titolo=(n.get("title") or "").strip(), marca=(n.get("field_marca") or "").strip(),
            data_pubblicazione=data,
            motivo_categoria=(rel.get("field_motivo_segnalazione") or {}).get("name") or "",
            pdf_urls=tuple(f["url"] for f in files if f.get("filemime") == "application/pdf"),
        ))
    return out


def ids_ritirati(nodes: list[dict]) -> tuple[set[str], set[str]]:
    """(ritirati, pubblicati): gli id dei nodi che il Ministero ha depubblicato e di quelli oggi pubblicati. Un nodo
    che manca dall'elenco non conta: ritirato è solo ciò che porta field_depubblicato."""
    ritirati, pubblicati = set(), set()
    for n in nodes:
        if n.get("id"):
            (ritirati if n.get("field_depubblicato") else pubblicati).add(n["id"])
    return ritirati, pubblicati


def _norm_testo(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def raggruppa(entries: list[ArchiveEntry]) -> list[list[ArchiveEntry]]:
    """Stesso giorno + stessa marca + stesso titolo = stesso richiamo con più lotti. Mantiene l'ordine."""
    gruppi: dict[tuple, list[ArchiveEntry]] = {}
    for e in entries:
        gruppi.setdefault((e.data_pubblicazione, _norm_testo(e.marca), _norm_testo(e.titolo)), []).append(e)
    return list(gruppi.values())


def _senza_doppioni(campi: list[Campo]) -> list[Campo]:
    visti, out = set(), []
    for c in campi:
        k = norm_codice(c.valore or "")
        if k not in visti:
            visti.add(k)
            out.append(c)
    return out


def unisci(richiami: list[Richiamo]) -> Richiamo:
    """Unisce i richiami di un gruppo: lotti e scadenze sommati senza doppioni, il resto dal primo."""
    primo = next((r for r in richiami if r.pdf_kind != "assente"), richiami[0])
    return replace(
        primo,
        archive_ids=tuple(i for r in richiami for i in r.archive_ids),
        lotti=_senza_doppioni([c for r in richiami for c in r.lotti]),
        scadenze=_senza_doppioni([c for r in richiami for c in r.scadenze]),
        note=[n for r in richiami for n in r.note],
        incompleto=any(r.incompleto for r in richiami),
        da_rileggere=any(r.da_rileggere for r in richiami),
    )
