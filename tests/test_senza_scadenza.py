"""Richiami senza scadenza nel modulo (es. ortaggi freschi: la casella "Data di scadenza o TMC" è vuota).
Caso reale: Pomodoro datterino de L'Ortofrutticola, 14/11/2026. Decisione dell'utente (14/11/2026): si conferma
dal bot guardando la foto, e al pubblico si scrive "Scadenza non indicata nell'avviso"."""
import dataclasses
import html
from datetime import date

import pytest

from allerta.episodi import raccogli_episodi
from allerta.grafica import Grafica
from allerta.models import ArchiveEntry
from allerta.telegram import conferma_possibile
from allerta.telegram import testo_controllo as messaggio_controllo   # "testo_controllo" verrebbe raccolto come test
from allerta.testi import didascalia_telegram, scadenze_mostrate
from allerta.testi import testi_post as componi_post   # "testi_post" verrebbe raccolto come test
from esempi import ep, prodotto

NON_INDICATA = "non indicata nell'avviso"
IN_HTML = html.escape(NON_INDICATA)          # card e didascalia Telegram sono in HTML


def _datterino(**kw):
    return prodotto("Pomodoro datterino", "d1", ("4406",), (), **kw)


def _da_controllare(*prodotti):
    e = ep(*prodotti)
    return dataclasses.replace(e, stato="da_controllare",
                               motivi=tuple(f"{p.titolo}: lotti o scadenze da verificare" for p in e.prodotti))


# ---------------- bot ----------------
def test_senza_scadenza_si_puo_confermare():
    assert conferma_possibile(_da_controllare(_datterino()))


def test_senza_lotto_resta_solo_scarta():
    p = prodotto("Pomodoro datterino", "d1", (), ())
    assert not conferma_possibile(_da_controllare(p))


def test_scadenza_illeggibile_resta_solo_scarta():
    p = _datterino()
    p.richiamo["scadenze"] = [{"valore": None, "stato": "mancante"}]
    assert not conferma_possibile(_da_controllare(p))


def test_controllo_dice_scadenza_non_indicata():
    t = messaggio_controllo(_da_controllare(_datterino()),["Pomodoro datterino: lotti o scadenze da verificare"], True)
    assert f"lotto 4406 – scadenza {NON_INDICATA}" in t


# ---------------- episodi: mai pronto da solo ----------------
def _voce_archivio():
    return ArchiveEntry(id="d1", slug="d1", titolo="POMODORO DATTERINO", marca="L'ORTOFRUTTICOLA",
                        data_pubblicazione=date(2026, 11, 14), motivo_categoria="Richiamo per rischio microbiologico",
                        pdf_urls=("/d1.pdf",))


def _lettura(**kw):
    c = lambda v: {"valore": v, "stato": "verificato"}  # noqa: E731
    return {"archive_ids": ["d1"], "marca": "L'ORTOFRUTTICOLA", "prodotto": "POMODORO DATTERINO",
            "motivo_categoria": "Richiamo per rischio microbiologico", "data_pubblicazione": "2026-11-14",
            "lotti": [c("4406")], "scadenze": [], "peso_volume": c("500g"), "produttore": c("P"),
            "sede_stabilimento": c("S"), "motivo": c("Presenza di Salmonella spp"),
            "avvertenze": c("Non consumare il prodotto"), "note": [], "incompleto": False, "pronto": False, **kw}


def test_senza_scadenza_va_sempre_al_controllo_e_dice_cosa_guardare():
    (e,) = raccogli_episodi([_voce_archivio()], [_lettura()])
    assert e.stato == "da_controllare"
    assert any("scadenza non indicata nel modulo" in m for m in e.motivi)


def test_con_scadenza_niente_avviso_sulla_scadenza():
    c = {"valore": "2027-01-01", "stato": "verificato"}
    (e,) = raccogli_episodi([_voce_archivio()], [_lettura(scadenze=[c], pronto=True)])
    assert e.stato == "pronto"


# ---------------- testi pubblicati ----------------
def test_scadenza_mostrata_non_indicata():
    assert scadenze_mostrate(_datterino()) == [NON_INDICATA]


def test_post_scadenza_non_indicata():
    t = componi_post(ep(_datterino()), None, ())
    assert f"lotto 4406 – scadenza {NON_INDICATA}" in t["post_completo"]


def test_telegram_scadenza_non_indicata():
    assert f"📅 Scadenza {IN_HTML}" in didascalia_telegram(ep(_datterino()), None, ())


# ---------------- card ----------------
@pytest.fixture(scope="module")
def g():
    with Grafica() as gr:
        yield gr


def test_card_scadenza_non_indicata_e_chiusura_sul_lotto(g):
    html = g._html_card_avviso(ep(_datterino()), [None])
    assert IN_HTML in html
    assert "controlla il lotto sulla confezione" in html and "lotto e scadenza" not in html


def test_card_due_prodotti_senza_scadenza(g):
    html = g._html_card_avviso(ep(_datterino(), prodotto("Pomodoro ciliegino", "c1", ("210",), ())), [None, None])
    assert html.count(IN_HTML) == 2 and "Controlla il lotto sulla confezione" in html


def test_card_con_scadenza_invariata(g):
    assert "controlla lotto e scadenza sulla confezione" in g._html_card_avviso(ep(), [None])
