import json
import pytest
from allerta.fetcher import FonteNonDisponibile, FormatoCambiato, Ministero, controlla_pdf, decodifica_archivio

PAGINA_ANTIBOT = b"<!doctype html><head><title>Gcore</title></head>"


def test_archivio_valido():
    body = json.dumps({"result": {"data": {"extSicurezzaAlimentare": {"nodes": [{"id": "a"}]}}}}).encode()
    assert decodifica_archivio(body) == [{"id": "a"}]


def test_archivio_html_rifiutato():
    with pytest.raises(FonteNonDisponibile):
        decodifica_archivio(PAGINA_ANTIBOT)


def test_archivio_struttura_cambiata():
    with pytest.raises(FormatoCambiato):
        decodifica_archivio(json.dumps({"result": {"data": {}}}).encode())


def test_pdf_html_rifiutato():
    with pytest.raises(FonteNonDisponibile):
        controlla_pdf(PAGINA_ANTIBOT)
    assert controlla_pdf(b"%PDF-1.7 ...") == b"%PDF-1.7 ..."


@pytest.mark.live
def test_live_archivio_e_pdf():
    from allerta.archive import parse_nodes
    with Ministero() as m:
        entries = parse_nodes(m.archivio())
        assert len(entries) > 3000
        recente = max((e for e in entries if e.pdf_urls), key=lambda e: e.data_pubblicazione)
        assert m.pdf(recente.pdf_urls[0])[:4] == b"%PDF"


class _Risposta:
    def __init__(self, ok):
        self.ok, self.status = ok, 200 if ok else 503

    def body(self):
        return b"%PDF-1.7"


def _ministero_finto(risposte):
    from types import SimpleNamespace
    m = Ministero(tentativi=3, attesa_s=1)
    seq = iter(risposte)

    def get(url, timeout):
        r = next(seq)
        if isinstance(r, Exception):
            raise r
        return r
    m._ctx = SimpleNamespace(request=SimpleNamespace(get=get))
    return m


def test_nessuna_attesa_dopo_l_ultimo_tentativo(monkeypatch):
    from allerta import fetcher
    attese = []
    monkeypatch.setattr(fetcher.time, "sleep", attese.append)
    with pytest.raises(FonteNonDisponibile):
        _ministero_finto([_Risposta(False)] * 3)._get("u")
    assert attese == [1, 2]


def test_errori_di_rete_diventano_fonte_non_disponibile(monkeypatch):
    from allerta import fetcher
    monkeypatch.setattr(fetcher.time, "sleep", lambda s: None)
    with pytest.raises(FonteNonDisponibile):
        _ministero_finto([fetcher.PlaywrightError("net::ERR")] * 3)._get("u")
    assert _ministero_finto([fetcher.PlaywrightError("x"), _Risposta(True)])._get("u") == b"%PDF-1.7"


def test_avvio_fallito_chiude_playwright(monkeypatch):
    from types import SimpleNamespace
    from allerta import fetcher
    fermato = []

    def lancia(**_k):
        raise fetcher.PlaywrightError("chromium mancante")
    pw = SimpleNamespace(chromium=SimpleNamespace(launch=lancia), stop=lambda: fermato.append(True))
    monkeypatch.setattr(fetcher, "sync_playwright", lambda: SimpleNamespace(start=lambda: pw))
    with pytest.raises(FonteNonDisponibile):
        Ministero().__enter__()
    assert fermato == [True]


class _PaginaVerifica:
    """Pagina finta: il titolo resta quello di Gcore per `giri` letture, una lettura fallisce (ricaricamento)."""

    def __init__(self, giri):
        self.giri, self.letture, self.attese = giri, 0, 0

    def title(self):
        from allerta import fetcher
        self.letture += 1
        if self.letture == 2:
            raise fetcher.PlaywrightError("Execution context was destroyed")
        return "Gcore" if self.letture <= self.giri else "Ministero della Salute - Avvisi"

    def wait_for_timeout(self, ms):
        self.attese += 1


def test_verifica_anti_bot_superata_dopo_il_ricaricamento():
    from allerta.fetcher import _supera_verifica
    pagina = _PaginaVerifica(giri=3)
    _supera_verifica(pagina, attesa_ms=10_000)
    assert pagina.letture == 4 and pagina.attese == 3


def test_verifica_anti_bot_mai_superata():
    from allerta.fetcher import _supera_verifica
    with pytest.raises(FonteNonDisponibile, match="verifica anti-bot"):
        _supera_verifica(_PaginaVerifica(giri=10**6), attesa_ms=5_000)


def test_contesto_con_identita_di_chrome_normale(monkeypatch):
    from types import SimpleNamespace
    from allerta import fetcher
    visti = {}

    class Pagina:
        def goto(self, *a, **k):
            return SimpleNamespace(status=200)
        def title(self):
            return "Ministero della Salute"
        def close(self):
            pass

    def contesto(**k):
        visti.update(k)
        return SimpleNamespace(new_page=Pagina, close=lambda: None)
    browser = SimpleNamespace(new_context=contesto, close=lambda: None)
    pw = SimpleNamespace(chromium=SimpleNamespace(launch=lambda **k: browser), stop=lambda: None)
    monkeypatch.setattr(fetcher, "sync_playwright", lambda: SimpleNamespace(start=lambda: pw))
    with Ministero():
        pass
    assert "Headless" not in visti["user_agent"] and "Chrome/" in visti["user_agent"]
