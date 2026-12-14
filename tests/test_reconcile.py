from datetime import date
from allerta.models import ArchiveEntry, PdfContent, Stato, VisionFields
from allerta.reconcile import riconcilia

ENTRY = ArchiveEntry(id="id1", slug="s", titolo="Perfetto moka", marca="Moka Prova",
                     data_pubblicazione=date(2026, 10, 13), motivo_categoria="Richiamo per rischio chimico",
                     pdf_urls=("/a.pdf",))


def _visto(lotti=("LX7 QT204Z",), scadenze=("29-05-2027",), marchio="Moka Prova", motivo="Livelli di ocratossina A"):
    return VisionFields(tipo_avviso="richiamo", marchio=marchio, denominazione="Perfetto moka", lotti=lotti,
                        scadenze=scadenze, peso_volume="250g", produttore=None, sede_stabilimento=None,
                        motivo=motivo, avvertenze=None, data_modulo="09/10/2026")


def _pdf(kind="text", text="", form=()):
    return PdfContent(kind=kind, form_values=form, text=text, pagine_jpg=(b"x",))


TESTO = "RICHIAMO\n09/10/2026\nMoka Prova\nLX7 QT204Z\n29-05-2027\n250g\nLivelli di ocratossina A sopra i limiti"


def test_valori_ritrovati_verificati():
    r = riconcilia(ENTRY, _pdf(text=TESTO), _visto())
    assert [(c.valore, c.stato) for c in r.lotti] == [("LX7 QT204Z", Stato.VERIFICATO)]
    assert [(c.valore, c.stato) for c in r.scadenze] == [("2027-05-29", Stato.VERIFICATO)]
    assert r.motivo.stato is Stato.VERIFICATO
    assert r.produttore.stato is Stato.MANCANTE
    assert r.pronto


def test_lotto_spaziatura_diversa_resta_verificato():
    r = riconcilia(ENTRY, _pdf(text=TESTO.replace("LX7 QT204Z", "LX7  QT204Z")), _visto())
    assert r.lotti[0].stato is Stato.VERIFICATO


def test_valore_letto_male_va_in_conflitto():
    r = riconcilia(ENTRY, _pdf(text=TESTO), _visto(lotti=("LC5 QT203Z",)))
    assert r.lotti[0].stato is Stato.CONFLITTO
    assert not r.pronto


def test_piu_lotti_verificati_singolarmente():
    testo = TESTO + "\nLC5 QT205Z"
    r = riconcilia(ENTRY, _pdf(text=testo), _visto(lotti=("LX7 QT204Z", "LC5 QT205Z", "LC5 QT999Z")))
    assert [c.stato for c in r.lotti] == [Stato.VERIFICATO, Stato.VERIFICATO, Stato.CONFLITTO]


def test_lotto_corto_non_verificato_per_sottostringa():
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\nLotto L123\n29-05-2027"), _visto(lotti=("L12",)))
    assert r.lotti[0].stato is Stato.CONFLITTO


def test_scadenza_mese_anno_verificata():
    r = riconcilia(ENTRY, _pdf(form=("TAHINA ARKAN", "257502493- ARK03901", "12/2027"), kind="form"),
                   _visto(lotti=("257502493- ARK03901",), scadenze=("12/2027",)))
    assert [(c.valore, c.stato) for c in r.scadenze] == [("2027-12", Stato.VERIFICATO)]


def test_scadenza_illeggibile_mai_verificata():
    r = riconcilia(ENTRY, _pdf(form=("16.102026",), kind="form"), _visto(scadenze=("16.102026",)))
    assert r.scadenze[0].valore == "16.102026"
    assert r.scadenze[0].stato is Stato.DA_VERIFICARE


