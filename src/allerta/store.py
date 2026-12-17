import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from .models import ArchiveEntry, Richiamo

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS avvisi (
    id TEXT PRIMARY KEY, data TEXT NOT NULL, json TEXT NOT NULL, visto_il TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS estrazioni (
    chiave TEXT PRIMARY KEY, ids TEXT NOT NULL, json TEXT NOT NULL, pronto INTEGER NOT NULL, creato_il TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS contenuti (
    chiave TEXT PRIMARY KEY, impronta TEXT NOT NULL, stato TEXT NOT NULL, motivi TEXT NOT NULL, cartella TEXT,
    video INTEGER NOT NULL, creato_il TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pubblicazioni (
    chiave TEXT PRIMARY KEY, impronta TEXT NOT NULL, canale TEXT NOT NULL, messaggi TEXT NOT NULL,
    pubblicato_il TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS controlli (
    chiave TEXT PRIMARY KEY, impronta TEXT NOT NULL, stato TEXT NOT NULL, messaggio_id INTEGER,
    inviato_il TEXT NOT NULL, deciso_il TEXT);
CREATE TABLE IF NOT EXISTS kv (chiave TEXT PRIMARY KEY, valore TEXT NOT NULL);
"""
_CONTENUTO = "SELECT chiave, impronta, stato, motivi, cartella, creato_il FROM contenuti"


def _ora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA_SQL)

    def close(self) -> None:
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def registra_avvisi(self, entries: list[ArchiveEntry]) -> list[ArchiveEntry]:
        nuovi = []
        with self.db:
            for e in entries:
                esiste = self.db.execute("SELECT 1 FROM avvisi WHERE id = ?", (e.id,)).fetchone()
                self.db.execute(
                    "INSERT INTO avvisi (id, data, json, visto_il) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET data = excluded.data, json = excluded.json",
                    (e.id, e.data_pubblicazione.isoformat(), json.dumps(e.to_dict(), ensure_ascii=False), _ora()))
                if not esiste:
                    nuovi.append(e)
        return nuovi

    def aggiorna_ritirati(self, ritirati: set[str], pubblicati: set[str]) -> None:
        """Ricorda gli id depubblicati dal Ministero (kv ritirato:<id>); un id di nuovo pubblicato torna normale."""
        with self.db:
            for id_ in ritirati:
                self.db.execute("INSERT OR REPLACE INTO kv (chiave, valore) VALUES (?, '1')", (f"ritirato:{id_}",))
            for id_ in self.ids_ritirati() & pubblicati - ritirati:    # solo i ritirati tornati pubblicati
                self.db.execute("DELETE FROM kv WHERE chiave = ?", (f"ritirato:{id_}",))

    def ids_ritirati(self) -> set[str]:
        return {r[0][len("ritirato:"):] for r in
                self.db.execute("SELECT chiave FROM kv WHERE chiave LIKE 'ritirato:%'")}

    def avvisi(self, dal: date | None = None) -> list[ArchiveEntry]:
        rows = self.db.execute("SELECT json FROM avvisi WHERE data >= ? ORDER BY data, id",
                               ((dal or date.min).isoformat(),)).fetchall()
        return [ArchiveEntry.from_dict(json.loads(r[0])) for r in rows]

    def salva_estrazione(self, r: Richiamo) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO estrazioni (chiave, ids, json, pronto, creato_il) VALUES (?, ?, ?, ?, ?)",
                (r.chiave, json.dumps(list(r.archive_ids)), json.dumps(r.to_dict(), ensure_ascii=False),
                 int(r.pronto), _ora()))

    def estrazione(self, chiave: str) -> dict | None:
        row = self.db.execute("SELECT json FROM estrazioni WHERE chiave = ?", (chiave,)).fetchone()
        return json.loads(row[0]) if row else None

    def estrazioni_salvate(self) -> list[dict]:
        righe = [json.loads(j) for (j,) in self.db.execute("SELECT json FROM estrazioni ORDER BY chiave")]
        return sorted(righe, key=lambda d: d["data_pubblicazione"])   # in ordine di pubblicazione

    def ids_pronti(self) -> set[str]:
        return {i for (ids,) in self.db.execute("SELECT ids FROM estrazioni WHERE pronto = 1") for i in json.loads(ids)}

    def ids_letti_completi(self) -> set[str]:
        """Avvisi letti (anche se da rivedere o incompleti per il PDF stesso: notifica RASFF, troppe pagine); restano
        fuori PDF mancanti e letture fallite, che si ritentano. Rileggere lo stesso PDF non cambia nulla, e una
        lettura appena diversa rimandava al bot un controllo già scartato (Formaggio SPADULA, 16-18/11/2026)."""
        return {i for (ids, j) in self.db.execute("SELECT ids, json FROM estrazioni")
                if not json.loads(j).get("da_rileggere") for i in json.loads(ids)}

    def ids_estratti(self) -> set[str]:
        return {i for (ids,) in self.db.execute("SELECT ids FROM estrazioni") for i in json.loads(ids)}

    def salva_contenuto(self, chiave: str, impronta: str, stato: str, motivi: list[str], cartella: str | None) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO contenuti (chiave, impronta, stato, motivi, cartella, video, creato_il) "
                "VALUES (?, ?, ?, ?, ?, 0, ?)",   # video: colonna tenuta per lo schema degli archivi esistenti
                (chiave, impronta, stato, json.dumps(list(motivi), ensure_ascii=False), cartella, _ora()))

    @staticmethod
    def _contenuto(riga) -> dict:
        chiave, impronta, stato, motivi, cartella, creato = riga
        return {"chiave": chiave, "impronta": impronta, "stato": stato, "motivi": json.loads(motivi),
                "cartella": cartella, "creato_il": creato}

    def contenuto(self, chiave: str) -> dict | None:
        riga = self.db.execute(f"{_CONTENUTO} WHERE chiave = ?", (chiave,)).fetchone()
        return self._contenuto(riga) if riga else None

    def contenuti(self) -> list[dict]:
        return [self._contenuto(r) for r in self.db.execute(f"{_CONTENUTO} ORDER BY chiave")]

    # ---------------- Telegram ----------------
    def salva_pubblicazione(self, chiave: str, impronta: str, canale: str, messaggi: list[int]) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO pubblicazioni (chiave, impronta, canale, messaggi, pubblicato_il) "
                            "VALUES (?, ?, ?, ?, ?)", (chiave, impronta, canale, json.dumps(messaggi), _ora()))

    def pubblicazione(self, chiave: str) -> dict | None:
        r = self.db.execute("SELECT chiave, impronta, canale, messaggi, pubblicato_il FROM pubblicazioni WHERE chiave = ?",
                            (chiave,)).fetchone()
        return {"chiave": r[0], "impronta": r[1], "canale": r[2], "messaggi": json.loads(r[3]),
                "pubblicato_il": r[4]} if r else None

    def salva_controllo(self, chiave: str, impronta: str, stato: str, messaggio_id: int | None) -> None:
        """Un controllo per episodio; un nuovo invio ("inviato") riparte da capo, una decisione ne segna l'ora."""
        with self.db:
            if stato == "inviato":
                self.db.execute("INSERT OR REPLACE INTO controlli (chiave, impronta, stato, messaggio_id, inviato_il, "
                                "deciso_il) VALUES (?, ?, ?, ?, ?, NULL)", (chiave, impronta, stato, messaggio_id, _ora()))
            else:
                self.db.execute("INSERT INTO controlli (chiave, impronta, stato, messaggio_id, inviato_il, deciso_il) "
                                "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(chiave) DO UPDATE SET impronta = excluded.impronta, "
                                "stato = excluded.stato, messaggio_id = COALESCE(excluded.messaggio_id, messaggio_id), "
                                "deciso_il = excluded.deciso_il", (chiave, impronta, stato, messaggio_id, _ora(), _ora()))

    _CONTROLLO = "SELECT chiave, impronta, stato, messaggio_id, inviato_il, deciso_il FROM controlli"

    @staticmethod
    def _controllo(r) -> dict:
        return dict(zip(["chiave", "impronta", "stato", "messaggio_id", "inviato_il", "deciso_il"], r))

    def elimina_controllo(self, chiave: str) -> None:
        """Decisione annullata: il richiamo torna come mai controllato e si rimanda."""
        with self.db:
            self.db.execute("DELETE FROM controlli WHERE chiave = ?", (chiave,))

    def controllo(self, chiave: str) -> dict | None:
        r = self.db.execute(f"{self._CONTROLLO} WHERE chiave = ?", (chiave,)).fetchone()
        return self._controllo(r) if r else None

    def controlli(self, stato: str | None = None) -> list[dict]:
        if stato:
            righe = self.db.execute(f"{self._CONTROLLO} WHERE stato = ? ORDER BY chiave", (stato,))
        else:
            righe = self.db.execute(f"{self._CONTROLLO} ORDER BY chiave")
        return [self._controllo(r) for r in righe]

    def kv_leggi(self, chiave: str) -> str | None:
        r = self.db.execute("SELECT valore FROM kv WHERE chiave = ?", (chiave,)).fetchone()
        return r[0] if r else None

    def kv_scrivi(self, chiave: str, valore: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO kv (chiave, valore) VALUES (?, ?)", (chiave, valore))
