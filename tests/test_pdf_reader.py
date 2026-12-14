from pathlib import Path
from allerta.pdf_reader import leggi_pdf, unisci_pdf

FIX = Path(__file__).parent / "fixtures" / "pdf"


def _leggi(nome):
    return leggi_pdf((FIX / nome).read_bytes())


def test_modulo_compilabile():
    c = _leggi("modulo_compilabile.pdf")
    assert c.kind == "form"
    assert "K08842" in c.form_values          # lotto, salvato nel campo "marchio_stabilimento[1]"
    assert "08-11-2026" in c.form_values
    assert c.pagine_jpg and c.pagine_jpg[0][:2] == b"\xff\xd8"


def test_modulo_testo_appiattito():
    c = _leggi("modulo_testo.pdf")
    assert c.kind == "text"
    assert "LX7 QT204Z" in c.text and "29-05-2027" in c.text
    assert c.form_values == ()


def test_modulo_scansione():
    c = _leggi("modulo_scansione.pdf")
    assert c.kind == "image"
    assert c.text.strip() == ""
    assert len(c.pagine_jpg) == 1


def test_unisci_pdf_tipo_misto():
    u = unisci_pdf([_leggi("modulo_testo.pdf"), _leggi("modulo_scansione.pdf")])
    assert u.kind == "misto"
    assert "LX7 QT204Z" in u.text
    assert len(u.pagine_jpg) == 2


def test_pagine_totali_registrate():
    assert _leggi("modulo_testo.pdf").pagine_totali == 1
    u = unisci_pdf([_leggi("modulo_testo.pdf"), _leggi("modulo_scansione.pdf")])
    assert u.pagine_totali == 2


def test_nessun_avviso_xfa_nel_log(caplog):
    import logging
    with caplog.at_level(logging.WARNING):
        _leggi("modulo_compilabile.pdf")
    assert not [r for r in caplog.records if "XFA" in r.getMessage()]
