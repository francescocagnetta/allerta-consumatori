"""Marca del modulo al posto di quella del sito quando il sito ci aggiunge altro (decisione dell'utente, 14/11/2026).
Caso reale: Pomodoro datterino, sito "L'ORTOFRUTTICOLA F S.R.L. - 93015 - NISCEMI (CL)", modulo "L'ORTOFRUTTICOLA F S.R.L.".
Mai una marca del modulo che il sito non contiene: nelle salsicce Tornillo la casella ha il codice ITV5Q2A."""
from datetime import date

import pytest

from allerta.episodi import marca_mostrata, raccogli_episodi
from allerta.generazione import impronta_dati
from allerta.models import ArchiveEntry, PdfContent, Stato, VisionFields
from allerta.reconcile import riconcilia

SITO = "L'ORTOFRUTTICOLA F S.R.L. - 93015 - NISCEMI (CL)"
MODULO = "L'ORTOFRUTTICOLA F S.R.L."


def _m(valore, stato="da_verificare"):
    return {"marchio": {"valore": valore, "stato": stato}}


@pytest.mark.parametrize("sito, modulo, attesa", [
    (SITO, MODULO, MODULO),                                                    # il sito aggiunge l'indirizzo
    (SITO, "l'ortofrutticola  f s.r.l.", MODULO),                              # maiuscole e spazi non contano
    ("Conad, via Roma 1", "Conad", "Conad"),
    ("SALUMIFICIO TORNILLO SRL", "ITV5Q2A", "SALUMIFICIO TORNILLO SRL"),       # codice dello stabilimento: no
    ("COOP ITALIA", "COOP", "COOP ITALIA"),                                    # niente separatore: è il nome
    ("Ellegi Frutta secca", "Ellegi Frutta Secca", "Ellegi Frutta secca"),     # uguali: resta il sito
    ("Bialetti", "", "Bialetti"),
])
def test_marca_mostrata(sito, modulo, attesa):
    assert marca_mostrata(sito, _m(modulo) if modulo else {}) == attesa


def test_senza_lettura_resta_il_sito():
    assert marca_mostrata(SITO, None) == SITO


# ---------------- lettura: la marca del modulo si salva ----------------
ENTRY = ArchiveEntry(id="d1", slug="d1", titolo="POMODORO DATTERINO", marca=SITO, data_pubblicazione=date(2026, 11, 14),
                     motivo_categoria="Richiamo per rischio microbiologico", pdf_urls=("/d1.pdf",))


def _visto(marchio):
    return VisionFields(tipo_avviso="richiamo", marchio=marchio, denominazione="POMODORO DATTERINO", lotti=("4406",),
                        scadenze=(), peso_volume="CONFEZIONE DA 500g", produttore=None, sede_stabilimento=None,
                        motivo="PRESENZA DI SALMONELLA SPP", avvertenze=None, data_modulo="12/11/2026")


def test_marca_del_modulo_salvata():
    testo = f"RICHIAMO\n12/11/2026\n{MODULO}\nPOMODORO DATTERINO\n4406"
    r = riconcilia(ENTRY, PdfContent(kind="text", form_values=(), text=testo, pagine_jpg=(b"x",)), _visto(MODULO))
    assert (r.marchio.valore, r.marchio.stato) == (MODULO, Stato.VERIFICATO)
    assert r.to_dict()["marchio"] == {"valore": MODULO, "stato": "verificato"}


def test_marca_non_letta_non_salvata():
    r = riconcilia(ENTRY, PdfContent(kind="image", form_values=(), text="", pagine_jpg=(b"x",)), _visto(None))
    assert r.marchio is None and "marchio" not in r.to_dict()


# ---------------- episodi: si mostra, la chiave non cambia ----------------
def _lettura(**kw):
    c = lambda v: {"valore": v, "stato": "verificato"}  # noqa: E731
    return {"archive_ids": ["d1"], "marca": SITO, "prodotto": "POMODORO DATTERINO",
            "motivo_categoria": "Richiamo per rischio microbiologico", "data_pubblicazione": "2026-11-14",
            "lotti": [c("4406")], "scadenze": [c("2026-11-30")], "peso_volume": c("500g"), "produttore": c("P"),
            "sede_stabilimento": c("S"), "motivo": c("Presenza di Salmonella spp"), "avvertenze": c("Non consumare"),
            "note": [], "incompleto": False, "pronto": True, **kw}


