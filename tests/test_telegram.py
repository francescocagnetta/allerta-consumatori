import dataclasses
from datetime import date, datetime, timedelta, timezone

import pytest

from allerta.configurazione import Config, carica_config
from allerta.generazione import impronta_dati
from allerta.store import Store
from allerta.telegram import (codice_chiave, collega, conferma_possibile, elabora_risposte, invia_controlli,
                              scarti_automatici)
from esempi import ep, prodotto
from finto_telegram import FintoTelegram

ORA = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)
CFG = Config(chat_utente=42, pausa_secondi=0)
NIENTE = lambda s: None  # noqa: E731


def _da_controllare():
    e = ep()
    return dataclasses.replace(e, stato="da_controllare",
                               motivi=(f"{e.prodotti[0].titolo}: lotti o scadenze da verificare",))


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "a.db") as s:
        yield s


@pytest.fixture
def avvisi(tmp_path):
    d = tmp_path / "avvisi"
    d.mkdir()
    (d / "b1_p1.jpg").write_bytes(b"jpg")
    return d


def test_conferma_possibile_solo_per_valori():
    assert conferma_possibile(_da_controllare())
    p = prodotto()
    p.richiamo["incompleto"] = True
    assert not conferma_possibile(dataclasses.replace(_da_controllare(), prodotti=(p,)))
    p = prodotto()
    p.richiamo["avvertenze"] = {"valore": None, "stato": "mancante"}
    assert not conferma_possibile(dataclasses.replace(_da_controllare(), prodotti=(p,)))
    assert not conferma_possibile(dataclasses.replace(_da_controllare(),
                                                      motivi=("motivo diversi nello stesso episodio",)))
    assert not conferma_possibile(_da_controllare(), ["testo troppo lungo: card avviso"])
    assert not conferma_possibile(ep())                      # pronto: niente da confermare


def test_invia_controllo_con_foto_e_pulsanti(store, avvisi):
    api, e = FintoTelegram(), _da_controllare()
    assert invia_controlli(api, store, CFG, [e], avvisi, {}, ORA, sleep=NIENTE) == 1
    assert api.tipo("foto") and api.tipo("foto")[0][1] == 42
    (msg,) = api.tipo("msg")
    assert msg[1] == 42 and "LC5 BD149T" in msg[2] and "lotti o scadenze da verificare" in msg[2]
    assert [t for t, _ in msg[3]] == ["Conferma", "Scarta"]
    assert all(len(d.encode()) <= 64 for _, d in msg[3])          # limite di Telegram per i pulsanti
    assert store.controllo(e.chiave)["stato"] == "inviato"


def test_solo_scarta_se_non_confermabile(store, avvisi):
    api = FintoTelegram()
    registro = {ep().chiave: {"stato": "da_controllare", "motivi": ["testo troppo lungo: card avviso"]}}
    # pronto nei dati, ma bloccato in generazione: va al bot con il solo Scarta
    assert invia_controlli(api, store, CFG, [ep()], avvisi, registro, ORA, sleep=NIENTE) == 1
    (msg,) = api.tipo("msg")
    assert [t for t, _ in msg[3]] == ["Scarta"] and "si può solo scartare" in msg[2]


def test_controllo_non_rimandato(store, avvisi):
    api, e = FintoTelegram(), _da_controllare()
    invia_controlli(api, store, CFG, [e], avvisi, {}, ORA, sleep=NIENTE)
    assert invia_controlli(api, store, CFG, [e], avvisi, {}, ORA, sleep=NIENTE) == 0


def test_controllo_rimandato_se_cambiano_i_dati(store, avvisi):
    e = _da_controllare()
    store.salva_controllo(e.chiave, "impronta-vecchia", "scartato", 7)
    assert invia_controlli(FintoTelegram(), store, CFG, [e], avvisi, {}, ORA, sleep=NIENTE) == 1


def test_fuori_finestra_non_inviato(store, avvisi):
    e = dataclasses.replace(_da_controllare(), data=date(2026, 8, 1))
    assert invia_controlli(FintoTelegram(), store, CFG, [e], avvisi, {}, ORA, sleep=NIENTE) == 0


def _callback(uid, chat, dato, testo="Testo del controllo", mid=101):
    return {"update_id": uid, "callback_query": {"id": f"cb{uid}", "from": {"id": chat}, "data": dato,
                                                 "message": {"message_id": mid, "chat": {"id": chat}, "text": testo}}}


def test_risposta_conferma_registrata_e_messaggio_aggiornato(store):
    e = _da_controllare()
    store.salva_controllo(e.chiave, impronta_dati(e), "inviato", 101)
    api = FintoTelegram([_callback(1, 42, "c:" + codice_chiave(e.chiave))])
    assert elabora_risposte(api, store, CFG, ORA) == 1
    assert store.controllo(e.chiave)["stato"] == "confermato"
    (edit,) = api.tipo("edit")
    assert edit[2] == 101 and edit[3].startswith("✅ Confermato")


def test_conferma_da_altra_chat_ignorata(store):
    e = _da_controllare()
    store.salva_controllo(e.chiave, impronta_dati(e), "inviato", 101)
    api = FintoTelegram([_callback(1, 999, "c:" + codice_chiave(e.chiave))])
    assert elabora_risposte(api, store, CFG, ORA) == 0
    assert store.controllo(e.chiave)["stato"] == "inviato" and not api.tipo("edit")


def test_scarto_automatico_dopo_24_ore(store):
    e = _da_controllare()
    store.salva_controllo(e.chiave, impronta_dati(e), "inviato", 101)
    adesso = datetime.now(timezone.utc)
    assert scarti_automatici(FintoTelegram(), store, CFG, adesso + timedelta(hours=23)) == 0
    api = FintoTelegram()
    assert scarti_automatici(api, store, CFG, adesso + timedelta(hours=25)) == 1
    assert store.controllo(e.chiave)["stato"] == "scartato_auto" and "24 ore" in api.tipo("edit")[0][3]


def _start(uid, chat, user):
    return {"update_id": uid, "message": {"chat": {"id": chat, "type": "private"},
                                          "from": {"username": user, "first_name": user}, "text": "/start"}}


def test_collega_salva_la_chat_dell_utente(tmp_path):
    api = FintoTelegram([_start(1, 77, "Sconosciuto"), _start(2, 42, "Francesco")])
    p = tmp_path / "allerta.json"
    trovate = collega(api, Config(), p, "francesco")
    assert {t["chat_id"] for t in trovate} == {77, 42}
    assert carica_config(p).chat_utente == 42 and api.tipo("msg")[0][1] == 42


def test_offset_salvato(store):
    api = FintoTelegram([_callback(5, 42, "c:nessuno")])
    elabora_risposte(api, store, CFG, ORA)
    elabora_risposte(api, store, CFG, ORA)
    assert api.offsets == [None, 6]
