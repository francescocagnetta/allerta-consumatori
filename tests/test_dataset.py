import csv
import dataclasses
import io
import json
from datetime import date

import pytest

from allerta import dataset
from allerta.episodi import Prodotto, marca_mostrata
from allerta.generazione import impronta_dati
from allerta.maiuscole import nome_marca
from allerta.models import ArchiveEntry
from allerta.store import Store
from esempi import c, ep as episodio, prodotto


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "a.db") as s:
        yield s


def avviso(id_, giorno=date(2026, 10, 13), titolo="Titolo", marca="Bialetti", cat="Richiamo per rischio chimico"):
    return ArchiveEntry(id=id_, slug=id_, titolo=titolo, marca=marca, data_pubblicazione=giorno, motivo_categoria=cat,
                        pdf_urls=(f"/sites/default/files/{id_}.pdf",), percorso=f"/it/avvisi/{id_}")


def pubblica(store, e):
    store.salva_pubblicazione(e.chiave, "x", "telegram", [1])


def riga_di(e, store, pubblicato=True):
    if pubblicato:
        pubblica(store, e)
    a = e.prodotti[0].avvisi[0]
    return dataset.righe([a], [e], dataset.verifiche(store, [e]))[0]


def test_storico_completo_righe_per_ogni_avviso(store):
    e = episodio()
    nuovo = avviso("n1", date(2026, 11, 1), "Altro prodotto", "Altra")
    revoca = avviso("r1", date(2026, 10, 20), "Revoca", "Bialetti", "Revoca richiamo")
    pubblica(store, e)
    rr = dataset.righe([nuovo, revoca, e.prodotti[0].avvisi[0]], [e], dataset.verifiche(store, [e]))
    assert [r["id"] for r in rr] == ["b1", "r1", "n1"]
    assert list(rr[0]) == dataset.CAMPI


def test_pronto_pubblicato_ha_lotti_verificati(store):
    r = riga_di(episodio(), store)
    assert r["verified"] is True and r["verified_by"] == "pdf_text"
    assert r["lots"] == ["LC5 BD149T"]
    assert r["expiry_dates"] == ["29/05/2027"]
    assert r["product"] and r["net_quantity"] == "250g"
    a = dataclasses.replace(episodio().prodotti[0].avvisi[0], percorso="/it/avvisi/b1")
    assert dataset.righe([a], [], {})[0]["notice_url"] == "https://www.salute.gov.it/new/it/avvisi/b1"
    assert r["pdf_urls"] == ["https://www.salute.gov.it/new/sites/default/files/b1.pdf"]


def _da_controllare():
    p = prodotto()
    p = dataclasses.replace(p, richiamo={**p.richiamo, "pronto": False})
    return dataclasses.replace(episodio(p), stato="da_controllare", motivi=("x",))


def test_confermato_a_mano_e_human(store):
    e = _da_controllare()
    store.salva_controllo(e.chiave, impronta_dati(e), "confermato", None)
    r = riga_di(e, store)
    assert r["verified"] is True and r["verified_by"] == "human"
    assert r["lots"] == ["LC5 BD149T"]


def test_confermato_con_impronta_vecchia_resta_vuoto(store):
    e = _da_controllare()
    store.salva_controllo(e.chiave, "vecchia", "confermato", None)
    r = riga_di(e, store)
    assert r["verified"] is False and r["lots"] == [] and r["verified_by"] is None


def test_non_pubblicato_resta_vuoto(store):
    r = riga_di(episodio(), store, pubblicato=False)
    assert r["verified"] is False and r["product"] is None and r["lots"] == [] and r["expiry_dates"] == []
    assert r["reason"] is None and r["net_quantity"] is None and r["all_lots"] is False


def test_revoca_presente_e_vuota(store):
    e = episodio()
    pubblica(store, e)
    rev = avviso("r1", titolo="Revoca", cat="Altro motivo di revoca")
    r = dataset.righe([rev], [e], dataset.verifiche(store, [e]))[0]
    assert r["is_revocation"] is True and r["verified"] is False and r["lots"] == []


def test_intervallo_di_scadenze(store):
    p = prodotto()
    r0 = {**p.richiamo, "scadenze": [{**c("2027-01-01"), "intervallo": "dal"}, {**c("2027-01-31"), "intervallo": "al"}]}
    e = episodio(Prodotto(p.titolo, p.avvisi, r0))
    assert riga_di(e, store)["expiry_dates"] == ["dal 01/01/2027 al 31/01/2027"]


def test_tutti_i_lotti(store):
    e = episodio(prodotto(lotti=("TUTTI I LOTTI",)))
    assert riga_di(e, store)["all_lots"] is True


