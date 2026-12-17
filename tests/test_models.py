from datetime import date
from allerta.models import ArchiveEntry, Campo, Richiamo, Stato


def _entry(motivo="Richiamo per rischio chimico"):
    return ArchiveEntry(id="x1", slug="caffe", titolo="Caffè", marca="Bialetti",
                        data_pubblicazione=date(2026, 10, 13), motivo_categoria=motivo,
                        pdf_urls=("/sites/a.pdf",))


def _richiamo(lotti, scadenze):
    v = Campo("x", Stato.VERIFICATO)
    return Richiamo(archive_ids=("b", "a"), marca="M", prodotto="P", data_pubblicazione=date(2026, 10, 1),
                    motivo_categoria="c", tipo_avviso="richiamo", pdf_kind="text", lotti=lotti,
                    scadenze=scadenze, peso_volume=v, produttore=v, sede_stabilimento=v, motivo=v, avvertenze=v)


def test_archive_entry_roundtrip_e_revoca():
    e = _entry()
    assert ArchiveEntry.from_dict(e.to_dict()) == e
    assert not e.is_revoca
    assert _entry("Revoca per scadenza prodotto").is_revoca
    assert _entry("Altro motivo di revoca").is_revoca
    assert not _entry("Altro motivo di richiamo").is_revoca


def test_pronto_solo_se_lotti_e_scadenze_verificati():
    ok = Campo("L1", Stato.VERIFICATO)
    dubbio = Campo("L2", Stato.DA_VERIFICARE)
    assert _richiamo([ok], [ok]).pronto
    assert not _richiamo([ok, dubbio], [ok]).pronto
    assert not _richiamo([], [ok]).pronto
    assert not _richiamo([ok], []).pronto


def test_chiave_e_to_dict():
    r = _richiamo([Campo("L1", Stato.VERIFICATO)], [Campo("2027-05-29", Stato.VERIFICATO)])
    assert r.chiave == "a|b"
    d = r.to_dict()
    assert d["lotti"] == [{"valore": "L1", "stato": "verificato"}]
    assert d["data_pubblicazione"] == "2026-10-01"
    assert d["pronto"] is True


def test_from_dict_senza_percorso():
    d = _entry().to_dict()
    d.pop("percorso", None)
    e = ArchiveEntry.from_dict(d)
    assert e.percorso == ""
    assert e.url_pagina == ""


def test_roundtrip_con_percorso():
    e = ArchiveEntry(id="x1", slug="caffe", titolo="Caffè", marca="Bialetti",
                     data_pubblicazione=date(2026, 10, 13), motivo_categoria="Richiamo",
                     pdf_urls=("/sites/a.pdf",), percorso="/it/avvisi/caffe")
    assert ArchiveEntry.from_dict(e.to_dict()) == e
    assert e.url_pagina == "https://www.salute.gov.it/new/it/avvisi/caffe"
