import io
from pathlib import Path

import pytest
from PIL import Image

from allerta.foto import foto_prodotto
from allerta.grafica import Grafica, TestoTroppoLungo
from esempi import OCRA, ep, prodotto

FIX = Path(__file__).parent / "fixtures" / "pdf"


@pytest.fixture(scope="module")
def g():
    with Grafica() as gr:
        yield gr


@pytest.fixture(scope="module")
def foto():
    return foto_prodotto((FIX / "modulo_testo.pdf").read_bytes())


def _dim(png):
    return Image.open(io.BytesIO(png)).size


def test_card_avviso_dimensioni(g, foto):
    assert _dim(g.card_avviso(ep(), [foto])) == (1080, 1350)


def test_card_senza_foto(g):
    assert _dim(g.card_avviso(ep(), [None])) == (1080, 1350)


def test_card_due_prodotti(g, foto):
    e = ep(prodotto("Salamella dolce", "s1", ("A1",)), prodotto("Salamella intera", "s2", ("A2",)))
    assert _dim(g.card_avviso(e, [foto, None])) == (1080, 1350)
    assert g.elenco(e) == []


def test_card_piu_di_4_prodotti_e_elenco(g):
    molti = ep(*[prodotto(f"Cornetto {i}", f"c{i}", (f"L{i}",)) for i in range(12)])
    assert _dim(g.card_avviso(molti, [None] * 12)) == (1080, 1350)
    assert len(g.elenco(molti)) == 1
    assert len(g.elenco(ep(*[prodotto(f"Cornetto {i}", f"c{i}", (f"L{i}",)) for i in range(45)]))) == 3


def test_caratteri_speciali_escapati(g):
    html = g._html_card_avviso(ep(prodotto("Sol&Mar <Snack>")), [None])
    assert "Sol&amp;Mar &lt;Snack&gt;" in html and "<Snack>" not in html


def test_titolo_lunghissimo_si_adatta_o_errore(g):
    lungo = "2480UTZ CORNETTO MADRE RECACAO BICOLORE CACAO RSPO SG RA MB 48pz " * 2
    assert _dim(g.card_avviso(ep(prodotto(lungo[:120])), [None])) == (1080, 1350)
    with pytest.raises(TestoTroppoLungo):
        g.card_avviso(ep(prodotto("parola " * 430)), [None])


MISURA_TESTA = """() => [getComputedStyle(document.querySelector('.logo')).fontSize,
    getComputedStyle(document.querySelector('.tag')).fontSize, document.querySelector('.testa').offsetHeight]"""


def test_testata_uguale_anche_quando_il_testo_si_riduce(g):
    # 26/11: logo e fascia scura cambiavano tra avviso e approfondimento perché seguivano il testo rimpicciolito
    g.card_avviso(ep(), [None])
    assert g.ultima_scala == 1.0
    piena = g._page.evaluate(MISURA_TESTA)
    g.card_avviso(ep(prodotto("parola " * 60)), [None])
    assert g.ultima_scala < 1.0
    assert g._page.evaluate(MISURA_TESTA) == piena
    from allerta.schede import carica_schede
    allergeni = next(s for s in carica_schede(Path(__file__).parent.parent / "schede") if s.id == "allergeni")
    g.card_approfondimento(allergeni, ("almeno il 2° richiamo del 2026 per Allergeni non dichiarati",),
                           allergeni=("latte", "frutta a guscio", "sedano", "senape", "soia", "glutine"))
    assert g.ultima_scala < 1.0
    assert g._page.evaluate(MISURA_TESTA)[0] == piena[0]            # stesso logo (l'etichetta è un'altra parola)
    assert g._page.evaluate(MISURA_TESTA)[2] == piena[2]            # stessa altezza della fascia


def test_card_approfondimento(g):
    assert _dim(g.card_approfondimento(OCRA, ("almeno il 2° richiamo del 2026 per Ocratossina A",))) == (1080, 1350)


def test_anteprima_fascia_presente(g):
    assert "NON PUBBLICARE" in g._html_card_approfondimento(OCRA, (), anteprima=True)
    assert "NON PUBBLICARE" not in g._html_card_approfondimento(OCRA, ())


def test_anteprima_fascia_su_tutte_le_immagini(g):
    assert "NON PUBBLICARE" in g._html_card_avviso(ep(), [None], anteprima=True)
    assert "NON PUBBLICARE" not in g._html_card_avviso(ep(), [None])


def test_codice_lotto_non_va_a_capo(g):
    uno = g._html_card_avviso(ep(prodotto(lotti=("257502493-ARK03901",))), [None])
    assert "class='cod nw'" in uno
    due = g._html_card_avviso(ep(prodotto("A", "a1", ("257502493-ARK03901", "X2")), prodotto("B", "b1")), [None, None])
    assert "<span class='nw'>257502493-ARK03901</span>" in due
    assert ".nw { white-space: nowrap; }" in uno


def test_marchio_generico_senza_riga_marca(g):
    html = g._html_card_avviso(ep(prodotto("Valtellina Casera DOP", marca="No brand"), marca="No brand"), [None])
    assert "No brand" not in html and ">Marca<" not in html


def test_card_approfondimento_essenziale_e_leggibile_su_telefono(g):
    from allerta.schede import carica_schede
    html = g._html_card_approfondimento(OCRA, ())
    assert "Cos'è" in html and "Effetti" in html and "Quando è un rischio" in html
    assert "Dove si trova" not in html and "Limite di legge" not in html      # vanno nel testo del post
    # la scheda più lunga (allergeni) entra quasi a grandezza piena: leggibile su un telefono
    allergeni = next(s for s in carica_schede(Path(__file__).parent.parent / "schede") if s.id == "allergeni")
    g.card_approfondimento(allergeni, ("almeno il 2° richiamo del 2026 per Allergeni non dichiarati",))
    assert g.ultima_scala >= 0.9


def test_allergene_nominato_nella_card(g):
    html = g._html_card_approfondimento(OCRA, (), allergeni=("latte", "soia"))
    assert "Allergeni non dichiarati in questo richiamo: latte, soia" in html
    assert "in questo richiamo" not in g._html_card_approfondimento(OCRA, ())


def test_formato_non_ripetuto_nella_card(g):
    html = g._html_card_avviso(ep(prodotto("Snack Sticks (Fuet/Chorizo), 80g", peso={"valore": "80g", "stato": "verificato"})), [None])
    assert ">Formato<" not in html


def test_card_compatta_tre_prodotti_e_elenco(g):
    # 4 prodotti che non ci stanno nella card: 3 nella card, tutti nell'immagine dell'elenco
    quattro = ep(*[prodotto(f"Sottolio numero {i}", f"s{i}", (f"L{i}",)) for i in range(4)])
    html = g._html_card_avviso(quattro, [None] * 4, compatta=True)
    assert "Sottolio numero 2" in html and "Sottolio numero 3" not in html and "Elenco completo" in html
    assert _dim(g.card_avviso(quattro, [None] * 4, compatta=True)) == (1080, 1350)
    assert len(g.elenco(quattro, compatta=True)) == 1 and g.elenco(quattro) == []
