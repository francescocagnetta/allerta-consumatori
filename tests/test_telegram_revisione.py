"""Test dei problemi trovati dalla revisione finale della tappa 4."""
import dataclasses
from datetime import datetime, timezone

import pytest

from allerta.configurazione import Config, carica_segreti
from allerta.generazione import impronta_dati
from allerta.store import Store
from allerta import telegram
from allerta.telegram import codice_chiave, elabora_risposte, invia_controlli, pubblica
from allerta.telegram_api import ErroreTelegram
from esempi import ep, prodotto
from finto_telegram import FintoTelegram

ORA = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)
CFG = Config(chat_utente=42, pausa_secondi=0)
NIENTE = lambda s: None  # noqa: E731


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "a.db") as s:
        yield s


def _da_controllare(e=None):
    e = e or ep()
    return dataclasses.replace(e, stato="da_controllare", motivi=(f"{e.prodotti[0].titolo}: lotti o scadenze da verificare",))


def _callback(uid, chat, dato, mid=101):
    return {"update_id": uid, "callback_query": {"id": f"cb{uid}", "from": {"id": chat}, "data": dato,
                                                 "message": {"message_id": mid, "chat": {"id": chat}, "text": "T"}}}


def test_risposta_registrata_anche_se_telegram_rifiuta_la_risposta_al_tocco(store):
    # con il giro orario la risposta al tocco arriva tardi e Telegram la rifiuta: non deve fermare nulla
    a, b = _da_controllare(), _da_controllare(ep(prodotto("Altro", "x1")))
    b = dataclasses.replace(b, chiave="2026-10-13_altro_chimico")
    store.salva_controllo(a.chiave, impronta_dati(a), "inviato", 101)
    store.salva_controllo(b.chiave, impronta_dati(b), "inviato", 102)
    api = FintoTelegram([_callback(1, 42, "c:" + codice_chiave(a.chiave), 101),
                         _callback(2, 42, "s:" + codice_chiave(b.chiave), 102)], risposte_rotte=True)
    assert elabora_risposte(api, store, CFG, ORA) == 2
    assert store.controllo(a.chiave)["stato"] == "confermato" and store.controllo(b.chiave)["stato"] == "scartato"


def test_tocco_su_messaggio_superato_ignorato(store):
    e = _da_controllare()
    store.salva_controllo(e.chiave, impronta_dati(e), "inviato", 205)       # controllo nuovo: messaggio 205
    api = FintoTelegram([_callback(1, 42, "c:" + codice_chiave(e.chiave), 101)])   # tocco sul vecchio messaggio 101
    assert elabora_risposte(api, store, CFG, ORA) == 0
    assert store.controllo(e.chiave)["stato"] == "inviato"


def test_nuovo_controllo_rende_superato_il_vecchio(store, tmp_path):
    e = _da_controllare()
    store.salva_controllo(e.chiave, "impronta-vecchia", "inviato", 101)
    api = FintoTelegram()
    invia_controlli(api, store, CFG, [e], tmp_path, {}, ORA, sleep=NIENTE)
    assert any(c[2] == 101 and "superato" in c[3].lower() for c in api.tipo("edit"))


def test_errore_su_un_controllo_non_blocca_gli_altri(store, tmp_path):
    (tmp_path / "b1_p1.jpg").write_bytes(b"jpg")
    a = _da_controllare()
    b = dataclasses.replace(_da_controllare(ep(prodotto("Altro", "x1"))), chiave="2026-10-14_altro_chimico")
    api = FintoTelegram(errore_al=0)                  # la foto del primo controllo fallisce
    assert invia_controlli(api, store, CFG, [a, b], tmp_path, {}, ORA, sleep=NIENTE) == 1
    assert store.controllo(b.chiave)["stato"] == "inviato" and store.controllo(a.chiave) is None


def test_testo_controllo_entro_i_limiti_di_telegram():
    tanti = ep(*[prodotto(f"Cornetto farcito con crema numero {i}", f"c{i}", (f"LOTTO{i:04d}ABC",)) for i in range(200)])
    t = telegram.testo_controllo(_da_controllare(tanti), ["lotti o scadenze da verificare"], True)
    assert len(t) <= 4000 and "altri" in t


