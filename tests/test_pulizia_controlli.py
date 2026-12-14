"""Dopo la decisione il controllo si riduce a una riga e le foto del modulo si cancellano (chat pulita)."""
import dataclasses
from datetime import datetime, timedelta, timezone

import pytest

from allerta.configurazione import Config
from allerta.store import Store
from allerta.telegram import codice_chiave, elabora_risposte, invia_controlli, scarti_automatici
from esempi import ep, prodotto
from finto_telegram import FintoTelegram

ORA = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)
CFG = Config(chat_utente=42, pausa_secondi=0)
NIENTE = lambda s: None  # noqa: E731


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "a.db") as s:
        yield s


def _da_controllare(*prodotti):
    e = ep(*prodotti) if prodotti else ep()
    return dataclasses.replace(e, stato="da_controllare", motivi=("lotti o scadenze da verificare",))


def _inviato(store, tmp_path, e, pagine=2):
    for n in range(1, pagine + 1):
        (tmp_path / f"{e.prodotti[0].avvisi[0].slug}_p{n}.jpg").write_bytes(b"jpg")
    api = FintoTelegram()
    invia_controlli(api, store, CFG, [e], tmp_path, {}, ORA, sleep=NIENTE)
    (album,) = api.tipo("album")
    return store.controllo(e.chiave)["messaggio_id"], list(range(101, 101 + pagine))


def _tocco(dato, mid):
    return {"update_id": 1, "callback_query": {"id": "cb1", "from": {"id": 42}, "data": dato,
                                               "message": {"message_id": mid, "chat": {"id": 42}, "text": "T"}}}


def test_conferma_riduce_a_una_riga_e_cancella_le_foto(store, tmp_path):
    e = _da_controllare()
    mid, foto = _inviato(store, tmp_path, e)
    api = FintoTelegram([_tocco("c:" + codice_chiave(e.chiave), mid)])
    assert elabora_risposte(api, store, CFG, ORA) == 1
    assert [c[2] for c in api.tipo("cancella")] == foto
    (edit,) = api.tipo("edit")
    assert edit[2] == mid and edit[3].startswith("✅ Confermato") and "Bialetti" in edit[3] and "13/10" in edit[3]
    assert "\n" not in edit[3]


def test_scarto_automatico_cancella_le_foto(store, tmp_path):
    e = _da_controllare()
    mid, foto = _inviato(store, tmp_path, e)
    api = FintoTelegram()
    assert scarti_automatici(api, store, CFG, datetime.now(timezone.utc) + timedelta(hours=25)) == 1
    assert [c[2] for c in api.tipo("cancella")] == foto
    assert api.tipo("edit")[0][3].startswith("⏱️ Scartato in automatico")


def test_controllo_superato_cancella_le_foto_vecchie(store, tmp_path):
    e = _da_controllare()
    mid, foto = _inviato(store, tmp_path, e)
    nuovo = dataclasses.replace(_da_controllare(prodotto(lotti=("ALTRO1",))), chiave=e.chiave)
    api = FintoTelegram()
    invia_controlli(api, store, CFG, [nuovo], tmp_path, {}, ORA, sleep=NIENTE)
    assert [c[2] for c in api.tipo("cancella")] == foto
    assert api.tipo("edit")[0][2] == mid and api.tipo("edit")[0][3].startswith("↩️ Superato")


def test_controllo_che_non_serve_piu_si_chiude(store, tmp_path):
    # il richiamo è diventato pronto senza decisione (es. la card ora ci sta): il controllo aperto si chiude da solo
    e = _da_controllare()
    mid, foto = _inviato(store, tmp_path, e)
    pronto = dataclasses.replace(e, stato="pronto", motivi=())
    api = FintoTelegram()
    invia_controlli(api, store, CFG, [pronto], tmp_path, {e.chiave: {"stato": "pronto", "motivi": []}}, ORA, sleep=NIENTE)
    assert store.controllo(e.chiave)["stato"] == "risolto"
    assert [c[2] for c in api.tipo("cancella")] == foto and api.tipo("edit")[0][3].startswith("✅ Non serve più")
