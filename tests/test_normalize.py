from allerta.normalize import norm_codice, norm_data, date_nel_testo


def test_norm_codice_spazi_e_maiuscole():
    assert norm_codice(" lc5  bd149t ") == "LC5BD149T"


def test_norm_codice_trattini_e_apostrofi():
    assert norm_codice("A–269—F") == "A-269-F"
    assert norm_codice("SOCIETA’ BENEFIT") == norm_codice("SOCIETA' BENEFIT")


def test_norm_data_formati_completi():
    assert norm_data("29-05-2027") == "2027-05-29"
    assert norm_data("29/05/2027") == "2027-05-29"
    assert norm_data("31/10/26") == "2026-10-31"
    assert norm_data(" 08.11.2026 ") == "2026-11-08"


def test_norm_data_solo_mese_anno():
    assert norm_data("12/2027") == "2027-12"


def test_norm_data_refusi_e_date_impossibili():
    assert norm_data("16.102026") is None
    assert norm_data("31/02/2027") is None
    assert norm_data("") is None


def test_date_nel_testo_trova_tutte():
    testo = "Scad. 29-05-2027\nTMC 12/2027 e lotto L260/26"
    assert date_nel_testo(testo) == {"2027-05-29", "2027-12"}


# --- mesi scritti a parole ed elenchi ---
import pytest

from allerta.normalize import dividi_elenco


@pytest.mark.parametrize("raw, iso", [
    ("FEBBRAIO 2027", "2027-02"), ("Feb. 2027", "2027-02"), ("feb 2027", "2027-02"),
    ("29 ottobre 2026", "2026-10-29"), ("1 Sett. 2026", "2026-09-01"), ("dicembre 2026", "2026-12"),
])
def test_norm_data_mesi_a_parole(raw, iso):
    assert norm_data(raw) == iso


def test_norm_data_mese_senza_anno_resta_illeggibile():
    assert norm_data("14 OTT") is None


def test_date_nel_testo_con_mesi_a_parole():
    assert {"2027-02", "2026-10-29"} <= date_nel_testo("Scadenza: Feb. 2027\nTMC 29 ottobre 2026")


@pytest.mark.parametrize("raw, attesi", [
    ("26-250PACOA, 26-251PACOA; 26-252PACOA e 26-253PACOA", ["26-250PACOA", "26-251PACOA", "26-252PACOA", "26-253PACOA"]),
    ("Lotto 260014 / 260015", ["260014", "260015"]),
    ("N. 210", ["210"]),
    ("L   VS157", ["L   VS157"]),
    ("L260/26", ["L260/26"]),
    ("07 - 08 - 09 ottobre 2026", ["07 - 08 - 09 ottobre 2026"]),   # notazione compressa: non si divide
])
def test_dividi_elenco_lotti(raw, attesi):
    assert dividi_elenco(raw) == attesi


@pytest.mark.parametrize("raw, attesi", [
    ("25/12/2026 - 26/12/2026", ["25/12/2026", "26/12/2026"]),
    ("30/09/2026 - 02-03/10/2026", ["30/09/2026", "02-03/10/2026"]),
    ("27-28-29 /09/2026", ["27-28-29 /09/2026"]),
    ("11/09/2026, 12/09/2026; 13/09/2026", ["11/09/2026", "12/09/2026", "13/09/2026"]),
])
def test_dividi_elenco_date(raw, attesi):
    assert dividi_elenco(raw, trattini=True) == attesi


# --- scadenze senza anno ---
from datetime import date as _date

from allerta.normalize import deduci_anno, giorno_mese


@pytest.mark.parametrize("raw, atteso", [("14 OTT", (14, 10)), ("14 ott.", (14, 10)), ("3 Gennaio", (3, 1)),
                                         ("FEBBRAIO 2027", None), ("14/10", None), ("OTT", None)])
def test_giorno_mese(raw, atteso):
    assert giorno_mese(raw) == atteso


def test_deduci_anno_prima_data_dopo_il_modulo():
    assert deduci_anno(14, 10, _date(2026, 10, 12)) == _date(2026, 10, 14)
    assert deduci_anno(14, 1, _date(2026, 12, 20)) == _date(2027, 1, 14)    # richiamo di dicembre, scadenza a gennaio
    assert deduci_anno(12, 10, _date(2026, 10, 12)) == _date(2026, 10, 12)  # stesso giorno: resta quell'anno
    assert deduci_anno(29, 2, _date(2026, 3, 1)) is None                    # nessun 29/2 nei prossimi 12 mesi


from allerta.normalize import intervallo_date, intervalli_nel_testo  # noqa: E402


def test_intervallo_di_date():
    assert intervallo_date("dal 26/10/26 al 11/11/26") == ("26/10/26", "11/11/26")
    assert intervallo_date("16/10/2026 al 07/11/2026") == ("16/10/2026", "07/11/2026")
    assert intervallo_date("Scadenze dal: 17/10/2026 fino al 07/11/2026") == ("17/10/2026", "07/11/2026")
    assert intervallo_date("26/10/26 - 11/11/26") is None and intervallo_date("29/05/2027") is None


def test_intervalli_nel_testo_del_pdf():
    t = "Lotti: L260/26, 281/26\nScadenze dal: 17/10/2026 al 07/11/2026\nSpresiano"
    assert intervalli_nel_testo(t) == {("2026-10-17", "2026-11-07")}
    assert intervalli_nel_testo("con data di scadenza dal 26/10/26 al\n 11/11/26") == {("2026-10-26", "2026-11-11")}
    assert intervalli_nel_testo("scadenze 26/10/26 - 11/11/26") == set()