def test_episodio_mostra_la_marca_del_modulo_e_tiene_la_chiave():
    (prima,) = raccogli_episodi([ENTRY], [_lettura()])
    (dopo,) = raccogli_episodi([ENTRY], [_lettura(**_m(MODULO))])
    assert prima.marca == "L'ortofrutticola F S.R.L. - 93015 - Niscemi (cl)"
    assert dopo.marca == "L'ortofrutticola F S.R.L."
    assert dopo.chiave == prima.chiave                     # contenuti, conferme e scarti restano legati


def test_campo_nuovo_non_cambia_le_impronte_se_la_marca_resta():
    entry = ArchiveEntry(id="d1", slug="d1", titolo="POMODORO DATTERINO", marca=MODULO,
                         data_pubblicazione=date(2026, 11, 14), motivo_categoria="Richiamo per rischio microbiologico",
                         pdf_urls=("/d1.pdf",))
    (senza,) = raccogli_episodi([entry], [_lettura(marca=MODULO)])
    (con,) = raccogli_episodi([entry], [_lettura(marca=MODULO, **_m(MODULO))])
    assert impronta_dati(senza) == impronta_dati(con)


def test_marca_cambiata_cambia_l_impronta():
    (prima,) = raccogli_episodi([ENTRY], [_lettura()])
    (dopo,) = raccogli_episodi([ENTRY], [_lettura(**_m(MODULO))])
    assert impronta_dati(prima) != impronta_dati(dopo)       # il controllo riparte con la marca giusta


# ---------------- campi scambiati dal sito (9/11/2026: titolo = marca, marca = elenco dei prodotti) ----------------
STORNAIA = "ILENIA TONINELLI - LA STORNAIA"
ELENCO = "Confettura di prugne · Giardiniera · Mostarda di zucca · Peperoncini con tonno · Zucca e amaretti ·"


def _ms(marchio, denominazione="Confettura di prugne, Giardiniera, Mostarda di zucca"):
    return {**_m(marchio), "denominazione": {"valore": denominazione, "stato": "verificato"}}


def test_campi_scambiati_marca_dal_titolo_del_sito():
    assert marca_mostrata(ELENCO, _ms(STORNAIA), STORNAIA) == STORNAIA
    assert marca_mostrata(ELENCO, _ms("ilenia  toninelli - la stornaia"), STORNAIA) == STORNAIA   # come sul sito


def test_scambio_solo_se_anche_la_marca_del_sito_e_il_prodotto():
    # Pediatrica (19/10/2026): il modulo ha il nome del prodotto nella casella marca; il sito è giusto
    assert marca_mostrata("Pediatrica S.r.l.", _ms("PEDIAVIT COMPLESSO B", "PEDIAVIT COMPLESSO B"),
                          "PEDIAVIT COMPLESSO B") == "Pediatrica S.r.l."
    assert marca_mostrata(ELENCO, _m(STORNAIA), STORNAIA) == ELENCO          # senza il nome del modulo: niente


def test_titolo_diverso_dalla_marca_del_modulo_resta_il_sito():
    assert marca_mostrata(ELENCO, _ms(STORNAIA), "Confettura di prugne") == ELENCO
    assert marca_mostrata("SALUMIFICIO TORNILLO SRL", _m("ITV5Q2A"), "Salsiccia calitrana piccante") ==         "SALUMIFICIO TORNILLO SRL"


def test_titolo_uguale_alla_marca_del_sito_niente_scambio():
    assert marca_mostrata("Bialetti", _m("BIALETTI"), "Bialetti") == "Bialetti"


def test_episodio_con_campi_scambiati():
    entry = ArchiveEntry(id="s1", slug="s1", titolo=STORNAIA, marca=ELENCO, data_pubblicazione=date(2026, 11, 9),
                         motivo_categoria="Richiamo per rischio microbiologico", pdf_urls=("/s1.pdf",))
    (prima,) = raccogli_episodi([entry], [_lettura(archive_ids=["s1"])])
    (dopo,) = raccogli_episodi([entry], [_lettura(archive_ids=["s1"], **_ms(STORNAIA))])
    assert dopo.marca == "Ilenia Toninelli - la Stornaia" and dopo.chiave == prima.chiave
    assert impronta_dati(prima) != impronta_dati(dopo)
