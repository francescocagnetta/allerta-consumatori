"""Post del canale in HTML e aggiornamento dei testi già pubblicati."""
from datetime import datetime, timezone

import pytest

from allerta.configurazione import Config
from allerta.store import Store
from allerta.telegram import aggiorna_didascalie, pubblica
from allerta.telegram_api import ErroreTelegram
from finto_telegram import FintoTelegram

ORA = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)
CFG = Config(chat_utente=42, pausa_secondi=0)
NIENTE = lambda s: None  # noqa: E731


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "a.db") as s:
        yield s


def _pronto(store, tmp_path, nome, testo, impronta="imp"):
    d = tmp_path / nome
    d.mkdir(exist_ok=True)
    for n in ("card_1_avviso.png", "card_2_approfondimento.png"):
        (d / n).write_bytes(b"png")
    (d / "didascalia_telegram.txt").write_text(testo, encoding="utf-8")
    store.salva_contenuto(nome, impronta, "pronto", [], d.as_posix())


def test_pubblica_in_html(store, tmp_path):
    _pronto(store, tmp_path, "2026-10-13_bialetti_chimico", "<b>RICHIAMO</b>")
    api = FintoTelegram()
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 1
    assert api.formati == ["HTML"]


def test_aggiorna_i_testi_gia_pubblicati(store, tmp_path):
    _pronto(store, tmp_path, "2026-10-13_bialetti_chimico", "<b>NUOVO</b>", impronta="nuova")
    _pronto(store, tmp_path, "2026-10-12_coop_allergeni", "<b>UGUALE</b>")
    store.salva_pubblicazione("2026-10-13_bialetti_chimico", "vecchia", "@allertaconsumatori", [24, 25])
    store.salva_pubblicazione("2026-10-12_coop_allergeni", "imp", "@allertaconsumatori", [20, 21])
    api = FintoTelegram()
    assert aggiorna_didascalie(api, store, CFG, sleep=NIENTE) == 1
    assert api.tipo("didascalia") == [("didascalia", "@allertaconsumatori", 24, "<b>NUOVO</b>")]
    assert store.pubblicazione("2026-10-13_bialetti_chimico")["impronta"] == "nuova"
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 0 and not api.tipo("msg")   # niente avviso "cambiato"


def test_aggiorna_salta_invii_interrotti_e_continua_dopo_un_errore(store, tmp_path):
    for nome in ("2026-10-01_a_x", "2026-10-02_b_x", "2026-10-03_c_x"):
        _pronto(store, tmp_path, nome, nome, impronta="n")
    store.salva_pubblicazione("2026-10-01_a_x", "v", "@allertaconsumatori", [])        # interrotto: nessun id
    store.salva_pubblicazione("2026-10-02_b_x", "v", "@allertaconsumatori", [8])
    store.salva_pubblicazione("2026-10-03_c_x", "v", "@allertaconsumatori", [9])

    class Rotto(FintoTelegram):
        def edit_message_caption(self, chat, messaggio_id, testo):
            if messaggio_id == 8:
                raise ErroreTelegram("editMessageCaption", "Bad Request: message to edit not found")
            super().edit_message_caption(chat, messaggio_id, testo)
    api = Rotto()
    assert aggiorna_didascalie(api, store, CFG, sleep=NIENTE) == 1
    assert [c[2] for c in api.tipo("didascalia")] == [9]
    assert store.pubblicazione("2026-10-02_b_x")["impronta"] == "v"          # si riprova la volta dopo
