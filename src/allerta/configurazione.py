"""Configurazione non segreta (config/allerta.json) e segreti (config/segreti.env, escluso da git)."""
import codecs
import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path

SEGRETI_DA_AMBIENTE = ("TELEGRAM_TOKEN", "ALLERTA_DATASET_TOKEN")   # su Azure: segreti dei lavori di Container Apps


@dataclass
class Config:
    canale: str = "@allertaconsumatori"
    chat_utente: int | None = None          # salvata da "allerta telegram collega"
    silenzio_dalle: int = 22                # post silenziosi dalle 22 alle 7, ora di Roma
    silenzio_alle: int = 7
    pausa_secondi: float = 5.0
    ore_scarto: int = 24                    # controlli senza risposta: scarto automatico
    giorni_max: int = 30                    # mai pubblicare richiami più vecchi
    pubblica_dal: str = "2026-09-24"
    ai_endpoint: str | None = None          # es. https://ais-allerta-prod-weu-001.cognitiveservices.azure.com/
    ai_deployment: str = "gpt-4.1-mini"
    telegram: bool = True                   # False: il giro non parla con Telegram
    dataset: bool = False                   # True: il giro invia il dataset aperto al repository dei dati
    dataset_repo: str | None = None         # es. francescocagnetta/allerta-consumatori-dati


_SI_NO = {"on": True, "off": False}


def _da_ambiente(cfg: Config, ambiente: Mapping[str, str]) -> Config:
    """Le variabili dei lavori di Azure (nomi in inglese) vincono sul file."""
    if "ALLERTA_AI_ENDPOINT" in ambiente:
        cfg.ai_endpoint = ambiente["ALLERTA_AI_ENDPOINT"]
    if "ALLERTA_AI_DEPLOYMENT" in ambiente:
        cfg.ai_deployment = ambiente["ALLERTA_AI_DEPLOYMENT"]
    if "ALLERTA_TELEGRAM" in ambiente:
        if ambiente["ALLERTA_TELEGRAM"] not in _SI_NO:
            raise ValueError(f"ALLERTA_TELEGRAM deve essere on oppure off: {ambiente['ALLERTA_TELEGRAM']!r}")
        cfg.telegram = _SI_NO[ambiente["ALLERTA_TELEGRAM"]]
    if "ALLERTA_DATASET" in ambiente:
        if ambiente["ALLERTA_DATASET"] not in _SI_NO:
            raise ValueError(f"ALLERTA_DATASET deve essere on oppure off: {ambiente['ALLERTA_DATASET']!r}")
        cfg.dataset = _SI_NO[ambiente["ALLERTA_DATASET"]]
    if "ALLERTA_DATASET_REPO" in ambiente:
        cfg.dataset_repo = ambiente["ALLERTA_DATASET_REPO"]
    if "ALLERTA_TELEGRAM_ADMIN_CHAT" in ambiente:      # su Azure: segreto dei lavori; vince sul file
        try:
            cfg.chat_utente = int(ambiente["ALLERTA_TELEGRAM_ADMIN_CHAT"])
        except ValueError:
            raise ValueError("ALLERTA_TELEGRAM_ADMIN_CHAT deve essere un numero intero (anche negativo)") from None
    return cfg


def carica_config(percorso: Path, ambiente: Mapping[str, str] | None = None) -> Config:
    ambiente = os.environ if ambiente is None else ambiente
    try:
        dati = json.loads(Path(percorso).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _da_ambiente(Config(), ambiente)
    noti = {f.name for f in fields(Config)}
    return _da_ambiente(Config(**{k: v for k, v in dati.items() if k in noti}), ambiente)


def salva_config(cfg: Config, percorso: Path) -> None:
    Path(percorso).parent.mkdir(parents=True, exist_ok=True)
    Path(percorso).write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def carica_segreti(percorso: Path, ambiente: Mapping[str, str] | None = None) -> dict[str, str]:
    """Dal file; se il file non c'è (Azure), dalle variabili d'ambiente note."""
    try:
        grezzo = Path(percorso).read_bytes()
    except FileNotFoundError:
        ambiente = os.environ if ambiente is None else ambiente
        return {k: ambiente[k] for k in SEGRETI_DA_AMBIENTE if ambiente.get(k)}
    # Blocco note e PowerShell possono salvare con BOM o in UTF-16
    righe = grezzo.decode("utf-16" if grezzo[:2] in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE) else "utf-8-sig").splitlines()
    segreti = {}
    for r in righe:
        r = r.strip()
        if r and not r.startswith("#") and "=" in r:
            k, v = r.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            segreti[k.strip()] = v
    return segreti
