from datetime import date
from allerta.models import ArchiveEntry, Campo, Richiamo, Stato
from allerta.store import Store


def _e(id_, giorno):
    return ArchiveEntry(id=id_, slug=id_, titolo="T", marca="M", data_pubblicazione=date(2026, 10, giorno),
                        motivo_categoria="c", pdf_urls=())


def test_registra_solo_nuovi_e_filtra_per_data(tmp_path):
    s = Store(tmp_path / "a.db")
    assert [e.id for e in s.registra_avvisi([_e("a", 2), _e("b", 9)])] == ["a", "b"]
    assert [e.id for e in s.registra_avvisi([_e("a", 2), _e("c", 5)])] == ["c"]
    assert [e.id for e in s.avvisi()] == ["a", "c", "b"]
    assert [e.id for e in s.avvisi(dal=date(2026, 10, 5))] == ["c", "b"]


def test_salva_e_rilegge_estrazione(tmp_path):
    s = Store(tmp_path / "a.db")
    v = Campo("x", Stato.VERIFICATO)
    r = Richiamo(archive_ids=("b", "a"), marca="M", prodotto="P", data_pubblicazione=date(2026, 10, 1),
                 motivo_categoria="c", tipo_avviso="richiamo", pdf_kind="text", lotti=[v], scadenze=[v],
                 peso_volume=v, produttore=v, sede_stabilimento=v, motivo=v, avvertenze=v)
    s.salva_estrazione(r)
    s.salva_estrazione(r)  # idempotente
    assert s.estrazione("a|b")["pronto"] is True
    assert s.ids_estratti() == {"a", "b"}
    assert Store(tmp_path / "a.db").estrazione("a|b") is not None  # persistente


def test_registra_aggiorna_pdf_aggiunti_dopo(tmp_path):
    from dataclasses import replace
    s = Store(tmp_path / "a.db")
    s.registra_avvisi([_e("a", 2)])
    assert s.registra_avvisi([replace(_e("a", 2), pdf_urls=("/p.pdf",))]) == []
    assert s.avvisi()[0].pdf_urls == ("/p.pdf",)


def test_ids_pronti_solo_estrazioni_pronte(tmp_path):
    s = Store(tmp_path / "a.db")
    v = Campo("x", Stato.VERIFICATO)

    def r(ids, lotti):
        return Richiamo(archive_ids=ids, marca="M", prodotto="P", data_pubblicazione=date(2026, 10, 1),
                        motivo_categoria="c", tipo_avviso="richiamo", pdf_kind="text", lotti=lotti, scadenze=[v],
                        peso_volume=v, produttore=v, sede_stabilimento=v, motivo=v, avvertenze=v)
    s.salva_estrazione(r(("a",), [v]))
    s.salva_estrazione(r(("b",), []))
    assert s.ids_pronti() == {"a"}


def test_store_si_chiude_con_with(tmp_path):
    import sqlite3
    import pytest
    with Store(tmp_path / "a.db") as s:
        s.registra_avvisi([_e("a", 2)])
    with pytest.raises(sqlite3.ProgrammingError):
        s.avvisi()


def test_estrazioni_salvate(tmp_path):
    s = Store(tmp_path / "a.db")
    v = Campo("x", Stato.VERIFICATO)
    r = Richiamo(archive_ids=("a",), marca="M", prodotto="P", data_pubblicazione=date(2026, 10, 1),
                 motivo_categoria="c", tipo_avviso="richiamo", pdf_kind="text", lotti=[v], scadenze=[v],
                 peso_volume=v, produttore=v, sede_stabilimento=v, motivo=v, avvertenze=v)
    s.salva_estrazione(r)
    assert [d["archive_ids"] for d in s.estrazioni_salvate()] == [["a"]]
    # in ordine di pubblicazione, non di chiave
    import dataclasses
    s.salva_estrazione(dataclasses.replace(r, archive_ids=("b",), data_pubblicazione=date(2026, 9, 1)))
    assert [d["archive_ids"] for d in s.estrazioni_salvate()] == [["b"], ["a"]]


def test_contenuti_salvati_e_letti(tmp_path):
    with Store(tmp_path / "a.db") as s:
        s.salva_contenuto("k1", "imp", "da_controllare", ["lotto da verificare"], "uscite/k1")
        c = s.contenuto("k1")
        assert c["impronta"] == "imp" and c["stato"] == "da_controllare" and c["motivi"] == ["lotto da verificare"]
        assert c["cartella"] == "uscite/k1"
        s.salva_contenuto("k1", "imp2", "pronto", [], "uscite/k1")
        assert s.contenuto("k1")["impronta"] == "imp2" and [x["chiave"] for x in s.contenuti()] == ["k1"]
        assert s.contenuto("nessuno") is None


def test_pubblicazioni_controlli_kv(tmp_path):
    with Store(tmp_path / "a.db") as s:
        s.salva_pubblicazione("k1", "imp", "@canale", [10, 11])
        assert s.pubblicazione("k1")["messaggi"] == [10, 11] and s.pubblicazione("k2") is None
        s.salva_controllo("k1", "imp", "inviato", 5)
        assert s.controllo("k1")["deciso_il"] is None and s.controllo("k1")["messaggio_id"] == 5
        s.salva_controllo("k2", "imp", "inviato", 6)
        s.salva_controllo("k1", "imp", "confermato", 5)
        assert s.controllo("k1")["deciso_il"] is not None
        assert [c["chiave"] for c in s.controlli("inviato")] == ["k2"] and len(s.controlli()) == 2
        assert s.kv_leggi("x") is None
        s.kv_scrivi("x", "1"); s.kv_scrivi("x", "2")
        assert s.kv_leggi("x") == "2"
