from datetime import date
from pathlib import Path

import pytest

from allerta.models import VisionFields
from allerta.pipeline import carica_pdf, estrai_gruppo, gruppi_da_estrarre, scarica_avviso, sincronizza
from allerta.store import Store
from allerta.vision import EstrazioneFallita

FIX = Path(__file__).parent / "fixtures" / "pdf"


def _node(id_, titolo, data, motivo="Richiamo per rischio chimico", pdf="modulo_testo.pdf"):
    return {"id": id_, "path": {"alias": f"/x/{id_}"}, "title": titolo, "dataPubblicazione": data,
            "field_marca": "Moka Prova", "relationships": {
                "field_file_allegato": [{"filemime": "application/pdf", "url": pdf}] if pdf else [],
                "field_motivo_segnalazione": {"name": motivo}}}


class FonteFinta:
    def __init__(self, nodes):
        self.nodes, self.scaricati = nodes, []

    def archivio(self):
        return self.nodes

    def pdf(self, url):
        self.scaricati.append(url)
        return (FIX / url).read_bytes()


def _visto(*_args, **_kw):
    return VisionFields(tipo_avviso="richiamo", marchio="Moka Prova", denominazione="Perfetto moka",
                        lotti=("LX7 QT204Z",), scadenze=("29-05-2027",), peso_volume="250g",
                        produttore=None, sede_stabilimento=None, motivo=None, avvertenze=None, data_modulo=None)


def _pronto(tmp_path, nodes):
    s = Store(tmp_path / "a.db")
    fonte = FonteFinta(nodes)
    sincronizza(s, fonte)
    return s, fonte


def test_sincronizza_e_gruppi(tmp_path):
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026"), _node("b", "Moka", "13/10/2026"),
                                  _node("r", "Revocato", "14/10/2026", motivo="Revoca per scadenza prodotto")])
    assert sincronizza(s, fonte) == []
    assert [[e.id for e in g] for g in gruppi_da_estrarre(s, date(2026, 10, 1))] == [["a", "b"]]


def test_avvisi_ritirati_registrati_e_ripubblicati(tmp_path):
    ritirato = {**_node("b", "Moka", "13/10/2026"), "field_depubblicato": True}
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026"), _node("b", "Moka", "13/10/2026")])
    assert s.ids_ritirati() == set()
    fonte.nodes = [_node("a", "Moka", "13/10/2026"), ritirato]
    sincronizza(s, fonte)
    assert s.ids_ritirati() == {"b"} and {e.id for e in s.avvisi()} == {"a", "b"}   # il resto del programma non cambia
    fonte.nodes = [_node("a", "Moka", "13/10/2026")]                                # sparito dall'elenco: non è ritirato
    sincronizza(s, fonte)
    assert s.ids_ritirati() == {"b"}
    fonte.nodes = [_node("a", "Moka", "13/10/2026"), _node("b", "Moka", "13/10/2026")]    # ripubblicato
    sincronizza(s, fonte)
    assert s.ids_ritirati() == set()


def test_scarica_una_volta_sola(tmp_path):
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026"), _node("n", "Senza PDF", "13/10/2026", pdf=None)])
    gruppi = gruppi_da_estrarre(s, None)
    for g in gruppi:
        for e in g:
            scarica_avviso(e, fonte, tmp_path / "avvisi")
            scarica_avviso(e, fonte, tmp_path / "avvisi")
    assert fonte.scaricati == ["modulo_testo.pdf"]
    assert (tmp_path / "avvisi" / "a.pdf").exists() and (tmp_path / "avvisi" / "a_p1.jpg").exists()
    assert carica_pdf(gruppi[0][0], tmp_path / "avvisi").kind == "text"


def test_estrai_gruppo_verifica(tmp_path):
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026")])
    (gruppo,) = gruppi_da_estrarre(s, None)
    scarica_avviso(gruppo[0], fonte, tmp_path / "avvisi")
    r = estrai_gruppo(gruppo, tmp_path / "avvisi", _visto)
    assert r.pronto and r.lotti[0].valore == "LX7 QT204Z"
    s.salva_estrazione(r)
    assert gruppi_da_estrarre(s, None) == []


def test_lettura_rovinata_annotata(tmp_path):
    def rotto(*_a, **_k):
        raise EstrazioneFallita("campi mancanti")
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026")])
    (gruppo,) = gruppi_da_estrarre(s, None)
    scarica_avviso(gruppo[0], fonte, tmp_path / "avvisi")
    r = estrai_gruppo(gruppo, tmp_path / "avvisi", rotto)
    assert not r.pronto and r.pdf_kind == "text" and any("campi mancanti" in n for n in r.note)


