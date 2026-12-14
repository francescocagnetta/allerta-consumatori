import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

CATEGORIE = {"batterio", "virus", "micotossina", "tossina naturale", "contaminante chimico", "allergene",
             "corpo estraneo", "materiale a contatto", "qualità", "etichettatura"}
_TESTI = ["nome", "cos_e", "dove_si_trova", "effetti", "quando_rischio"]


class SchedaNonValida(Exception):
    pass


@dataclass(frozen=True)
class Fonte:
    titolo: str
    url: str


@dataclass(frozen=True)
class Scheda:
    id: str
    nome: str
    categoria: str
    sinonimi: tuple[str, ...]
    cos_e: str
    dove_si_trova: str
    effetti: str
    quando_rischio: str
    limite_legge: str | None
    fonti: tuple[Fonte, ...]
    verificata_il: date
    revisionata_da: str | None
    allergeni: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def revisionata(self) -> bool:
        return bool(self.revisionata_da)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["verificata_il"] = self.verificata_il.isoformat()
        d["sinonimi"] = list(self.sinonimi)
        d["fonti"] = [asdict(f) for f in self.fonti]
        d["allergeni"] = {k: list(v) for k, v in self.allergeni.items()}
        return d


def norm_testo(s: str) -> str:
    """Minuscolo, senza accenti, spazi compressi: la forma in cui si scrivono i `sinonimi`."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip().lower()


def punteggiatura(s: str) -> str:
    """Senza lo spazio prima di virgola, punto e simili: "IL PRODOTTO , CHE" è "IL PRODOTTO, CHE"."""
    return re.sub(r"\s+(?=[,.;:!?])", "", s or "")


def _regex(valori, campo: str) -> tuple[str, ...]:
    """Elenco di regex non vuote: una stringa sola verrebbe letta lettera per lettera, "" riconosce tutto."""
    if not isinstance(valori, list) or not all(isinstance(r, str) and r.strip() for r in valori):
        raise ValueError(f"{campo}: serve un elenco di regex non vuote")
    for r in valori:
        re.compile(r)
    return tuple(valori)


def _scheda(p: Path) -> Scheda:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d["id"] != p.stem:
            raise ValueError(f"id {d['id']!r} diverso dal nome del file")
        if d["categoria"] not in CATEGORIE:
            raise ValueError(f"categoria non ammessa: {d['categoria']!r}")
        for k in _TESTI:
            if not str(d[k]).strip():
                raise ValueError(f"campo vuoto: {k}")
        sinonimi = _regex(d["sinonimi"], "sinonimi")
        if not sinonimi:
            raise ValueError("nessun sinonimo")
        fonti = tuple(Fonte(f["titolo"], f["url"]) for f in d["fonti"])
        if not fonti or not all(f.url.startswith(("https://", "http://")) for f in fonti):
            raise ValueError("servono fonti con URL http(s)")
        allergeni = {k: _regex(v, f"allergeni.{k}") for k, v in (d.get("allergeni") or {}).items()}
        return Scheda(id=d["id"], nome=d["nome"], categoria=d["categoria"], sinonimi=sinonimi, cos_e=d["cos_e"],
                      dove_si_trova=d["dove_si_trova"], effetti=d["effetti"], quando_rischio=d["quando_rischio"],
                      limite_legge=d.get("limite_legge") or None, fonti=fonti,
                      verificata_il=date.fromisoformat(d["verificata_il"]),
                      revisionata_da=d.get("revisionata_da") or None, allergeni=allergeni)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError, re.error) as e:
        raise SchedaNonValida(f"{p.name}: {e!r}") from e


def carica_schede(cartella: Path) -> list[Scheda]:
    if not Path(cartella).is_dir():
        raise SchedaNonValida(f"cartella delle schede non trovata: {cartella}")
    return [_scheda(p) for p in sorted(Path(cartella).glob("*.json"))]


def riconosci(motivo: str | None, schede: list[Scheda]) -> tuple[list[Scheda], list[str]]:
    """Schede i cui sinonimi compaiono nel motivo. Gli allergeni si cercano solo se la scheda allergeni
    è stata riconosciuta (un "latte" nel motivo non basta a farne un problema di allergeni)."""
    testo = norm_testo(motivo or "")
    if not testo:
        return [], []
    # ogni scheda con la posizione della sua prima occorrenza: le schede escono nell'ordine del motivo
    prime = {}
    for s in schede:
        inizi = [m.start() for r in s.sinonimi if (m := re.search(r, testo))]
        if inizi:
            prime[s.id] = (min(inizi), s)
    trovate = [s for _, s in sorted(prime.values(), key=lambda x: x[0])]
    # gli allergeni si cercano solo attorno al problema descritto ("presenza allergene CROSTACEI"),
    # non nel nome del prodotto ("Mozzarella di latte", "senza lattosio")
    allergeni = []
    for s in trovate:
        contesto = " | ".join(_contesto(testo, m) for r in s.sinonimi for m in re.finditer(r, testo))
        allergeni += [nome for nome, sin in s.allergeni.items() if any(re.search(r, contesto) for r in sin)]
    return trovate, allergeni


def _contesto(testo: str, m: re.Match) -> str:
    """Il tratto riconosciuto più il seguito fino alla fine della frase (al massimo 60 caratteri)."""
    fine = re.search(r"[.;]", testo[m.end():m.end() + 60])
    return testo[m.start():m.end() + (fine.start() if fine else 60)]
