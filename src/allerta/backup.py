"""Copia giornaliera dell'archivio (su Azure sta su una condivisione di rete: una copia al giorno, 14 giorni)."""
import sqlite3
from datetime import date
from pathlib import Path


def copia_giornaliera(db: Path, cartella: Path, oggi: date, tenere: int = 14) -> Path | None:
    """Copia coerente (API di backup di SQLite) in cartella/allerta-AAAA-MM-GG.db; None se l'archivio non c'è o la
    copia di oggi esiste già. Poi tiene solo le `tenere` copie più recenti."""
    copia = Path(cartella) / f"allerta-{oggi:%Y-%m-%d}.db"
    if not Path(db).exists() or copia.exists():
        return None
    copia.parent.mkdir(parents=True, exist_ok=True)
    sorgente, destinazione = sqlite3.connect(db), sqlite3.connect(copia)
    try:
        sorgente.backup(destinazione)
    finally:
        destinazione.close()
        sorgente.close()
    for vecchia in sorted(copia.parent.glob("allerta-????-??-??.db"))[:-tenere]:
        vecchia.unlink()
    return copia
