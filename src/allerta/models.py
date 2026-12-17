from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from enum import Enum


class Stato(str, Enum):
    VERIFICATO = "verificato"        # letto visivamente E ritrovato identico nel PDF
    DA_VERIFICARE = "da_verificare"  # letto solo visivamente (es. scansione)
    CONFLITTO = "conflitto"          # il PDF ha testo ma il valore letto non c'è
    MANCANTE = "mancante"


@dataclass(frozen=True)
class ArchiveEntry:
    id: str
    slug: str
    titolo: str
    marca: str
    data_pubblicazione: date
    motivo_categoria: str
    pdf_urls: tuple[str, ...]
    percorso: str = ""  # alias della pagina senza la / finale, es. "/it/avvisi/..."; "" nelle righe vecchie

    @property
    def is_revoca(self) -> bool:
        return "revoca" in self.motivo_categoria.lower()  # anche "Altro motivo di revoca"

    @property
    def url_pagina(self) -> str:
        return "https://www.salute.gov.it/new" + self.percorso if self.percorso else ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["data_pubblicazione"] = self.data_pubblicazione.isoformat()
        d["pdf_urls"] = list(self.pdf_urls)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> ArchiveEntry:
        return cls(id=d["id"], slug=d["slug"], titolo=d["titolo"], marca=d["marca"],
                   data_pubblicazione=date.fromisoformat(d["data_pubblicazione"]),
                   motivo_categoria=d["motivo_categoria"], pdf_urls=tuple(d["pdf_urls"]),
                   percorso=d.get("percorso", ""))


@dataclass(frozen=True)
class PdfContent:
    kind: str                       # "form" | "text" | "image" | "misto"
    form_values: tuple[str, ...]    # valori compilati del modulo (i nomi dei campi NON sono affidabili)
    text: str
    pagine_jpg: tuple[bytes, ...]
    pagine_totali: int = 0          # 0 = sconosciuto (si assume = pagine lette)


@dataclass(frozen=True)
class VisionFields:
    tipo_avviso: str
    marchio: str | None
    denominazione: str | None
    lotti: tuple[str, ...]
    scadenze: tuple[str, ...]
    peso_volume: str | None
    produttore: str | None
    sede_stabilimento: str | None
    motivo: str | None
    avvertenze: str | None
    data_modulo: str | None
    codice_stabilimento: str | None = None


@dataclass(frozen=True)
class Campo:
    valore: str | None
    stato: Stato
    nota: str | None = None   # es. anno dedotto per una scadenza stampata senza anno
    intervallo: str | None = None  # "dal" / "al": le due date sono gli estremi di un intervallo (tutte quelle in mezzo)


@dataclass
class Richiamo:
    archive_ids: tuple[str, ...]
    marca: str
    prodotto: str
    data_pubblicazione: date
    motivo_categoria: str
    tipo_avviso: str
    pdf_kind: str
    lotti: list[Campo]
    scadenze: list[Campo]
    peso_volume: Campo
    produttore: Campo
    sede_stabilimento: Campo
    motivo: Campo
    avvertenze: Campo
    note: list[str] = field(default_factory=list)
    incompleto: bool = False        # manca un pezzo (PDF, lettura, pagine): mai "pronto"
    da_rileggere: bool = False      # manca il PDF o la lettura è fallita: il giro ritenta (non per RASFF o pagine)
    denominazione: Campo | None = None  # "Denominazione di vendita" del modulo (il titolo del sito può essere sbagliato)
    marchio: Campo | None = None        # "Marchio del prodotto" del modulo (il sito a volte ci aggiunge l'indirizzo)

    @property
    def chiave(self) -> str:
        return "|".join(sorted(self.archive_ids))

    @property
    def pronto(self) -> bool:
        critici = self.lotti + self.scadenze
        return (not self.incompleto) and bool(self.lotti) and bool(self.scadenze) and all(c.stato is Stato.VERIFICATO for c in critici)

    def to_dict(self) -> dict:
        def campo(c: Campo) -> dict:
            d = {"valore": c.valore, "stato": c.stato.value}
            if c.nota:
                d["nota"] = c.nota
            if c.intervallo:
                d["intervallo"] = c.intervallo
            return d
        return {
            "archive_ids": list(self.archive_ids), "marca": self.marca, "prodotto": self.prodotto,
            "data_pubblicazione": self.data_pubblicazione.isoformat(), "motivo_categoria": self.motivo_categoria,
            "tipo_avviso": self.tipo_avviso, "pdf_kind": self.pdf_kind,
            "lotti": [campo(c) for c in self.lotti], "scadenze": [campo(c) for c in self.scadenze],
            "peso_volume": campo(self.peso_volume), "produttore": campo(self.produttore),
            "sede_stabilimento": campo(self.sede_stabilimento), "motivo": campo(self.motivo),
            "avvertenze": campo(self.avvertenze), "note": list(self.note), "incompleto": self.incompleto, "pronto": self.pronto,
            "da_rileggere": self.da_rileggere,
            **({"denominazione": campo(self.denominazione)} if self.denominazione else {}),
            **({"marchio": campo(self.marchio)} if self.marchio else {}),
        }