def test_invio_interrotto_non_si_ripubblica(store, tmp_path):
    d = tmp_path / "2026-10-13_bialetti_chimico"
    d.mkdir()
    (d / "card_1_avviso.png").write_bytes(b"png")
    (d / "didascalia_telegram.txt").write_text("RICHIAMO", encoding="utf-8")
    store.salva_contenuto(d.name, "imp", "pronto", [], d.as_posix())
    store.kv_scrivi(f"in_corso:{d.name}", "imp")           # invio partito al giro prima, mai registrato
    api = FintoTelegram()
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 0
    assert not api.tipo("foto") and store.pubblicazione(d.name) is not None
    assert any("controlla il canale" in m[2] for m in api.tipo("msg"))


class ReteCaduta(FintoTelegram):
    def send_media_group(self, chat, foto, didascalia, silenzioso, formato=None):
        raise ErroreTelegram("sendMediaGroup", "TimeoutError", incerto=True)


def _pronto(store, tmp_path, nome="2026-10-13_bialetti_chimico"):
    d = tmp_path / nome
    d.mkdir()
    for n in ("card_1_avviso.png", "card_2_approfondimento.png"):
        (d / n).write_bytes(b"png")
    (d / "didascalia_telegram.txt").write_text("RICHIAMO", encoding="utf-8")
    store.salva_contenuto(d.name, "imp", "pronto", [], d.as_posix())
    return d.name


def test_senza_risposta_resta_in_corso_con_rifiuto_si_riprova(store, tmp_path):
    chiave = _pronto(store, tmp_path)
    assert pubblica(ReteCaduta(), store, CFG, ORA, sleep=NIENTE) == 0
    assert store.kv_leggi(f"in_corso:{chiave}") == "imp"          # forse è uscito: non si ripubblica
    store.kv_scrivi(f"in_corso:{chiave}", "")
    api = FintoTelegram(errore_al=0)                               # Telegram risponde di no
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 0
    assert not store.kv_leggi(f"in_corso:{chiave}")
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 1       # al giro dopo si riprova


def test_segreti_con_bom_e_utf16(tmp_path):
    p = tmp_path / "segreti.env"
    p.write_bytes("﻿TELEGRAM_TOKEN=abc:DEF\n".encode("utf-8"))
    assert carica_segreti(p) == {"TELEGRAM_TOKEN": "abc:DEF"}
    p.write_bytes('TELEGRAM_TOKEN="abc:DEF"\r\n'.encode("utf-16"))          # PowerShell 5: echo … > file
    assert carica_segreti(p) == {"TELEGRAM_TOKEN": "abc:DEF"}


def test_testo_controllo_dice_cosa_controllare():
    t = telegram.testo_controllo(_da_controllare(), ["lotti o scadenze da verificare"], True)
    assert "Cosa controllare: lotti o scadenze da verificare" in t and "Perché" not in t


def test_controllo_non_rimandato_con_modelli_nuovi(store, tmp_path, monkeypatch):
    import allerta.generazione
    e = _da_controllare()
    store.salva_controllo(e.chiave, impronta_dati(e), "scartato", 101)
    monkeypatch.setattr(allerta.generazione, "VERSIONE_MODELLI", "modelli-nuovi")
    api = FintoTelegram()
    assert invia_controlli(api, store, CFG, [e], tmp_path, {}, ORA, sleep=NIENTE) == 0


def test_motivi_vecchi_del_registro_non_tolgono_la_conferma(store, tmp_path):
    # il registro ha ancora i motivi con il nome vecchio del prodotto: sono motivi dei dati, non della generazione
    e = _da_controllare()
    registro = {e.chiave: {"stato": "da_controllare", "motivi": ["NOME VECCHIO¿: lotti o scadenze da verificare"]}}
    api = FintoTelegram()
    assert invia_controlli(api, store, CFG, [e], tmp_path, registro, ORA, sleep=NIENTE) == 1
    (msg,) = api.tipo("msg")
    assert [t for t, _ in msg[3]] == ["Conferma", "Scarta"]


def test_controllo_mostra_l_intervallo_di_scadenza():
    from esempi import prodotto
    p = prodotto(scadenze=("2026-10-26", "2026-11-11"))
    p.richiamo["scadenze"][0]["intervallo"], p.richiamo["scadenze"][1]["intervallo"] = "dal", "al"
    t = telegram.testo_controllo(_da_controllare(ep(p)), ["lotti o scadenze da verificare"], True)
    assert "scadenza dal 26/10/2026 al 11/11/2026" in t