def test_telefono_ed_email_svuotano_il_campo(store):
    p = prodotto()
    for testo in ("Contattare la ditta, tel. 080 123 4567", "scrivere a info@ditta.it", "+39 080.123-4567",
                  "tel. 080/5551234", "telefono (0761) 353034", "+39 080 5551234",
                  "numero verde 800 123456", "Chiamare 080 5551234",
                  "PER INFORMAZIONI RIVOLGERSI ALLO 0342 482113", "numero 080 5551234", "info 080 5551234"):
        e = episodio(Prodotto(p.titolo, p.avvisi, {**p.richiamo, "motivo": c(testo)}))
        r = riga_di(e, store)
        assert r["reason"] is None and r["lots"] == ["LC5 BD149T"]


@pytest.mark.parametrize("testo", ["LOTTO F0401 1500G", "0703274 - 190424", "8003512811685", "22/10/2021", "01.05.2020",
                                   "36/40-41/50-51/60", "Reg. (UE) 1169/2011", "lotto 800351281 L123456789",
                                   "lotto numero 12345678"])
def test_codici_date_e_regolamenti_non_sono_telefoni(store, testo):
    p = prodotto()
    e = episodio(Prodotto(p.titolo, p.avvisi, {**p.richiamo, "motivo": c(testo)}))
    assert riga_di(e, store)["reason"] == testo
    r = dataset.righe([avviso("t1", titolo=testo)], [], {})[0]
    assert r["title"] == testo


def test_lotto_lungo_non_filtrato(store):
    e = episodio(prodotto(lotti=("20261231 123", "A1")))
    r = riga_di(e, store)
    assert r["lots"] == ["20261231 123", "A1"] and r["verified"] is True and r["expiry_dates"] == ["29/05/2027"]


def test_brand_senza_episodio_e_ripulito_e_filtrato():
    r = dataset.righe([avviso("z1", marca="ACME SRL", titolo="Pasta")], [], {})[0]
    assert r["brand"] == nome_marca(marca_mostrata("ACME SRL", None, "Pasta")) and r["verified"] is False
    assert dataset.righe([avviso("z2", marca="ACME - tel. 080 123 4567")], [], {})[0]["brand"] is None


def test_brand_dell_episodio(store):
    assert riga_di(episodio(marca="Bialetti"), store)["brand"] == "Bialetti"


def test_campi_esclusi_mai_presenti(store):
    e = episodio()
    pubblica(store, e)
    rr = dataset.righe([e.prodotti[0].avvisi[0]], [e], dataset.verifiche(store, [e]))
    testo = dataset.file_dataset(rr)["richiami.json"].decode()
    for k in ("produttore", "sede_stabilimento", "avvertenze", "note"):
        assert all(k not in r for r in rr) and f'"{k}"' not in testo
    assert "Bialetti Industrie" not in testo and "Via Fogliano" not in testo


def test_json_senza_data_di_generazione_e_stabile(store):
    e = episodio()
    pubblica(store, e)
    rr = dataset.righe([e.prodotti[0].avvisi[0]], [e], dataset.verifiche(store, [e]))
    f1, f2 = dataset.file_dataset(rr), dataset.file_dataset(rr)
    assert f1 == f2
    d = json.loads(f1["richiami.json"])
    assert d["source"].startswith("Ministero della Salute, www.salute.gov.it") and d["license"] == "CC BY 4.0"
    assert d["disclaimer"] == "Dati a scopo informativo: fa fede l'avviso ufficiale del Ministero della Salute."
    assert d["fields"] == dataset.CAMPI and d["recalls"] == rr
    assert f1["richiami.json"].endswith(b"\n") and b"\r" not in f1["richiami.json"]


def test_csv_con_virgole_e_a_capo(store):
    p = prodotto(titolo='Pasta, "extra"\nfine', lotti=("A1", "B2"))
    e = episodio(p)
    pubblica(store, e)
    rr = dataset.righe([p.avvisi[0]], [e], dataset.verifiche(store, [e]))
    raw = dataset.file_dataset(rr)["richiami.csv"]
    assert raw.startswith(b"\xef\xbb\xbf")
    letto = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    assert letto[0] == dataset.CAMPI and len(letto) == 2
    riga = dict(zip(letto[0], letto[1]))
    assert riga["title"] == 'Pasta, "extra"\nfine' and riga["lots"] == "A1 | B2"
    assert riga["verified"] == "true" and riga["verified_by"] == "pdf_text" and riga["all_lots"] == "false"


def test_scadenze_vuote_e_intervallo_a_meta(store):
    p = prodotto()
    sc = [c(""), {**c("2027-01-01"), "intervallo": "dal"}, {**c(""), "intervallo": "al"},
          {**c(""), "intervallo": "dal"}, {**c("2027-03-31"), "intervallo": "al"}, c("2027-05-29")]
    e = episodio(Prodotto(p.titolo, p.avvisi, {**p.richiamo, "scadenze": sc}))
    assert riga_di(e, store)["expiry_dates"] == ["dal 01/01/2027", "al 31/03/2027", "29/05/2027"]


def test_peso_non_verificato_resta_vuoto_anche_se_pdf_text(store):
    p = prodotto(peso=c("250g", "da_verificare"))
    r = riga_di(episodio(p), store)
    assert r["verified_by"] == "pdf_text" and r["net_quantity"] is None
