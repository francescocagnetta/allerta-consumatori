"""Client minimo della Bot API di Telegram, solo con la libreria standard.
La chiave del bot sta nell'URL: non deve mai comparire in un errore, in un log o in una stampa."""
import json
import mimetypes
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = "https://api.telegram.org"
ATTESA_MAX = 30


class ErroreTelegram(Exception):
    def __init__(self, metodo: str, descrizione: str, attendi: float | None = None, incerto: bool = False):
        super().__init__(f"Telegram {metodo}: {descrizione}")
        self.metodo, self.descrizione, self.attendi = metodo, descrizione, attendi
        self.incerto = incerto            # nessuna risposta (rete, timeout): la richiesta potrebbe essere arrivata


def multipart(campi: dict[str, str], file: dict[str, Path]) -> tuple[bytes, str]:
    confine = uuid.uuid4().hex
    parti = []
    for nome, valore in campi.items():
        parti.append(f'--{confine}\r\nContent-Disposition: form-data; name="{nome}"\r\n\r\n{valore}\r\n'.encode())
    for nome, percorso in file.items():
        tipo = mimetypes.guess_type(percorso.name)[0] or "application/octet-stream"
        parti.append(f'--{confine}\r\nContent-Disposition: form-data; name="{nome}"; filename="{percorso.name}"\r\n'
                     f"Content-Type: {tipo}\r\n\r\n".encode() + Path(percorso).read_bytes() + b"\r\n")
    parti.append(f"--{confine}--\r\n".encode())
    return b"".join(parti), f"multipart/form-data; boundary={confine}"


def _urllib(url: str, body: bytes, content_type: str) -> dict:
    req = urllib.request.Request(url, data=body, headers={"Content-Type": content_type}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:          # Telegram risponde con un JSON anche negli errori
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            raise e from None


class TelegramAPI:
    def __init__(self, token: str, trasporto=None, sleep=time.sleep):
        self._token, self._trasporto, self._sleep = token, trasporto or _urllib, sleep

    def _pulito(self, testo: str) -> str:
        return str(testo).replace(self._token, "***")

    def _chiama(self, metodo: str, campi: dict, file: dict[str, Path] | None = None):
        url = f"{BASE}/bot{self._token}/{metodo}"
        body, ct = multipart({k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                              for k, v in campi.items() if v is not None}, file or {})
        for tentativo in (1, 2):
            try:
                r = self._trasporto(url, body, ct)
            except Exception as e:                # rete, timeout, HTTP senza JSON: mai l'URL nel messaggio
                codice = getattr(e, "code", "")
                raise ErroreTelegram(metodo, self._pulito(f"{type(e).__name__} {codice}".strip()), incerto=True) from None
            if r.get("ok"):
                return r.get("result")
            attendi = (r.get("parameters") or {}).get("retry_after")
            if r.get("error_code") == 429 and attendi is not None and tentativo == 1:
                self._sleep(min(float(attendi), ATTESA_MAX))
                continue
            raise ErroreTelegram(metodo, self._pulito(r.get("description", "errore sconosciuto")), attendi)

    @staticmethod
    def _tastiera(pulsanti):
        return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in pulsanti]]} if pulsanti else None

    def get_updates(self, offset: int | None, attesa: int = 0) -> list[dict]:
        """attesa > 0: long polling, Telegram tiene aperta la richiesta finché arriva qualcosa (al massimo attesa s)."""
        return self._chiama("getUpdates", {"offset": str(offset) if offset is not None else None, "timeout": str(attesa),
                                           "allowed_updates": ["message", "callback_query"]}) or []

    def send_photo(self, chat, foto: Path, didascalia: str | None, silenzioso: bool, pulsanti=None,
                   formato: str | None = None) -> int:
        r = self._chiama("sendPhoto", {"chat_id": str(chat), "photo": "attach://f0", "caption": didascalia,
                                       "parse_mode": formato,
                                       "disable_notification": "true" if silenzioso else "false",
                                       "reply_markup": self._tastiera(pulsanti)}, {"f0": foto})
        return r["message_id"]

    def send_media_group(self, chat, foto: list[Path], didascalia: str | None, silenzioso: bool,
                         formato: str | None = None) -> list[int]:
        media = [{"type": "photo", "media": f"attach://f{i}"} for i in range(len(foto))]
        if didascalia:
            media[0]["caption"] = didascalia
            if formato:
                media[0]["parse_mode"] = formato
        r = self._chiama("sendMediaGroup", {"chat_id": str(chat), "media": media,
                                            "disable_notification": "true" if silenzioso else "false"},
                         {f"f{i}": p for i, p in enumerate(foto)})
        return [m["message_id"] for m in r]

    def send_message(self, chat, testo: str, pulsanti: list[tuple[str, str]] | None = None, silenzioso=False) -> int:
        r = self._chiama("sendMessage", {"chat_id": str(chat), "text": testo,
                                         "disable_notification": "true" if silenzioso else "false",
                                         "reply_markup": self._tastiera(pulsanti)})
        return r["message_id"]

    def edit_message_text(self, chat, messaggio_id: int, testo: str, pulsanti: list[tuple[str, str]] | None = None) -> None:
        """Senza pulsanti il messaggio li perde."""
        self._chiama("editMessageText", {"chat_id": str(chat), "message_id": str(messaggio_id), "text": testo,
                                         "reply_markup": self._tastiera(pulsanti)})

    def delete_message(self, chat, messaggio_id: int) -> None:
        self._chiama("deleteMessage", {"chat_id": str(chat), "message_id": str(messaggio_id)})

    def edit_message_caption(self, chat, messaggio_id: int, didascalia: str) -> None:
        self._chiama("editMessageCaption", {"chat_id": str(chat), "message_id": str(messaggio_id),
                                            "caption": didascalia, "parse_mode": "HTML"})

    def answer_callback_query(self, callback_id: str, testo: str) -> None:
        self._chiama("answerCallbackQuery", {"callback_query_id": callback_id, "text": testo})
