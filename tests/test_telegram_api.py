import json
import urllib.error

import pytest

from allerta.telegram_api import ErroreTelegram, TelegramAPI, multipart

TOKEN = "123:SEGRETO"


class Trasporto:
    def __init__(self, *risposte):
        self.risposte, self.chiamate = list(risposte), []

    def __call__(self, url, body, content_type):
        self.chiamate.append((url, body, content_type))
        r = self.risposte.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _campi(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


def test_multipart_contiene_campi_e_file(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"\x89PNGdati")
    body, ct = multipart({"chat_id": "@canale"}, {"f0": f})
    assert ct.startswith("multipart/form-data; boundary=")
    testo = _campi(body)
    assert 'name="chat_id"' in testo and "@canale" in testo and 'name="f0"; filename="a.png"' in testo
    assert b"\x89PNGdati" in body


def test_media_group_allega_e_didascalia_sulla_prima(tmp_path):
    foto = []
    for n in ("a", "b"):
        (tmp_path / f"{n}.png").write_bytes(b"x")
        foto.append(tmp_path / f"{n}.png")
    t = Trasporto({"ok": True, "result": [{"message_id": 5}, {"message_id": 6}]})
    ids = TelegramAPI(TOKEN, trasporto=t).send_media_group("@canale", foto, "Didascalia", silenzioso=True)
    assert ids == [5, 6]
    url, body, _ = t.chiamate[0]
    assert url.endswith("/sendMediaGroup")
    testo = _campi(body)
    media = json.loads(testo.split('name="media"\r\n\r\n')[1].split("\r\n--")[0])
    assert [m["media"] for m in media] == ["attach://f0", "attach://f1"]
    assert media[0]["caption"] == "Didascalia" and "caption" not in media[1]
    assert 'name="disable_notification"\r\n\r\ntrue' in testo


def test_didascalia_formattata_in_html(tmp_path):
    (tmp_path / "a.png").write_bytes(b"x")
    t = Trasporto({"ok": True, "result": [{"message_id": 5}, {"message_id": 6}]}, {"ok": True, "result": {"message_id": 7}})
    api = TelegramAPI(TOKEN, trasporto=t)
    api.send_media_group("@canale", [tmp_path / "a.png", tmp_path / "a.png"], "<b>R</b>", silenzioso=False, formato="HTML")
    media = json.loads(_campi(t.chiamate[0][1]).split('name="media"\r\n\r\n')[1].split("\r\n--")[0])
    assert media[0]["parse_mode"] == "HTML" and "parse_mode" not in media[1]
    api.send_photo("@canale", tmp_path / "a.png", "<b>R</b>", silenzioso=False, formato="HTML")
    assert 'name="parse_mode"\r\n\r\nHTML' in _campi(t.chiamate[1][1])


def test_modifica_didascalia():
    t = Trasporto({"ok": True, "result": {"message_id": 5}})
    TelegramAPI(TOKEN, trasporto=t).edit_message_caption("@canale", 5, "<b>Nuova</b>")
    url, body, _ = t.chiamate[0]
    testo = _campi(body)
    assert url.endswith("/editMessageCaption") and 'name="message_id"\r\n\r\n5' in testo
    assert 'name="caption"\r\n\r\n<b>Nuova</b>' in testo and 'name="parse_mode"\r\n\r\nHTML' in testo


def test_get_updates_long_polling():
    t = Trasporto({"ok": True, "result": []})
    TelegramAPI(TOKEN, trasporto=t).get_updates(5, attesa=50)
    assert 'name="timeout"\r\n\r\n50' in _campi(t.chiamate[0][1])


def test_pulsanti_inline():
    t = Trasporto({"ok": True, "result": {"message_id": 9}})
    mid = TelegramAPI(TOKEN, trasporto=t).send_message(42, "ciao", pulsanti=[("Conferma", "c:k"), ("Scarta", "s:k")])
    assert mid == 9
    testo = _campi(t.chiamate[0][1])
    tastiera = json.loads(testo.split('name="reply_markup"\r\n\r\n')[1].split("\r\n--")[0])
    assert tastiera == {"inline_keyboard": [[{"text": "Conferma", "callback_data": "c:k"},
                                             {"text": "Scarta", "callback_data": "s:k"}]]}


def test_errore_non_mostra_la_chiave():
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    t = Trasporto(urllib.error.HTTPError(url, 500, "boom", {}, None))
    with pytest.raises(ErroreTelegram) as e:
        TelegramAPI(TOKEN, trasporto=t).send_message(42, "ciao")
    assert "SEGRETO" not in str(e.value) and "SEGRETO" not in repr(e.value)
    t2 = Trasporto({"ok": False, "error_code": 400, "description": f"Bad Request: token {TOKEN} non valido"})
    with pytest.raises(ErroreTelegram) as e2:
        TelegramAPI(TOKEN, trasporto=t2).send_message(42, "ciao")
    assert "SEGRETO" not in str(e2.value)


def test_429_riprova_una_volta():
    troppi = {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 3}}
    attese = []
    t = Trasporto(troppi, {"ok": True, "result": {"message_id": 1}})
    assert TelegramAPI(TOKEN, trasporto=t, sleep=attese.append).send_message(42, "x") == 1
    assert attese == [3]
    t2 = Trasporto(troppi, troppi)
    with pytest.raises(ErroreTelegram) as e:
        TelegramAPI(TOKEN, trasporto=t2, sleep=attese.append).send_message(42, "x")
    assert e.value.attendi == 3
