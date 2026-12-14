import json
import logging
import time

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

log = logging.getLogger(__name__)

BASE = "https://www.salute.gov.it"
PAGINA_ELENCO = BASE + "/new/it/avvisi/avvisi-e-richiami-di-prodotti-alimentari/"
URL_ARCHIVIO = BASE + "/new/page-data/it/avvisi/avvisi-e-richiami-di-prodotti-alimentari/page-data.json"
# Dal 4/12/2026 il sito è dietro l'anti-bot Gcore: il Chromium senza finestra si presenta come "HeadlessChrome" e
# riceve 500; con l'identità di un Chrome normale passa (dal cloud dopo una pagina di verifica di qualche secondo).
UA_CHROME = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/131.0.0.0 Safari/537.36")
TITOLO_VERIFICA = "Gcore"
ATTESA_VERIFICA_MS = 60_000


class FonteNonDisponibile(Exception):
    """Sito irraggiungibile o bloccato dall'anti-bot."""


class FormatoCambiato(Exception):
    """Il JSON è arrivato ma la sua struttura non è quella attesa."""


def decodifica_archivio(body: bytes) -> list[dict]:
    if body.lstrip()[:1] == b"<":
        raise FonteNonDisponibile("ricevuta una pagina HTML al posto del JSON (anti-bot?)")
    try:
        return json.loads(body)["result"]["data"]["extSicurezzaAlimentare"]["nodes"]
    except (ValueError, KeyError, TypeError) as e:
        raise FormatoCambiato(f"struttura dell'archivio inattesa: {e!r}") from e


def controlla_pdf(body: bytes) -> bytes:
    if body[:4] != b"%PDF":
        raise FonteNonDisponibile("il file scaricato non è un PDF (anti-bot?)")
    return body


def _supera_verifica(page, attesa_ms: int = ATTESA_VERIFICA_MS, passo_ms: int = 1000) -> None:
    """Pagina di verifica di Gcore: il suo script lascia un cookie e ricarica la pagina vera. Si aspetta che il
    titolo cambi (durante il ricaricamento il titolo non si legge: si riprova al passo dopo)."""
    for _ in range(attesa_ms // passo_ms):
        try:
            if TITOLO_VERIFICA not in page.title():
                return
        except PlaywrightError:
            pass
        page.wait_for_timeout(passo_ms)
    raise FonteNonDisponibile(f"verifica anti-bot non superata in {attesa_ms // 1000} s")


class Ministero:
    """Sessione browser sul sito del Ministero. Uso: `with Ministero() as m: m.archivio()`."""

    def __init__(self, tentativi: int = 3, attesa_s: float = 5.0):
        self.tentativi, self.attesa_s = tentativi, attesa_s

    def __enter__(self):
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=True)
            self._ctx = self._browser.new_context(locale="it-IT", user_agent=UA_CHROME)
            page = self._ctx.new_page()
            r = page.goto(PAGINA_ELENCO, wait_until="networkidle", timeout=90_000)
            _supera_verifica(page)
        except Exception as e:
            self.__exit__(None, None, None)
            raise FonteNonDisponibile(f"pagina elenco non raggiungibile: {e}") from e
        if r is None or r.status >= 400:
            self.__exit__(None, None, None)
            raise FonteNonDisponibile(f"pagina elenco: stato {r.status if r else 'nessuna risposta'}")
        page.close()
        return self

    def __exit__(self, *exc):
        for chiudi in (getattr(self, "_ctx", None), getattr(self, "_browser", None)):
            if chiudi:
                chiudi.close()
        if getattr(self, "_pw", None):
            self._pw.stop()

    def _get(self, url: str) -> bytes:
        ultimo = None
        for i in range(self.tentativi):
            try:
                resp = self._ctx.request.get(url, timeout=90_000)
                if resp.ok:
                    return resp.body()
                ultimo = f"stato {resp.status}"
            except PlaywrightError as e:
                ultimo = f"errore di rete: {e}"
            log.warning("GET %s → %s (tentativo %d)", url, ultimo, i + 1)
            if i < self.tentativi - 1:
                time.sleep(self.attesa_s * 2 ** i)
        raise FonteNonDisponibile(f"{url}: {ultimo}")

    def archivio(self) -> list[dict]:
        return decodifica_archivio(self._get(URL_ARCHIVIO))

    def pdf(self, url_path: str) -> bytes:
        return controlla_pdf(self._get(BASE + "/new" + url_path))
