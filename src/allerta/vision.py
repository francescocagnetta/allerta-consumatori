from .models import VisionFields

_CAMPI_TESTO = ["marchio", "denominazione", "peso_volume", "produttore",
                "sede_stabilimento", "motivo", "avvertenze", "data_modulo"]
_TIPI = ["richiamo", "ritiro", "altro"]

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["tipo_avviso", *_CAMPI_TESTO, "lotti", "scadenze"],
    "properties": {
        "tipo_avviso": {"type": "string", "enum": _TIPI},
        **{k: {"type": "string"} for k in _CAMPI_TESTO},
        "lotti": {"type": "array", "items": {"type": "string"}},
        "scadenze": {"type": "array", "items": {"type": "string"}},
        "codice_stabilimento": {"type": "string"},  # facoltativo: serve a scoprire lotti scambiati
    },
}

ISTRUZIONI = """Le immagini sono le pagine di un modulo ufficiale di richiamo di un prodotto alimentare (Italia).
Trascrivi i valori scritti nelle caselle accanto a ciascuna etichetta del modulo, come oggetto JSON con le chiavi:
tipo_avviso, marchio, denominazione, lotti, scadenze, peso_volume, produttore, sede_stabilimento, motivo, avvertenze,
data_modulo, codice_stabilimento.

Regole:
- Copia i valori ESATTAMENTE come sono scritti, carattere per carattere, senza correggere refusi o formati.
- Il lotto è il valore nella casella accanto all'etichetta "Lotto di produzione", anche se sembra un codice di stabilimento.
- "lotti": lista; ogni lotto distinto è una voce separata. Se la casella rimanda a un elenco nelle pagine seguenti, usa l'elenco.
- "scadenze": lista, come i lotti, dalla casella "Data di scadenza o termine minimo di conservazione".
  Un intervallo ("dal 26/10/26 al 11/11/26") è UNA sola voce, scritta con "dal" e "al": non dividerlo in due date.
- "marchio" = "Marchio del prodotto"; "denominazione" = "Denominazione di vendita"; "produttore" = "Nome del produttore";
  "sede_stabilimento" = "Sede dello stabilimento"; "peso_volume" = "Descrizione peso/volume unità di vendita";
  "motivo" = "Motivo del richiamo"; "avvertenze" = "Avvertenze"; "data_modulo" = "Data";
  "codice_stabilimento" = "Marchio di identificazione dello stabilimento/del produttore".
- "tipo_avviso": "richiamo" o "ritiro" secondo l'intestazione del modulo, "altro" se non è un modulo di richiamo.
- Casella vuota o illeggibile: stringa vuota (o lista vuota). Non dedurre e non completare nulla che non sia scritto.
- In "lotti" e "scadenze" non scrivere il nome del prodotto: copia lotto e data come sono scritti, lettere e prefissi
  compresi (es. "L 123" resta "L 123")."""


class EstrazioneFallita(Exception):
    """La lettura esiste ma non è utilizzabile."""


def _opzionale(s) -> str | None:
    s = str(s or "").strip()
    return s or None


def _lista(d: dict, k: str) -> tuple[str, ...]:
    if not isinstance(d[k], list) or not all(isinstance(x, str) for x in d[k]):
        raise EstrazioneFallita(f"'{k}' deve essere una lista di testi")
    return tuple(x.strip() for x in d[k] if x.strip())


def da_dict(d: dict) -> VisionFields:
    mancanti = set(SCHEMA["required"]) - set(d)
    if mancanti:
        raise EstrazioneFallita(f"campi mancanti nella lettura: {sorted(mancanti)}")
    if d["tipo_avviso"] not in _TIPI:
        raise EstrazioneFallita(f"tipo_avviso non ammesso: {d['tipo_avviso']!r}")
    return VisionFields(tipo_avviso=d["tipo_avviso"], lotti=_lista(d, "lotti"), scadenze=_lista(d, "scadenze"),
                        codice_stabilimento=_opzionale(d.get("codice_stabilimento")),
                        **{k: _opzionale(d[k]) for k in _CAMPI_TESTO})