def test_estrazioni_non_pronte_restano_da_estrarre(tmp_path):
    def spento(*_a, **_k):
        raise EstrazioneFallita("Azure non raggiungibile")
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026")])
    (gruppo,) = gruppi_da_estrarre(s, None)
    scarica_avviso(gruppo[0], fonte, tmp_path / "avvisi")
    s.salva_estrazione(estrai_gruppo(gruppo, tmp_path / "avvisi", spento))
    assert [[e.id for e in g] for g in gruppi_da_estrarre(s, None)] == [["a"]]


def test_pdf_corrotto_non_blocca_e_viene_riscaricato(tmp_path):
    class FonteRotta(FonteFinta):
        def pdf(self, url):
            self.scaricati.append(url)
            return b"%PDF-1.7 garbage"
    s = Store(tmp_path / "a.db")
    fonte = FonteRotta([_node("a", "Moka", "13/10/2026")])
    sincronizza(s, fonte)
    (gruppo,) = gruppi_da_estrarre(s, None)
    scarica_avviso(gruppo[0], fonte, tmp_path / "avvisi")      # non solleva
    assert not (tmp_path / "avvisi" / "a.pdf").exists()         # rimosso: verrà riscaricato
    r = estrai_gruppo(gruppo, tmp_path / "avvisi", _visto)
    assert not r.pronto


def test_giro_non_rilegge_letture_complete(tmp_path):
    # una lettura completa ma da rivedere non si rifà da sola: stesso PDF, stesso modello, e l'utente può averla decisa
    import dataclasses
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026")])
    (gruppo,) = gruppi_da_estrarre(s, None)
    scarica_avviso(gruppo[0], fonte, tmp_path / "avvisi")
    r = estrai_gruppo(gruppo, tmp_path / "avvisi", lambda *a: dataclasses.replace(_visto(), lotti=["ZZ999"]))
    assert not r.pronto and not r.incompleto
    s.salva_estrazione(r)
    assert gruppi_da_estrarre(s, None) != []                            # "allerta estrai" a mano: si rilegge
    assert gruppi_da_estrarre(s, None, rileggi_complete=False) == []


@pytest.mark.parametrize("pdf", [
    {"text": "Notification number: 881577\nNotification reference: (881577)"},   # notifica RASFF al posto del modulo
    {"text": "LX7 QT204Z", "pagine_totali": 7},                                  # oltre le pagine che si leggono
])
def test_giro_non_rilegge_le_letture_incomplete_per_il_pdf_stesso(tmp_path, pdf):
    # rileggere lo stesso PDF non cambia nulla; e una lettura appena diversa (una maiuscola) rimandava al bot il
    # controllo già scartato, a ogni giro (Formaggio SPADULA, 16-18/11/2026)
    from allerta.models import PdfContent
    from allerta.reconcile import riconcilia
    s, _ = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026")])
    (gruppo,) = gruppi_da_estrarre(s, None)
    r = riconcilia(gruppo[0], PdfContent(kind="text", form_values=(), pagine_jpg=(b"x",), **pdf), _visto())
    assert r.incompleto and not r.pronto
    s.salva_estrazione(r)
    assert gruppi_da_estrarre(s, None, rileggi_complete=False) == []
    assert gruppi_da_estrarre(s, None) != []                            # "allerta estrai" a mano: si rilegge


def test_giro_ritenta_un_gruppo_con_un_pdf_mancante(tmp_path):
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026"), _node("b", "Moka", "13/10/2026", pdf=None)])
    (gruppo,) = gruppi_da_estrarre(s, None)
    scarica_avviso(gruppo[0], fonte, tmp_path / "avvisi")
    r = estrai_gruppo(gruppo, tmp_path / "avvisi", _visto)
    assert r.incompleto and r.pdf_kind != "assente"
    s.salva_estrazione(r)
    assert [[e.id for e in g] for g in gruppi_da_estrarre(s, None, rileggi_complete=False)] == [["a", "b"]]


def test_giro_ritenta_le_letture_fallite(tmp_path):
    def rotto(*_a, **_k):
        raise EstrazioneFallita("Azure non raggiungibile")
    s, fonte = _pronto(tmp_path, [_node("a", "Moka", "13/10/2026")])
    (gruppo,) = gruppi_da_estrarre(s, None)
    scarica_avviso(gruppo[0], fonte, tmp_path / "avvisi")
    s.salva_estrazione(estrai_gruppo(gruppo, tmp_path / "avvisi", rotto))
    assert [[e.id for e in g] for g in gruppi_da_estrarre(s, None, rileggi_complete=False)] == [["a"]]
