from datetime import datetime, timedelta, timezone

import pytest

from allerta.configurazione import Config
from allerta.store import Store
from allerta.telegram import avvisi_funzionamento, immagini_album, pubblica, silenzioso
from esempi import ep
from finto_telegram import FintoTelegram

ORA = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)        # 14:00 a Roma
CFG = Config(chat_utente=42, pausa_secondi=0)
NIENTE = lambda s: None  # noqa: E731


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "a.db") as s:
        yield s


def _episodio_generato(store, uscite, chiave, impronta="imp", card2=True):
    d = uscite / chiave
    d.mkdir(parents=True)
    (d / "card_1_avviso.png").write_bytes(b"png")
    if card2:
        (d / "card_2_approfondimento.png").write_bytes(b"png")
    (d / "didascalia_telegram.txt").write_text(f"RICHIAMO {chiave}", encoding="utf-8")
    store.salva_contenuto(chiave, impronta, "pronto", [], d.as_posix())
    return d


def test_fascia_silenziosa():
    utc = lambda *a: datetime(*a, tzinfo=timezone.utc)  # noqa: E731
    assert silenzioso(utc(2026, 10, 20, 20, 30), CFG)        # 22:30 ora legale
    assert silenzioso(utc(2026, 10, 20, 4, 59), CFG)         # 06:59
    assert silenzioso(utc(2026, 10, 20, 22, 0), CFG)         # mezzanotte
    assert not silenzioso(utc(2026, 10, 20, 5, 0), CFG)      # 07:00
    assert not silenzioso(utc(2026, 10, 20, 19, 59), CFG)    # 21:59
    assert silenzioso(utc(2026, 12, 1, 21, 30), CFG)         # 22:30 ora solare
    assert not silenzioso(utc(2026, 12, 1, 6, 0), CFG)       # 07:00 ora solare


def test_immagini_album_ordine(tmp_path):
    for n in ["elenco_10.png", "card_2_approfondimento.png", "elenco_2.png", "card_1_avviso.png", "elenco_1.png",
              "post_completo.txt"]:
        (tmp_path / n).write_bytes(b"x")
    assert [p.name for p in immagini_album(tmp_path)] == ["card_1_avviso.png", "card_2_approfondimento.png",
                                                         "elenco_1.png", "elenco_2.png", "elenco_10.png"]


def test_pubblica_album_e_registra(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-10-13_bialetti_chimico")
    api = FintoTelegram()
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 1
    (album,) = api.tipo("album")
    assert album[1] == "@allertaconsumatori" and album[2] == ["card_1_avviso.png", "card_2_approfondimento.png"]
    assert album[3] == "RICHIAMO 2026-10-13_bialetti_chimico" and album[4] is False
    assert store.pubblicazione("2026-10-13_bialetti_chimico")["messaggi"] == [101, 102]


def test_una_sola_immagine_con_send_photo(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-10-13_bialetti_chimico", card2=False)
    api = FintoTelegram()
    pubblica(api, store, CFG, ORA, sleep=NIENTE)
    assert api.tipo("foto") and not api.tipo("album")


def test_pubblica_una_volta_sola(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-10-13_bialetti_chimico")
    pubblica(FintoTelegram(), store, CFG, ORA, sleep=NIENTE)
    api = FintoTelegram()
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 0 and not api.chiamate


def test_pubblica_in_ordine_di_data(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-10-13_b_chimico")
    _episodio_generato(store, tmp_path, "2026-10-02_a_fisico")
    api = FintoTelegram()
    pubblica(api, store, CFG, ORA, sleep=NIENTE)
    assert [a[3] for a in api.tipo("album")] == ["RICHIAMO 2026-10-02_a_fisico", "RICHIAMO 2026-10-13_b_chimico"]


def test_fuori_finestra_non_pubblicato(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-09-10_vecchio_chimico")      # prima del 24/09
    assert pubblica(FintoTelegram(), store, CFG, ORA, sleep=NIENTE) == 0


def test_429_attesa_e_rinvio(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-10-02_a_fisico")
    _episodio_generato(store, tmp_path, "2026-10-13_b_chimico")
    assert pubblica(FintoTelegram(errore_al=1), store, CFG, ORA, sleep=NIENTE) == 1
    assert store.pubblicazione("2026-10-02_a_fisico") and not store.pubblicazione("2026-10-13_b_chimico")
    assert pubblica(FintoTelegram(), store, CFG, ORA, sleep=NIENTE) == 1          # al giro dopo
    assert store.pubblicazione("2026-10-13_b_chimico")


def test_silenzioso_di_notte(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-10-13_bialetti_chimico")
    api = FintoTelegram()
    pubblica(api, store, CFG, datetime(2026, 10, 20, 21, 0, tzinfo=timezone.utc), sleep=NIENTE)   # 23:00 a Roma
    assert api.tipo("album")[0][4] is True


def test_cambiato_dopo_pubblicazione_avvisa_una_volta(store, tmp_path):
    _episodio_generato(store, tmp_path, "2026-10-13_bialetti_chimico", impronta="nuova")
    store.salva_pubblicazione("2026-10-13_bialetti_chimico", "vecchia", "@allertaconsumatori", [5])
    api = FintoTelegram()
    assert pubblica(api, store, CFG, ORA, sleep=NIENTE) == 0
    (msg,) = api.tipo("msg")
    assert msg[1] == 42 and "cambiato dopo la pubblicazione" in msg[2]
    api2 = FintoTelegram()
    pubblica(api2, store, CFG, ORA, sleep=NIENTE)
    assert not api2.chiamate


def test_avviso_giro_fallito_una_volta_al_giorno(store):
    api = FintoTelegram()
    assert avvisi_funzionamento(api, store, CFG, ORA, "prepara: errore", []) == 1
    assert avvisi_funzionamento(api, store, CFG, ORA + timedelta(hours=1), "prepara: errore", []) == 0
    assert avvisi_funzionamento(api, store, CFG, ORA + timedelta(hours=25), "prepara: errore", []) == 1
    assert "giro orario non è riuscito" in api.tipo("msg")[0][2]


def test_avviso_in_attesa_dopo_24_ore(store):
    e = ep()
    api = FintoTelegram()
    assert avvisi_funzionamento(api, store, CFG, ORA, None, [e]) == 0          # visto per la prima volta
    assert avvisi_funzionamento(api, store, CFG, ORA + timedelta(hours=25), None, [e]) == 1
    assert e.chiave in api.tipo("msg")[0][2]
