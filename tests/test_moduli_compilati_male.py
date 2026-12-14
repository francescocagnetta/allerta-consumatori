"""Moduli compilati male dalle aziende, che bloccavano la generazione anche dopo la conferma (14/11/2026):
- Salumi Emmedue (26/10): nove scadenze attaccate con il trattino, "28/10/26-29/10/26-…";
- Latteria Chiuro (29/10): 18 lotti e la scadenza in due caselle, "DAL 24/10/2026" e "AL 12/11/2026";
- La Quercia (26/10): nella casella del lotto "dal 23/10/2026 al 18/11/2026", in quella della scadenza "AVVERTENZE".
E un richiamo confermato che si blocca in generazione non resta più in silenzio: va al bot con il solo Scarta."""
import dataclasses
from datetime import date, datetime, timezone

import pytest

from allerta.configurazione import Config
from allerta.episodi import raccogli_episodi
from allerta.generazione import impronta_dati
from allerta.grafica import Grafica
from allerta.models import ArchiveEntry, PdfContent, Stato, VisionFields
from allerta.normalize import dividi_elenco
from allerta.reconcile import riconcilia
from allerta.store import Store
from allerta.telegram import invia_controlli
from esempi import ep, prodotto
from finto_telegram import FintoTelegram

EMMEDUE = "28/10/26-29/10/26-30/10/26-31/10/26-01/11/26-02/11/26-04/11/26-05/11/26-06/11/26"


# ---------------- date attaccate con il trattino ----------------
def test_date_complete_attaccate_si_dividono():
    assert dividi_elenco(EMMEDUE, trattini=True) == EMMEDUE.split("-")


@pytest.mark.parametrize("compressa", ["7-8-9/10/26", "28-10-26", "28-10-2026", "28/10/26 - 29/10/26 28gg"])
def test_forme_compresse_o_dubbie_restano_intere(compressa):
    assert len(dividi_elenco(compressa, trattini=True)) <= 2          # " - " separa già, il resto non si inventa
    assert "7-8-9/10/26" in dividi_elenco("7-8-9/10/26", trattini=True)


# ---------------- riconciliazione ----------------
ENTRY = ArchiveEntry(id="u1", slug="u1", titolo="6 uova fresche", marca="Latteria Chiuro",
                     data_pubblicazione=date(2026, 10, 29), motivo_categoria="Richiamo per rischio microbiologico",
                     pdf_urls=("/u1.pdf",))


def _visto(scadenze, lotti=("251026",)):
    return VisionFields(tipo_avviso="richiamo", marchio="LATTERIA CHIURO", denominazione="6 uova fresche", lotti=lotti,
                        scadenze=scadenze, peso_volume=None, produttore=None, sede_stabilimento=None,
                        motivo="PRESENZA DI SALMONELLA", avvertenze="NON CONSUMARE", data_modulo="23/10/2026")


def _pdf(testo="RICHIAMO 23/10/2026 251026 DAL 24/10/2026 AL 12/11/2026 PRESENZA DI SALMONELLA NON CONSUMARE"):
    return PdfContent(kind="text", form_values=(), text=testo, pagine_jpg=(b"x",))


def test_dal_e_al_in_due_caselle_diventano_un_intervallo():
    r = riconcilia(ENTRY, _pdf(), _visto(("DAL 24/10/2026", "AL 12/11/2026")))
    assert [(c.valore, c.intervallo) for c in r.scadenze] == [("2026-10-24", "dal"), ("2026-11-12", "al")]
    assert all(c.stato is Stato.VERIFICATO for c in r.scadenze)


def test_scadenza_che_non_e_una_data_si_toglie_e_lo_dice():
    r = riconcilia(ENTRY, _pdf(), _visto(("AVVERTENZE",)))
    assert r.scadenze == [] and "scadenza 'AVVERTENZE' non è una data: tolta" in r.note


def test_tutte_le_scadenze_resta():
    r = riconcilia(ENTRY, _pdf("RICHIAMO TUTTE LE SCADENZE"), _visto(("TUTTE LE SCADENZE",)))
    assert [c.valore for c in r.scadenze] == ["TUTTE LE SCADENZE"]


