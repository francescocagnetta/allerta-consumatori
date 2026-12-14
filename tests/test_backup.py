import sqlite3
from datetime import date, timedelta

from allerta.backup import copia_giornaliera


def _archivio(p):
    db = sqlite3.connect(p)
    db.execute("CREATE TABLE avvisi (id TEXT PRIMARY KEY, data TEXT)")
    db.executemany("INSERT INTO avvisi VALUES (?, ?)", [("a", "2026-11-23"), ("b", "2026-11-24")])
    db.commit()
    db.close()
    return p


def test_copia_leggibile(tmp_path):
    copia = copia_giornaliera(_archivio(tmp_path / "allerta.db"), tmp_path / "backup", date(2026, 11, 24))
    assert copia == tmp_path / "backup" / "allerta-2026-11-24.db"
    db = sqlite3.connect(copia)
    assert db.execute("SELECT id FROM avvisi ORDER BY id").fetchall() == [("a",), ("b",)]
    db.close()


def test_una_sola_copia_al_giorno(tmp_path):
    db = _archivio(tmp_path / "allerta.db")
    assert copia_giornaliera(db, tmp_path / "backup", date(2026, 11, 24)) is not None
    assert copia_giornaliera(db, tmp_path / "backup", date(2026, 11, 24)) is None


def test_ne_restano_quattordici(tmp_path):
    db, cartella = _archivio(tmp_path / "allerta.db"), tmp_path / "backup"
    cartella.mkdir()
    for k in range(1, 15):                      # 14 copie vecchie, dal 10 al 23 novembre
        (cartella / f"allerta-{date(2026, 11, 24) - timedelta(days=k):%Y-%m-%d}.db").write_bytes(b"x")
    copia_giornaliera(db, cartella, date(2026, 11, 24))
    rimaste = sorted(p.name for p in cartella.iterdir())
    assert len(rimaste) == 14
    assert rimaste[0] == "allerta-2026-11-11.db" and rimaste[-1] == "allerta-2026-11-24.db"


def test_il_giro_fa_la_copia(monkeypatch, tmp_path):
    import allerta.cli
    from allerta.cli import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")
    for passo in ("_cmd_prepara", "_cmd_estrai", "_cmd_genera"):
        monkeypatch.setattr(allerta.cli, passo, lambda args: 0)
    chiamate = []
    monkeypatch.setattr(allerta.cli, "copia_giornaliera", lambda db, cartella, oggi: chiamate.append((db, cartella)))
    assert main(["giro"]) == 0
    assert chiamate == [(allerta.cli.DB, allerta.cli.BACKUP)]
