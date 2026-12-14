from datetime import date

from allerta.approfondimento import approfondisci
from allerta.models import ArchiveEntry
from allerta.schede import Fonte, Scheda

LISTERIA = Scheda(id="listeria", nome="Listeria", categoria="batterio", sinonimi=(r"listeri",), cos_e="x",
                  dove_si_trova="x", effetti="x", quando_rischio="x", limite_legge=None,
                  fonti=(Fonte("t", "https://x"),), verificata_il=date(2026, 10, 18), revisionata_da="F")
AVVISI = [ArchiveEntry(id="a", slug="a", titolo="Mozzarella", marca="Zeta", data_pubblicazione=date(2026, 10, 9),
                       motivo_categoria="Richiamo per rischio microbiologico", pdf_urls=())]


def _r(motivo):
    return {"archive_ids": ["a"], "marca": "Zeta", "prodotto": "Mozzarella",
            "motivo_categoria": "Richiamo per rischio microbiologico", "data_pubblicazione": "2026-10-09",
            "motivo": {"valore": motivo, "stato": "verificato"}}


def test_approfondimento_completo_e_serializzabile():
    a = approfondisci(_r("presenza di Listeria monocytogenes"), [LISTERIA], AVVISI, [])
    d = a.to_dict()
    assert [s["id"] for s in d["schede"]] == ["listeria"]
    assert d["statistiche"] == []          # primo richiamo per Listeria e per il marchio: niente da dire
    assert d["note"] == []


def test_agente_non_riconosciuto_annotato():
    a = approfondisci(_r("motivo mai visto"), [LISTERIA], AVVISI, [])
    assert a.schede == () and any("non riconosciuto" in n for n in a.note)


def test_scheda_non_revisionata_annotata():
    from dataclasses import replace
    a = approfondisci(_r("Listeria"), [replace(LISTERIA, revisionata_da=None)], AVVISI, [])
    assert any("non ancora revisionata" in n for n in a.note)
