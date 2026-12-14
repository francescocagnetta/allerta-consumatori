"""Annulla: una decisione presa per sbaglio si ritira finché il richiamo non è uscito nel canale."""
import dataclasses
from datetime import datetime, timedelta, timezone

import pytest

from allerta.configurazione import Config
from allerta.store import Store
from allerta.telegram import codice_chiave, elabora_risposte, invia_controlli, scarti_automatici
from esempi import ep
from finto_telegram import FintoTelegram

ORA = datetime(2026, 10, 23, 9, tzinfo=timezone.utc)
CFG = Config(chat_utente=42, pausa_secondi=0)
NIENTE = lambda s: None  # noqa: E731


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "a.db") as s:
        yield s


def _e():
    return dataclasses.replace(ep(), stato="da_controllare", motivi=("lotti o scadenze da verificare",))


def _tocco(dato, mid, uid=1):
    return {"update_id": uid, "callback_query": {"id": f"cb{uid}", "from": {"id": 42}, "data": dato,
                                                 "message": {"message_id": mid, "chat": {"id": 42}, "text": "T"}}}


def _deciso(store, tmp_path, azione="c"):
    e = _e()
    invia_controlli(FintoTelegram(), store, CFG, [e], tmp_path, {}, ORA, sleep=NIENTE)
    mid = store.controllo(e.chiave)["messaggio_id"]
    api = FintoTelegram([_tocco(f"{azione}:{codice_chiave(e.chiave)}", mid)])
    elabora_risposte(api, store, CFG, ORA)
    return e, mid, api


def test_la_riga_della_decisione_ha_annulla(store, tmp_path):
    e, mid, api = _deciso(store, tmp_path)
    (edit,) = api.tipo("edit")
    assert edit[3].startswith("✅ Confermato") and edit[4] == [("↩️ Annulla", "u:" + codice_chiave(e.chiave))]


def test_annulla_rimanda_il_controllo(store, tmp_path):
    e, mid, _ = _deciso(store, tmp_path, "s")
    rimandati = []
    api = FintoTelegram([_tocco("u:" + codice_chiave(e.chiave), mid, uid=2)])
    elabora_risposte(api, store, CFG, ORA, dopo_annullo=rimandati.append)
    assert store.controllo(e.chiave) is None and rimandati == [e.chiave]
    assert api.tipo("edit")[0][3].startswith("↩️ Annullato") and not api.tipo("edit")[0][4]
    api2 = FintoTelegram()
    assert invia_controlli(api2, store, CFG, [e], tmp_path, {}, ORA, sleep=NIENTE) == 1   # si può scegliere di nuovo


def test_annulla_dopo_la_pubblicazione_non_vale(store, tmp_path):
    e, mid, _ = _deciso(store, tmp_path)
    store.salva_pubblicazione(e.chiave, "imp", "@canale", [9])
    api = FintoTelegram([_tocco("u:" + codice_chiave(e.chiave), mid, uid=2)])
    elabora_risposte(api, store, CFG, ORA, dopo_annullo=lambda k: None)
    assert store.controllo(e.chiave)["stato"] == "confermato" and not api.tipo("edit")


def test_anche_lo_scarto_automatico_si_annulla(store, tmp_path):
    e = _e()
    invia_controlli(FintoTelegram(), store, CFG, [e], tmp_path, {}, ORA, sleep=NIENTE)
    api = FintoTelegram()
    scarti_automatici(api, store, CFG, datetime.now(timezone.utc) + timedelta(hours=25))
    assert api.tipo("edit")[0][4] == [("↩️ Annulla", "u:" + codice_chiave(e.chiave))]


def test_annulla_passa_il_rinvio(store, tmp_path):
    e, mid, _ = _deciso(store, tmp_path)
    rimandati = []
    api = FintoTelegram([_tocco("u:" + codice_chiave(e.chiave), mid, uid=2)])
    elabora_risposte(api, store, CFG, ORA, dopo_annullo=rimandati.append)
    assert rimandati == [e.chiave]