def test_lotto_in_campo_con_nome_sbagliato():
    # modulo dell'hummus: il lotto K08842 sta nel campo chiamato "marchio_stabilimento[1]"
    form = ("09/10/2026", "CREMA DI CECI FINTA", "ESEMPIO BIO", "077ZK31459", "K08842", "08-11-2026")
    r = riconcilia(ENTRY, _pdf(kind="form", form=form),
                   _visto(lotti=("K08842",), scadenze=("08-11-2026",), marchio="ESEMPIO BIO"))
    assert r.lotti[0].stato is Stato.VERIFICATO
    assert r.scadenze[0].valore == "2026-11-08"


def test_scansione_mai_verificata():
    r = riconcilia(ENTRY, _pdf(kind="image"), _visto(lotti=("A-269-F",), scadenze=("31/10/26",)))
    assert r.lotti[0].stato is Stato.DA_VERIFICARE
    assert r.scadenze[0].stato is Stato.DA_VERIFICARE
    assert r.scadenze[0].valore == "2026-10-31"
    assert not r.pronto


def test_marca_diversa_annotata():
    r = riconcilia(ENTRY, _pdf(text=TESTO), _visto(marchio="Altra Marca"))
    assert any("marca" in n for n in r.note)


def test_senza_pdf():
    r = riconcilia(ENTRY, None, None)
    assert r.pdf_kind == "assente" and r.lotti == [] and not r.pronto
    assert any("PDF" in n for n in r.note)


# --- revisione finale: casi di "verificato" silenzioso ---
from pathlib import Path

import pytest

from allerta.pdf_reader import leggi_pdf

FIX = Path(__file__).parent / "fixtures" / "pdf"


@pytest.mark.parametrize("letto", ["LX7 QT204", "QT204Z", "X7 QT204Z", "DIPROD"])
def test_lotto_troncato_o_frammento_mai_verificato(letto):
    pdf = leggi_pdf((FIX / "modulo_testo.pdf").read_bytes())
    r = riconcilia(ENTRY, pdf, _visto(lotti=(letto,)))
    assert r.lotti[0].stato is not Stato.VERIFICATO


def test_coda_del_codice_stabilimento_non_verificata_come_lotto():
    pdf = leggi_pdf((FIX / "modulo_compilabile.pdf").read_bytes())
    r = riconcilia(ENTRY, pdf, _visto(lotti=("ZK31459",), scadenze=("08-11-2026",)))
    assert r.lotti[0].stato is not Stato.VERIFICATO


def test_motivo_su_piu_righe_resta_verificato():
    testo = "Motivo\nErrata etichettatura del\nprodotto. Presenza CROSTACEI."
    r = riconcilia(ENTRY, _pdf(text=testo), _visto(motivo="Errata etichettatura del prodotto. Presenza CROSTACEI."))
    assert r.motivo.stato is Stato.VERIFICATO


def test_scadenza_uguale_alla_data_del_modulo_non_verificata():
    r = riconcilia(ENTRY, _pdf(text=TESTO), _visto(scadenze=("09/10/2026",)))
    assert r.scadenze[0].stato is Stato.DA_VERIFICARE and not r.pronto
    assert any("data del modulo" in n for n in r.note)


def test_scansione_con_strato_di_testo_mai_verificata():
    r = riconcilia(ENTRY, _pdf(kind="image", text="RICHIAMO\nK08842\n31/10/2026"),
                   _visto(lotti=("K08842",), scadenze=("31/10/2026",)))
    assert r.lotti[0].stato is Stato.DA_VERIFICARE and r.scadenze[0].stato is Stato.DA_VERIFICARE


def test_pagine_non_lette_rendono_incompleto():
    pdf = PdfContent(kind="text", form_values=(), text=TESTO, pagine_jpg=(b"x",), pagine_totali=6)
    r = riconcilia(ENTRY, pdf, _visto())
    assert r.incompleto and not r.pronto and any("pagine" in n for n in r.note)


