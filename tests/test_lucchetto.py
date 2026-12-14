"""Lucchetto del giro (dati/giro.lock): rientrante nello stesso processo, scadenza da ALLERTA_LOCK_TTL_MINUTES
(Azure: 25 minuti; senza variabile 2 ore), preso anche da prepara/estrai/genera lanciati a mano."""
import os
import time
from pathlib import Path

import pytest

from allerta import cli
from allerta.cli import GiroInCorso, _Lock, main

LOCK = Path("dati/giro.lock")


@pytest.fixture(autouse=True)
def cartella(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ALLERTA_LOCK_TTL_MINUTES", raising=False)
    (tmp_path / "dati").mkdir()
    return tmp_path


def _lucchetto_altrui(minuti_fa: float = 0) -> None:
    LOCK.write_text("999999")
    t = time.time() - minuti_fa * 60
    os.utime(LOCK, (t, t))


def test_lucchetto_rientrante():
    with _Lock():
        with _Lock():
            assert LOCK.exists()
        assert LOCK.exists()
    assert not LOCK.exists()


def test_altro_giro_in_corso():
    _lucchetto_altrui()
    with pytest.raises(GiroInCorso):
        _Lock().__enter__()
    assert LOCK.exists()


def test_lucchetto_scaduto_secondo_ambiente(monkeypatch):
    _lucchetto_altrui(minuti_fa=30)
    with pytest.raises(GiroInCorso):          # senza variabile scade dopo 2 ore
        _Lock().__enter__()
    monkeypatch.setenv("ALLERTA_LOCK_TTL_MINUTES", "25")
    with _Lock():
        assert LOCK.read_text() == str(os.getpid())
    assert not LOCK.exists()


def test_estrai_e_genera_rifiutano_con_giro_in_corso(capsys):
    _lucchetto_altrui()
    assert main(["estrai", "--dal", "2026-10-01"]) == 1
    assert "giro è già in corso" in capsys.readouterr().out
    assert main(["genera", "--dal", "2026-10-01"]) == 1
    assert "giro è già in corso" in capsys.readouterr().out
    assert cli._tenuto == 0


def test_attende_un_lucchetto_che_si_libera():
    """Su Azure il lavoro delle risposte può prendere il lucchetto un attimo prima del giro: il giro aspetta."""
    import threading
    _lucchetto_altrui()
    threading.Timer(0.3, LOCK.unlink).start()
    with _Lock(attesa=3):
        assert LOCK.read_text() == str(os.getpid())
    assert not LOCK.exists()


def test_attesa_scaduta_giro_in_corso():
    _lucchetto_altrui()
    with pytest.raises(GiroInCorso):
        _Lock(attesa=0.3).__enter__()


def test_il_giro_aspetta_il_lucchetto(monkeypatch):
    attese = []

    class Finto:
        def __init__(self, attesa=0):
            attese.append(attesa)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False
    monkeypatch.setattr(cli, "_Lock", Finto)
    monkeypatch.setattr(cli, "_giro", lambda: 0)
    assert main(["giro"]) == 0
    assert attese == [cli.ATTESA_GIRO] and cli.ATTESA_GIRO >= 120


def test_comandi_che_leggono_l_archivio_prendono_il_lucchetto(capsys):
    """Su Azure l'archivio è su una condivisione SMB senza blocchi (nobrl): anche chi legge deve stare in fila."""
    _lucchetto_altrui()
    for argomenti in (["mostra", "--dal", "2026-10-01"], ["da-controllare"], ["anteprima", "x"], ["approfondisci"]):
        assert main(argomenti) == 1, argomenti
        assert "giro è già in corso" in capsys.readouterr().out
