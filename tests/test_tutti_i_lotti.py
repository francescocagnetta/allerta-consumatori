"""Richiami che nel modulo valgono per "TUTTI I LOTTI" (9/11/2026, conserve delle aziende agricole): niente frasi
"solo questo lotto" / "riguarda solo i lotti indicati"
(decisione dell'utente, 14/11/2026)."""
import html

import pytest

from allerta.grafica import Grafica
from allerta.testi import didascalia_telegram, tutti_i_lotti
from allerta.testi import testi_post as componi_post   # "testi_post" verrebbe raccolto come test
from esempi import ep, prodotto


def _tutti(titolo="Aglio orsino · Albicocche · Carciofi ...", id_="t1"):
    return prodotto(titolo, id_, ("TUTTI I LOTTI",), ("TUTTE LE SCADENZE",))


def test_riconosce_tutti_i_lotti():
    assert tutti_i_lotti(_tutti())
    assert tutti_i_lotti(prodotto("X", "x", ("Tutti",), ()))
    assert not tutti_i_lotti(prodotto())                                # LC5 BD149T
    assert not tutti_i_lotti(prodotto("X", "x", ("TUTTI I LOTTI", "L12"), ()))


def test_post_senza_solo():
    t = componi_post(ep(_tutti()), None, ())["post_completo"]
    assert "Riguarda solo" not in t and "solo i lotti indicati" not in t
    assert "Riguarda:\n" in t and "L'avviso riguarda tutti i lotti." in t


def test_post_misto():
    t = componi_post(ep(prodotto(), _tutti()), None, ())["post_completo"]
    assert "solo i lotti indicati" not in t and "Per alcuni prodotti l'avviso riguarda tutti i lotti." in t


def test_post_normale_invariato():
    t = componi_post(ep(), None, ())["post_completo"]
    assert "Riguarda solo:" in t and "L'avviso riguarda solo i lotti indicati." in t


def test_telegram_senza_solo():
    d = didascalia_telegram(ep(_tutti()), None, ())
    assert "Riguarda solo" not in d and "Riguarda tutti i lotti." in d
    assert "Riguarda solo i lotti indicati." in didascalia_telegram(ep(), None, ())


@pytest.fixture(scope="module")
def g():
    with Grafica() as gr:
        yield gr


def test_card_un_prodotto(g):
    h = html.unescape(g._html_card_avviso(ep(_tutti()), [None]))
    assert "Solo questo lotto" not in h and ">Lotti<" in h
    assert "solo i lotti indicati" not in h and "L'avviso riguarda tutti i lotti di questo prodotto." in h


def test_card_piu_prodotti(g):
    h = html.unescape(g._html_card_avviso(ep(_tutti(), _tutti("Confettura di more", "t2")), [None, None]))
    assert "solo i lotti indicati" not in h and "L'avviso riguarda tutti i lotti di questi prodotti." in h


def test_card_mista(g):
    h = html.unescape(g._html_card_avviso(ep(prodotto(), _tutti()), [None, None]))
    assert "solo i lotti indicati" not in h and "Per alcuni prodotti l'avviso riguarda tutti i lotti." in h


def test_card_normale_invariata(g):
    h = html.unescape(g._html_card_avviso(ep(), [None]))
    assert "Solo questo lotto" in h and "L'avviso riguarda solo i lotti indicati." in h