RASFF = ("food - alert notification - official control on the market - formaggio\n"
         "Notification Link https://webgate.ec.europa.eu/irasff/notification/view/881577\n"
         "Notification number: 881577\nConsignment / lot number: LX7 QT204Z\nDurability date:\n"
         "Notification reference: (881577)\nLivelli di ocratossina A")


def test_notifica_rasff_al_posto_del_modulo_resta_incompleta():
    # il Ministero a volte allega la notifica RASFF: niente scadenza, e la data del lotto non lo è
    r = riconcilia(ENTRY, _pdf(text=RASFF), _visto(scadenze=("24/02/2026",)))
    assert r.incompleto and not r.pronto
    assert any("notifica RASFF" in n for n in r.note)


def test_modulo_che_cita_il_rasff_non_e_una_notifica():
    r = riconcilia(ENTRY, _pdf(text=TESTO + "\nRichiamo a seguito di notifica RASFF n. 881577"), _visto())
    assert not r.incompleto and r.pronto


# --- problemi minori ---
def test_lotto_uguale_al_codice_stabilimento_da_verificare():
    from dataclasses import replace
    form = ("077ZK31459", "K08842", "08-11-2026")
    visto = replace(_visto(lotti=("077ZK31459",), scadenze=("08-11-2026",)), codice_stabilimento="077ZK31459")
    r = riconcilia(ENTRY, _pdf(kind="form", form=form), visto)
    assert r.lotti[0].stato is Stato.DA_VERIFICARE and not r.pronto
    assert any("stabilimento" in n for n in r.note)


def test_lotti_duplicati_nella_stessa_lettura_uniti():
    r = riconcilia(ENTRY, _pdf(text=TESTO), _visto(lotti=("LX7 QT204Z", "lx7  qt204z")))
    assert [c.valore for c in r.lotti] == ["LX7 QT204Z"]



# --- elenchi e mesi a parole ---
ELENCO = "RICHIAMO\n26-250PACOA, 26-251PACOA\n28/02/2029\nLotto 260014 / 260015\nFEBBRAIO 2027\n25/12/2026 - 26/12/2026"


def test_lotti_in_elenco_sulla_stessa_riga_verificati():
    r = riconcilia(ENTRY, _pdf(text=ELENCO), _visto(lotti=("26-250PACOA", "26-251PACOA", "26-250PACO"),
                                                    scadenze=("28/02/2029",)))
    assert [c.stato for c in r.lotti] == [Stato.VERIFICATO, Stato.VERIFICATO, Stato.CONFLITTO]


def test_lettura_con_elenco_in_una_voce_viene_divisa():
    r = riconcilia(ENTRY, _pdf(text=ELENCO), _visto(lotti=("26-250PACOA; 26-251PACOA", "Lotto 260014 / 260015"),
                                                    scadenze=("25/12/2026 - 26/12/2026",)))
    assert [c.valore for c in r.lotti] == ["26-250PACOA", "26-251PACOA", "260014", "260015"]
    assert all(c.stato is Stato.VERIFICATO for c in r.lotti)
    assert [(c.valore, c.stato) for c in r.scadenze] == [("2026-12-25", Stato.VERIFICATO), ("2026-12-26", Stato.VERIFICATO)]


def test_scadenza_con_mese_a_parole_verificata():
    r = riconcilia(ENTRY, _pdf(text=ELENCO), _visto(lotti=("260014",), scadenze=("FEBBRAIO 2027",)))
    assert [(c.valore, c.stato) for c in r.scadenze] == [("2027-02", Stato.VERIFICATO)]



# --- anno dedotto ---
def test_scadenza_senza_anno_anno_dedotto_dal_modulo():
    from dataclasses import replace
    visto = replace(_visto(lotti=("14 OTT",), scadenze=("14 OTT",)), data_modulo="12.10.2026")
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\n12.10.2026\n14 OTT\nBottiglia 1000 ml"), visto)
    (s,) = r.scadenze
    assert (s.valore, s.stato) == ("14 OTT", Stato.VERIFICATO)       # al pubblico come stampato
    assert "2026-10-14" in s.nota
    assert any("dedotto" in n for n in r.note)


