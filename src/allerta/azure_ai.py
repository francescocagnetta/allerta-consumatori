"""Lettura dei moduli con gpt-4.1-mini su Azure, pagata a consumo.
Istruzioni e schema in vision.py; accesso con Entra ID (identità gestita su
Azure, az login in locale), nessuna chiave. Prova del 24/11/2026: golden 89/89, ~10 s e ~0,2 centesimi a lettura."""
import base64
import http.client
import json
import time
import urllib.error
import urllib.request

from .models import ArchiveEntry, PdfContent, VisionFields
from .vision import ISTRUZIONI, SCHEMA, EstrazioneFallita, da_dict

API_VERSION = "2024-10-21"
AMBITO = "https://cognitiveservices.azure.com/.default"
# gli output strutturati "strict" vogliono tutte le chiavi obbligatorie: codice_stabilimento arriva "" se manca
SCHEMA_STRICT = {**SCHEMA, "required": list(SCHEMA["properties"])}
RIPROVABILI = (429, 500, 502, 503, 504)


class EstrattoreAzure:
    def __init__(self, endpoint: str, deployment: str, credenziale=None, timeout: float = 120, tentativi: int = 4,
                 sleep=time.sleep):
        self.url = (f"{endpoint.rstrip('/')}/openai/deployments/{deployment}/chat/completions"
                    f"?api-version={API_VERSION}")
        self._credenziale, self.timeout, self.tentativi, self._sleep = credenziale, timeout, tentativi, sleep
        self.token_usati = {"prompt": 0, "completion": 0}

    def _bearer(self) -> str:
        """Un token a ogni richiesta: la cache e il rinnovo sono dell'SDK (un giro può durare più del token)."""
        if self._credenziale is None:
            from azure.identity import DefaultAzureCredential
            self._credenziale = DefaultAzureCredential()
        return self._credenziale.get_token(AMBITO).token

    def _corpo(self, pdf: PdfContent) -> bytes:
        immagini = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(p).decode(),
                                                        "detail": "high"}} for p in pdf.pagine_jpg]
        return json.dumps({
            "temperature": 0,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "modulo_richiamo", "strict": True, "schema": SCHEMA_STRICT}},
            "messages": [{"role": "user", "content": [{"type": "text", "text": ISTRUZIONI}, *immagini]}],
        }).encode("utf-8")

    def __call__(self, entry: ArchiveEntry, pdf: PdfContent) -> VisionFields:
        corpo = self._corpo(pdf)
        for n in range(1, self.tentativi + 1):
            req = urllib.request.Request(self.url, data=corpo, headers={"Content-Type": "application/json",
                                                                         "Authorization": "Bearer " + self._bearer()})
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    risposta = json.load(r)
                break
            except urllib.error.HTTPError as e:
                testo = e.read().decode("utf-8", "replace")[:300]
                if e.code in RIPROVABILI and n < self.tentativi:
                    self._sleep(float(e.headers.get("Retry-After") or 10))
                    continue
                raise EstrazioneFallita(f"Azure ha rifiutato la richiesta (HTTP {e.code}): {testo}") from e
            except (OSError, http.client.HTTPException) as e:  # URLError, timeout, connessione interrotta
                if n < self.tentativi:
                    self._sleep(5.0)
                    continue
                raise EstrazioneFallita(f"Azure non raggiungibile: {e}") from e
            except json.JSONDecodeError as e:
                raise EstrazioneFallita(f"Azure ha risposto con un testo non JSON: {e}") from e
        uso = risposta.get("usage") or {}
        self.token_usati["prompt"] += uso.get("prompt_tokens", 0)
        self.token_usati["completion"] += uso.get("completion_tokens", 0)
        try:
            return da_dict(json.loads(risposta["choices"][0]["message"]["content"]))
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
            raise EstrazioneFallita(f"risposta di Azure inutilizzabile: {e!r}") from e
