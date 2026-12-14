import email.message
import io
import json
import os
import urllib.error
from datetime import date
from pathlib import Path

import pytest

from allerta import azure_ai as mod
from allerta.azure_ai import API_VERSION, EstrattoreAzure
from allerta.models import ArchiveEntry, PdfContent
from allerta.vision import ISTRUZIONI, EstrazioneFallita

ENDPOINT = "https://ais.example/"
ENTRY = ArchiveEntry(id="a", slug="caffe", titolo="T", marca="M", data_pubblicazione=date(2026, 10, 13),
                     motivo_categoria="c", pdf_urls=("/x.pdf",))
PDF = PdfContent(kind="text", form_values=(), text="", pagine_jpg=(b"\xff\xd8a", b"\xff\xd8b"))
LETTURA = {"tipo_avviso": "richiamo", "marchio": "Moka Prova", "denominazione": "Moka", "lotti": ["LX7 QT204Z"],
           "scadenze": ["29-05-2027"], "peso_volume": "", "produttore": "", "sede_stabilimento": "",
           "motivo": "", "avvertenze": "", "data_modulo": "", "codice_stabilimento": ""}


class Credenziale:
    def __init__(self):
        self.chiamate = []

    def get_token(self, *scopes):
        self.chiamate.append(scopes)
        return type("Token", (), {"token": "tok"})()


def _risposta(contenuto: str = json.dumps(LETTURA), uso=(1950, 476)):
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": contenuto}}],
                                  "usage": {"prompt_tokens": uso[0], "completion_tokens": uso[1]}}).encode())


def _errore(codice: int, retry_after: str | None = None):
    h = email.message.Message()
    if retry_after is not None:
        h["Retry-After"] = retry_after
    return urllib.error.HTTPError("u", codice, "x", h, io.BytesIO(b'{"error": {"message": "troppe richieste"}}'))


def _lettore(monkeypatch, risposte, **kw):
    inviati, pause = [], []
    coda = list(risposte)

    def finto_urlopen(req, timeout):
        inviati.append(req)
        r = coda.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(mod.urllib.request, "urlopen", finto_urlopen)
    cred = Credenziale()
    return EstrattoreAzure(ENDPOINT, "gpt-4.1-mini", credenziale=cred, sleep=pause.append, **kw), inviati, pause, cred


def test_richiesta_e_risposta(monkeypatch):
    az, inviati, _, cred = _lettore(monkeypatch, [_risposta()])
    v = az(ENTRY, PDF)
    assert v.lotti == ("LX7 QT204Z",)
    (req,) = inviati
    assert req.full_url == f"{ENDPOINT}openai/deployments/gpt-4.1-mini/chat/completions?api-version={API_VERSION}"
    assert API_VERSION == "2024-10-21"
    assert req.get_header("Authorization") == "Bearer tok"
    assert cred.chiamate == [("https://cognitiveservices.azure.com/.default",)]
    b = json.loads(req.data)
    assert b["temperature"] == 0
    js = b["response_format"]["json_schema"]
    assert b["response_format"]["type"] == "json_schema" and js["strict"] is True
    assert "codice_stabilimento" in js["schema"]["required"]
    testo, *immagini = b["messages"][0]["content"]
    assert testo == {"type": "text", "text": ISTRUZIONI}
    assert len(immagini) == 2
    assert all(i["image_url"]["url"].startswith("data:image/jpeg;base64,") and i["image_url"]["detail"] == "high"
               for i in immagini)
    assert az.token_usati == {"prompt": 1950, "completion": 476}


def test_429_ritenta_e_poi_riesce(monkeypatch):
    az, inviati, pause, _ = _lettore(monkeypatch, [_errore(429, "0"), _risposta()])
    assert az(ENTRY, PDF).lotti == ("LX7 QT204Z",)
    assert len(inviati) == 2 and pause == [0.0]


def test_errore_http_definitivo(monkeypatch):
    az, _, _, _ = _lettore(monkeypatch, [_errore(400)])
    with pytest.raises(EstrazioneFallita, match="HTTP 400"):
        az(ENTRY, PDF)


def test_risposta_inutilizzabile(monkeypatch):
    az, _, _, _ = _lettore(monkeypatch, [_risposta("non è json")])
    with pytest.raises(EstrazioneFallita):
        az(ENTRY, PDF)


def test_token_chiesto_a_ogni_richiesta(monkeypatch):
    az, _, _, cred = _lettore(monkeypatch, [_risposta(), _risposta()])
    az(ENTRY, PDF)
    az(ENTRY, PDF)
    assert len(cred.chiamate) == 2


def test_429_esauriti_lettura_da_rileggere(monkeypatch, tmp_path):
    """Molti avvisi in un giro contro il tetto di token al minuto: dopo i tentativi la lettura resta da rifare."""
    from allerta.pipeline import estrai_gruppo
    fixture = Path(__file__).parent / "fixtures" / "pdf" / "modulo_testo.pdf"
    (tmp_path / "caffe.pdf").write_bytes(fixture.read_bytes())
    az, inviati, pause, _ = _lettore(monkeypatch, [_errore(429, "1") for _ in range(4)])
    r = estrai_gruppo([ENTRY], tmp_path, az)
    assert r.da_rileggere is True and not r.pronto
    assert len(inviati) == 4 and pause == [1.0, 1.0, 1.0]


@pytest.mark.live
def test_live_lettura_azure():
    endpoint = os.environ.get("ALLERTA_AI_ENDPOINT")
    if not endpoint:
        pytest.skip("ALLERTA_AI_ENDPOINT non impostata")
    from allerta.pdf_reader import leggi_pdf
    pdf = leggi_pdf((Path(__file__).parent / "fixtures" / "pdf" / "modulo_testo.pdf").read_bytes())
    v = EstrattoreAzure(endpoint, os.environ.get("ALLERTA_AI_DEPLOYMENT", "gpt-4.1-mini"))(ENTRY, pdf)
    assert v.tipo_avviso == "richiamo" and v.lotti


def test_istruzioni_senza_nomi_nei_lotti():
    """Perfetto Moka (prova del 24/11/2026): gpt-4.1-mini scriveva "Perfetto Moka nocciola: LX7 QT206B". La regola vale
    nelle istruzioni. La prima versione ("solo il codice") faceva togliere la "L" di "L   VS157" (golden, Coop filetti
    di alici): i prefissi restano."""
    riga = ('- In "lotti" e "scadenze" non scrivere il nome del prodotto: copia lotto e data come sono scritti, '
            'lettere e prefissi\n  compresi (es. "L 123" resta "L 123").')
    assert riga in ISTRUZIONI