def test_scadenza_senza_anno_a_cavallo_d_anno():
    from dataclasses import replace
    visto = replace(_visto(lotti=("LX7 QT204Z",), scadenze=("14 GEN",)), data_modulo="20/12/2026")
    r = riconcilia(ENTRY, _pdf(text=TESTO + "\n14 GEN"), visto)
    assert "2027-01-14" in r.scadenze[0].nota


def test_scadenza_senza_anno_non_stampata_o_su_scansione():
    r = riconcilia(ENTRY, _pdf(text=TESTO), _visto(scadenze=("14 OTT",)))
    assert r.scadenze[0].stato is Stato.CONFLITTO
    r = riconcilia(ENTRY, _pdf(kind="image", text=""), _visto(scadenze=("14 OTT",)))
    assert r.scadenze[0].stato is Stato.DA_VERIFICARE and r.scadenze[0].nota


def test_nota_nel_dizionario_solo_se_presente():
    from allerta.models import Campo
    assert "nota" not in riconcilia(ENTRY, _pdf(text=TESTO), _visto()).to_dict()["scadenze"][0]
    assert Campo("x", Stato.VERIFICATO, "n").nota == "n"


def test_denominazione_del_modulo_salvata():
    r = riconcilia(ENTRY, _pdf(text=TESTO + "\nPerfetto moka"), _visto())
    assert (r.denominazione.valore, r.denominazione.stato) == ("Perfetto moka", Stato.VERIFICATO)
    assert r.to_dict()["denominazione"] == {"valore": "Perfetto moka", "stato": "verificato"}
    scansione = riconcilia(ENTRY, _pdf(kind="image"), _visto())
    assert scansione.denominazione.stato is Stato.DA_VERIFICARE


TESTO_INTERVALLO = "RICHIAMO\nMoka Prova\nLX7 QT204Z\ncon data di scadenza dal 26/10/26 al 11/11/26\n250g"


def _scad(r):
    return [(c.valore, c.stato, c.intervallo) for c in r.scadenze]


def test_intervallo_letto_come_due_date_si_ricompone_dal_testo():
    r = riconcilia(ENTRY, _pdf(text=TESTO_INTERVALLO), _visto(scadenze=("26/10/26", "11/11/26")))
    assert _scad(r) == [("2026-10-26", Stato.VERIFICATO, "dal"), ("2026-11-11", Stato.VERIFICATO, "al")]
    assert r.to_dict()["scadenze"][0] == {"valore": "2026-10-26", "stato": "verificato", "intervallo": "dal"}


def test_intervallo_letto_in_una_voce():
    r = riconcilia(ENTRY, _pdf(text=TESTO_INTERVALLO), _visto(scadenze=("dal 26/10/26 al 11/11/26",)))
    assert _scad(r) == [("2026-10-26", Stato.VERIFICATO, "dal"), ("2026-11-11", Stato.VERIFICATO, "al")]


def test_intervallo_che_il_pdf_non_contiene_non_si_conferma():
    testo = "RICHIAMO\nLX7 QT204Z\nscadenze 26/10/26 e 11/11/26"
    r = riconcilia(ENTRY, _pdf(text=testo), _visto(scadenze=("dal 26/10/26 al 11/11/26",)))
    assert [c.stato for c in r.scadenze] == [Stato.DA_VERIFICARE, Stato.DA_VERIFICARE]
    assert not r.pronto


def test_intervallo_in_una_scansione_resta_da_verificare():
    r = riconcilia(ENTRY, _pdf(kind="image"), _visto(scadenze=("dal 26/10/26 al 11/11/26",)))
    assert _scad(r) == [("2026-10-26", Stato.DA_VERIFICARE, "dal"), ("2026-11-11", Stato.DA_VERIFICARE, "al")]