def test_il_controllo_dice_perche_manca_la_scadenza():
    c = lambda v: {"valore": v, "stato": "verificato"}  # noqa: E731
    lettura = {"archive_ids": ["u1"], "marca": "Latteria Chiuro", "prodotto": "6 uova fresche",
               "motivo_categoria": "Richiamo per rischio microbiologico", "data_pubblicazione": "2026-10-29",
               "lotti": [c("251026")], "scadenze": [], "peso_volume": c("6 uova"), "produttore": c("P"),
               "sede_stabilimento": c("S"), "motivo": c("Salmonella"), "avvertenze": c("Non consumare"),
               "note": ["scadenza 'AVVERTENZE' non è una data: tolta"], "incompleto": False, "pronto": False}
    (e,) = raccogli_episodi([ENTRY], [lettura])
    assert "6 uova fresche: scadenza 'AVVERTENZE' non è una data: tolta" in e.motivi
    assert not any("casella è vuota" in m for m in e.motivi)


# ---------------- card: tanti lotti, lotti lunghi ----------------
@pytest.fixture(scope="module")
def g():
    with Grafica() as gr:
        yield gr


CHIURO = ("L 241026", "251026", "261026", "271026", "281026", "291026", "311026", "011126", "021126", "031126",
          "041126", "051126", "071126", "081126", "091126", "101126", "111126", "121126")


def test_card_con_18_lotti(g):
    e = ep(prodotto("6 uova fresche da allevamento a terra - M - categoria a", lotti=CHIURO,
                    scadenze=("2026-10-24", "2026-11-12")))
    g.card_avviso(e, [None])                                    # prima: TestoTroppoLungo
    html = g._html_card_avviso(e, [None])
    assert all(f"<span class='nw'>{x}</span>" in html for x in CHIURO)   # a capo solo tra un codice e l'altro


@pytest.mark.parametrize("lotto", ["dal 23/10/2026 al 18/11/2026", "257502493-ARK03901-XYZ-0001"])
def test_lotto_lungo_nella_card(g, lotto):
    e = ep(prodotto("Uova fresche da galline allevate a terra", lotti=(lotto,), scadenze=()))
    g.card_avviso(e, [None])                                     # prima: TestoTroppoLungo


def test_card_due_prodotti_con_nove_scadenze(g):
    e = ep(prodotto("Salsicciotta con finocchio – COD 5", "s1", ("49322",), tuple(
        f"2026-{m:02d}-{d:02d}" for m, d in ((10, 28), (10, 29), (10, 30), (10, 31), (11, 1), (11, 2), (11, 4),
                                             (11, 5), (11, 6)))),
           prodotto("Pasta di Salame con pepe – COD 771", "s2", ("49322",), ("2026-10-26",)))
    g.card_avviso(e, [None, None])


# ---------------- confermato ma bloccato in generazione: al bot con il solo Scarta ----------------
ORA = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)
CFG = Config(chat_utente=42, pausa_secondi=0)


def test_confermato_bloccato_in_generazione_va_al_bot(tmp_path):
    e = dataclasses.replace(ep(), stato="da_controllare", motivi=("Moka: lotti o scadenze da verificare",))
    registro = {e.chiave: {"stato": "da_controllare", "motivi": ["testo troppo lungo: card avviso"]}}
    with Store(tmp_path / "a.db") as store:
        store.salva_controllo(e.chiave, impronta_dati(e), "confermato", 7)
        api = FintoTelegram()
        assert invia_controlli(api, store, CFG, [e], tmp_path, registro, ORA, sleep=lambda s: None) == 1
        (msg,) = api.tipo("msg")
        assert [t for t, _ in msg[3]] == ["Scarta"] and "testo troppo lungo: card avviso" in msg[2]
        # inviato una volta sola
        assert invia_controlli(api, store, CFG, [e], tmp_path, registro, ORA, sleep=lambda s: None) == 0


def test_confermato_senza_blocco_non_si_rimanda(tmp_path):
    e = dataclasses.replace(ep(), stato="da_controllare", motivi=("Moka: lotti o scadenze da verificare",))
    registro = {e.chiave: {"stato": "da_controllare", "motivi": ["Moka: lotti o scadenze da verificare"]}}
    with Store(tmp_path / "a.db") as store:
        store.salva_controllo(e.chiave, impronta_dati(e), "confermato", 7)
        assert invia_controlli(FintoTelegram(), store, CFG, [e], tmp_path, registro, ORA, sleep=lambda s: None) == 0