def test_due_date_senza_intervallo_restano_due_date():
    r = riconcilia(ENTRY, _pdf(text="LX7 QT204Z\n26/10/2026 - 11/11/2026"), _visto(scadenze=("26/10/26", "11/11/26")))
    assert [c.intervallo for c in r.scadenze] == [None, None]


# ---- lotti scritti nella stessa casella con " - " (gpt-4.1-mini li lascia in una voce: Biscotti Frolle-Saraceni) ----
def test_lotti_separati_da_trattini_in_una_casella():
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\n260415010 - 260512010 - 260402010\n29-05-2027"),
                   _visto(lotti=("260415010 - 260512010 - 260402010",)))
    assert [(c.valore, c.stato) for c in r.lotti] == [("260415010", Stato.VERIFICATO), ("260512010", Stato.VERIFICATO),
                                                      ("260402010", Stato.VERIFICATO)]
    assert r.pronto


def test_trattino_attaccato_resta_un_lotto():
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\n257502493- ARK03901\n12/2027"),
                   _visto(lotti=("257502493- ARK03901",), scadenze=("12/2027",)))
    assert [(c.valore, c.stato) for c in r.lotti] == [("257502493- ARK03901", Stato.VERIFICATO)]


def test_pezzo_senza_cifre_non_si_divide():
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\nABCDE - 12345\n29-05-2027"), _visto(lotti=("ABCDE - 12345",)))
    assert [c.valore for c in r.lotti] == ["ABCDE - 12345"]


def test_voce_con_trattini_non_ritrovata_resta_intera_in_conflitto():
    """Se il PDF non contiene la voce, non c'è nulla che dica come dividerla: resta intera, in conflitto (controllo)."""
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\n260415010\n29-05-2027"), _visto(lotti=("260415010 - 260512010",)))
    assert [(c.valore, c.stato) for c in r.lotti] == [("260415010 - 260512010", Stato.CONFLITTO)]
    assert not r.pronto


def test_lotto_abbreviato_da_verificare():
    """Salame magro 24/11/2026: "V262871-019, -020, -021". Un pezzo che comincia con il trattino non è un lotto intero:
    mai verificato (completarlo in "V262871-020" vorrebbe dire inventare un valore che il PDF non scrive)."""
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\nV262871-019, -020, -021\n29-05-2027"),
                   _visto(lotti=("V262871-019", "-020", "-021")))
    assert [(c.valore, c.stato) for c in r.lotti] == [("V262871-019", Stato.VERIFICATO), ("-020", Stato.DA_VERIFICARE),
                                                      ("-021", Stato.DA_VERIFICARE)]
    assert not r.pronto and any("abbreviato" in n for n in r.note)


def test_trattino_spaziato_dal_lettore_non_divide_un_codice():
    """Revisione finale (24/11/2026): il lettore normalizza gli spazi attorno al trattino. Decide il PDF: se nel PDF
    il trattino è attaccato, il codice resta intero (mai pezzi di codice verificati)."""
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\n257502493- ARK03901\n12/2027"),
                   _visto(lotti=("257502493 - ARK03901",), scadenze=("12/2027",)))
    assert [c.valore for c in r.lotti] == ["257502493 - ARK03901"]
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\nL2501-12345\n29-05-2027"), _visto(lotti=("L2501 - 12345",)))
    assert [c.valore for c in r.lotti] == ["L2501 - 12345"]


def test_pezzi_di_forma_diversa_non_si_dividono_anche_se_il_pdf_ha_gli_spazi():
    r = riconcilia(ENTRY, _pdf(text="RICHIAMO\n257502493 - ARK03901\n12/2027"),
                   _visto(lotti=("257502493 - ARK03901",), scadenze=("12/2027",)))
    assert [c.valore for c in r.lotti] == ["257502493 - ARK03901"]
