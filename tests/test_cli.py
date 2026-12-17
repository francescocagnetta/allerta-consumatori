import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from lettura_finta import LetturaFinta

FIX = Path(__file__).parent / "fixtures" / "pdf"
LETTURA = {"tipo_avviso": "richiamo", "marchio": "Moka Prova", "denominazione": "Moka", "lotti": ["LX7 QT204Z"],
           "scadenze": ["29-05-2027"], "peso_volume": "", "produttore": "", "sede_stabilimento": "",
           "motivo": "", "avvertenze": "", "data_modulo": "09/10/2026"}


@pytest.fixture
def cartella_lavoro(tmp_path, monkeypatch):
    import allerta.cli
    from allerta.models import ArchiveEntry
    from allerta.store import Store
    monkeypatch.chdir(tmp_path)
    (tmp_path / "dati" / "avvisi").mkdir(parents=True)
    (tmp_path / "dati" / "visione").mkdir()
    # al posto di Azure: le letture le scrive il test in dati/visione/<slug>.json
    monkeypatch.setattr(allerta.cli, "_estrattore", lambda: LetturaFinta(Path("dati/visione")))
    (tmp_path / "dati" / "avvisi" / "moka.pdf").write_bytes((FIX / "modulo_testo.pdf").read_bytes())
    with Store("dati/allerta.db") as s:
        s.registra_avvisi([ArchiveEntry(id="m1", slug="moka", titolo="Moka", marca="Moka Prova",
                                        data_pubblicazione=date(2026, 10, 13), motivo_categoria="c",
                                        pdf_urls=("/x.pdf",))])
    return tmp_path


def test_estrai_pronto_e_poi_escluso(cartella_lavoro, capsys):
    from allerta.cli import main
    (cartella_lavoro / "dati" / "visione" / "moka.json").write_text(json.dumps(LETTURA), encoding="utf-8")
    assert main(["estrai", "--dal", "2026-10-01"]) == 0
    assert "PRONTO" in capsys.readouterr().out
    main(["estrai", "--dal", "2026-10-01"])
    assert "PRONTO" not in capsys.readouterr().out          # già pronto: non si rifà


def test_estrai_senza_lettura_non_salva_nulla(cartella_lavoro, capsys):
    from allerta.cli import main
    from allerta.store import Store
    assert main(["estrai", "--dal", "2026-10-01"]) == 0
    assert "ERRORE moka" in capsys.readouterr().out
    with Store("dati/allerta.db") as s:
        assert s.ids_estratti() == set()


def test_output_utf8_anche_in_pipe_cp1252(tmp_path):
    (tmp_path / "schede").mkdir()
    (tmp_path / "schede" / "x→.json").write_text("{rotto", encoding="utf-8")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    p = subprocess.run([sys.executable, "-m", "allerta", "schede"], capture_output=True, env=env, cwd=tmp_path)
    assert b"Traceback" not in p.stderr
    assert "x→.json" in p.stdout.decode("utf-8")


SCHEDA_LISTERIA = {
    "id": "listeria", "nome": "Listeria monocytogenes", "categoria": "batterio", "sinonimi": ["listeri"],
    "cos_e": "x", "dove_si_trova": "x", "effetti": "x", "quando_rischio": "x", "limite_legge": None,
    "fonti": [{"titolo": "EFSA", "url": "https://www.efsa.europa.eu"}], "verificata_il": "2026-10-18",
    "revisionata_da": None,
}


def test_schede_e_approfondisci(cartella_lavoro, capsys):
    from allerta.cli import main
    (cartella_lavoro / "schede").mkdir()
    (cartella_lavoro / "schede" / "listeria.json").write_text(json.dumps(SCHEDA_LISTERIA), encoding="utf-8")
    lettura = {**LETTURA, "motivo": "presenza di Listeria monocytogenes"}
    (cartella_lavoro / "dati" / "visione" / "moka.json").write_text(json.dumps(lettura), encoding="utf-8")
    main(["estrai", "--dal", "2026-10-01"])
    capsys.readouterr()
    assert main(["schede"]) == 0
    out = capsys.readouterr().out
    assert "listeria" in out and "da revisionare" in out
    main(["approfondisci", "--dal", "2026-10-01"])
    out = capsys.readouterr().out
    assert "Listeria monocytogenes" in out and "richiamo pubblicato" not in out


def test_schede_non_valide_exit_1(cartella_lavoro, capsys):
    from allerta.cli import main
    (cartella_lavoro / "schede").mkdir()
    (cartella_lavoro / "schede" / "rotta.json").write_text("{non json", encoding="utf-8")
    assert main(["schede"]) == 1
    assert "rotta.json" in capsys.readouterr().out
    assert main(["approfondisci"]) == 1                   # niente traceback: errore chiaro
    assert "rotta.json" in capsys.readouterr().out


# ---------------- tappa 3: genera, da-controllare, anteprima ----------------
RADICE = Path(__file__).parent.parent
LETTURA_COMPLETA = {**LETTURA, "motivo": "Livelli di ocratossina A sopra i limiti consentiti",
                    "avvertenze": "Si invitano i clienti a non consumare il prodotto e restituirlo al punto vendita"}
CHIAVE = "2026-10-13_moka-prova_c"


@pytest.fixture
def generazione(cartella_lavoro, monkeypatch):
    import shutil
    (cartella_lavoro / "schede").mkdir()
    scheda = json.loads((RADICE / "schede" / "ocratossina-a.json").read_text(encoding="utf-8"))
    (cartella_lavoro / "schede" / "ocratossina-a.json").write_text(
        json.dumps({**scheda, "revisionata_da": "Prova"}), encoding="utf-8")
    (cartella_lavoro / "config").mkdir()
    shutil.copy(RADICE / "config" / "parole_vietate.txt", cartella_lavoro / "config" / "parole_vietate.txt")
    return cartella_lavoro


def _leggi(cartella, lettura):
    from allerta.cli import main
    (cartella / "dati" / "visione" / "moka.json").write_text(json.dumps(lettura), encoding="utf-8")
    main(["estrai", "--dal", "2026-10-01"])


def test_genera_poi_gia_fatto(generazione, capsys):
    from allerta.cli import main
    _leggi(generazione, LETTURA_COMPLETA)
    capsys.readouterr()
    assert main(["genera", "--dal", "2026-10-01"]) == 0
    out = capsys.readouterr().out
    assert f"GENERATO {CHIAVE}" in out and "generati: 1" in out
    assert (generazione / "uscite" / CHIAVE / "card_1_avviso.png").exists()
    main(["genera", "--dal", "2026-10-01"])
    assert "generati: 0" in (out := capsys.readouterr().out) and "già fatti: 1" in out


class _OggiFisso(date):
    """ "Oggi" per i comandi che guardano gli ultimi giorni: una settimana dopo il richiamo d'esempio (13/10/2026).
    Senza, il test falliva da quando il richiamo d'esempio è uscito dai 30 giorni di "da-controllare"."""
    @classmethod
    def today(cls):
        return cls(2026, 10, 20)


def test_genera_da_controllare_elencato(generazione, capsys, monkeypatch):
    import allerta.cli
    from allerta.cli import main
    monkeypatch.setattr(allerta.cli, "date", _OggiFisso)
    _leggi(generazione, {**LETTURA_COMPLETA, "lotti": ["ZZ999"]})      # lotto che il PDF non contiene
    capsys.readouterr()
    main(["genera", "--dal", "2026-10-01"])
    assert f"DA CONTROLLARE {CHIAVE}" in capsys.readouterr().out
    assert main(["da-controllare"]) == 0
    out = capsys.readouterr().out
    assert CHIAVE in out and "modulo: dati/avvisi/moka.pdf" in out      # le immagini _p*.jpg le crea "prepara"


def test_anteprima_scrive_in_anteprime(generazione, capsys):
    from allerta.cli import main
    from allerta.store import Store
    _leggi(generazione, LETTURA_COMPLETA)
    assert main(["anteprima", CHIAVE]) == 0
    assert (generazione / "anteprime" / CHIAVE / "card_1_avviso.png").exists()
    with Store("dati/allerta.db") as s:
        assert s.contenuti() == []
    assert main(["anteprima", "chiave-inesistente"]) == 1


def test_schede_segnala_parole_vietate(generazione, capsys):
    from allerta.cli import main
    p = generazione / "schede" / "ocratossina-a.json"
    p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), "cos_e": "Un veleno delle muffe."}),
                 encoding="utf-8")
    assert main(["schede"]) == 0
    assert "parole vietate: veleno" in capsys.readouterr().out


def test_episodio_regredito_ritirato(generazione, capsys):
    from allerta.cli import main
    from allerta.models import ArchiveEntry
    from allerta.store import Store
    _leggi(generazione, LETTURA_COMPLETA)
    main(["genera", "--dal", "2026-10-01"])
    assert (generazione / "uscite" / CHIAVE).exists()
    with Store("dati/allerta.db") as s:   # arriva un secondo prodotto dello stesso episodio, non ancora letto
        s.registra_avvisi([ArchiveEntry(id="m2", slug="moka2", titolo="Moka due", marca="Moka Prova",
                                        data_pubblicazione=date(2026, 10, 13), motivo_categoria="c",
                                        pdf_urls=("/y.pdf",))])
    capsys.readouterr()
    main(["genera", "--dal", "2026-10-01"])
    assert f"RITIRATO {CHIAVE}" in capsys.readouterr().out
    assert not (generazione / "uscite" / CHIAVE).exists()
    with Store("dati/allerta.db") as s:
        assert s.contenuto(CHIAVE)["stato"] == "in_attesa" and s.contenuto(CHIAVE)["cartella"] is None


def test_errore_in_un_episodio_non_ferma_il_giro(generazione, capsys, monkeypatch):
    import allerta.generazione
    from allerta.cli import main
    _leggi(generazione, LETTURA_COMPLETA)
    monkeypatch.setattr(allerta.generazione, "genera_episodio", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("guasto")))
    capsys.readouterr()
    assert main(["genera", "--dal", "2026-10-01"]) == 0
    out = capsys.readouterr().out
    assert f"ERRORE {CHIAVE}" in out and "guasto" in out and "errori: 1" in out


def _conferma(chiave_impronta):
    from allerta.episodi import raccogli_episodi
    from allerta.generazione import impronta_dati
    from allerta.store import Store
    with Store("dati/allerta.db") as s:
        (ep,) = raccogli_episodi(s.avvisi(None), s.estrazioni_salvate())
        s.salva_controllo(ep.chiave, chiave_impronta or impronta_dati(ep), "confermato", 1)


def test_genera_episodio_confermato(generazione, capsys):
    from allerta.cli import main
    _leggi(generazione, {**LETTURA_COMPLETA, "lotti": ["ZZ999"]})      # lotto che il PDF non contiene
    _conferma(None)
    capsys.readouterr()
    main(["genera", "--dal", "2026-10-01"])
    assert f"GENERATO {CHIAVE}" in capsys.readouterr().out


def test_confermato_dopo_un_giro_da_controllare_viene_generato(generazione, capsys):
    # difetto trovato il 14/11/2026: senza approfondimento né statistiche l'impronta del contenuto coincideva con
    # quella salvata quando era da controllare, e il giro lo contava tra i "già fatti" senza generarlo mai
    from allerta.cli import main
    # motivo vero dei richiami del 9/11: nessuna scheda lo riconosce
    _leggi(generazione, {**LETTURA_COMPLETA, "lotti": ["ZZ999"],
                         "motivo": "Ritiro precauzionale dovuto a possibile contaminazione microbiologica"})
    main(["genera", "--dal", "2026-10-01"])
    assert f"DA CONTROLLARE {CHIAVE}" in capsys.readouterr().out
    _conferma(None)
    main(["genera", "--dal", "2026-10-01"])
    out = capsys.readouterr().out
    assert f"GENERATO {CHIAVE}" in out and "già fatti: 0" in out


def test_conferma_resta_valida_con_modelli_nuovi(generazione, capsys, monkeypatch):
    # un nuovo formato dei testi non cambia i dati confermati: niente nuovo controllo
    import allerta.generazione
    from allerta.cli import main
    _leggi(generazione, {**LETTURA_COMPLETA, "lotti": ["ZZ999"]})
    _conferma(None)
    main(["genera", "--dal", "2026-10-01"])
    monkeypatch.setattr(allerta.generazione, "VERSIONE_MODELLI", "modelli-nuovi")
    capsys.readouterr()
    main(["genera", "--dal", "2026-10-01"])
    out = capsys.readouterr().out
    assert f"GENERATO {CHIAVE}" in out and "RITIRATO" not in out


def test_conferma_vecchia_non_vale_se_i_dati_cambiano(generazione, capsys):
    from allerta.cli import main
    _leggi(generazione, {**LETTURA_COMPLETA, "lotti": ["ZZ999"]})
    _conferma("impronta-di-altri-dati")
    capsys.readouterr()
    main(["genera", "--dal", "2026-10-01"])
    assert f"DA CONTROLLARE {CHIAVE}" in capsys.readouterr().out


# ---------------- tappa 4: telegram e giro ----------------
@pytest.fixture
def telegram_finto(generazione, monkeypatch):
    import allerta.cli
    from allerta.configurazione import Config, salva_config
    from finto_telegram import FintoTelegram
    salva_config(Config(chat_utente=42, pausa_secondi=0, giorni_max=100000), generazione / "config" / "allerta.json")
    (generazione / "config" / "segreti.env").write_text("TELEGRAM_TOKEN=123:finto\n", encoding="utf-8")
    api = FintoTelegram()
    monkeypatch.setattr(allerta.cli, "_api", lambda cfg, segreti: api)
    return api


def test_telegram_senza_token_errore(generazione, capsys):
    from allerta.cli import main
    assert main(["telegram"]) == 1
    assert "TELEGRAM_TOKEN" in capsys.readouterr().out


def test_telegram_pubblica_episodio_pronto(telegram_finto, generazione, capsys):
    from allerta.cli import main
    _leggi(generazione, LETTURA_COMPLETA)
    main(["genera", "--dal", "2026-10-01"])
    capsys.readouterr()
    assert main(["telegram"]) == 0
    assert "pubblicati: 1" in capsys.readouterr().out
    (album,) = telegram_finto.tipo("album")
    assert album[1] == "@allertaconsumatori" and album[3].startswith("⚠️ <b>Richiamo Moka Prova: ")


def test_giro_continua_se_prepara_fallisce(telegram_finto, monkeypatch, capsys):
    import allerta.cli
    from allerta.cli import main

    def rotto(args):
        raise RuntimeError("sito irraggiungibile")
    passi = []
    monkeypatch.setattr(allerta.cli, "_cmd_prepara", rotto)
    monkeypatch.setattr(allerta.cli, "_cmd_estrai", lambda args: passi.append("estrai") or 0)
    monkeypatch.setattr(allerta.cli, "_cmd_genera", lambda args: passi.append("genera") or 0)
    assert main(["giro"]) == 0
    out = capsys.readouterr().out
    assert "sito irraggiungibile" in out and "pubblicati: 0" in out
    assert passi == ["estrai", "genera"]



def test_scaricamento_fallito_tre_giri_di_fila_da_l_allarme(telegram_finto, monkeypatch, capsys):
    """Dal 4/12/2026 il Ministero bloccava lo scaricamento e il giro sembrava riuscito per 9 giorni."""
    import allerta.cli
    from allerta.cli import main

    def rotto(args):
        raise RuntimeError("stato 500")
    monkeypatch.setattr(allerta.cli, "_cmd_estrai", lambda args: 0)
    monkeypatch.setattr(allerta.cli, "_cmd_genera", lambda args: 0)
    monkeypatch.setattr(allerta.cli, "_cmd_prepara", rotto)
    assert [main(["giro"]) for _ in range(2)] == [0, 0]
    assert main(["giro"]) == 1
    assert "fallito da 3 giri di fila" in capsys.readouterr().out
    avvisi = [c for c in telegram_finto.chiamate if "fallito da 3 giri" in str(c)]
    assert len(avvisi) == 1
    assert [main(["giro"]) for _ in range(23)] == [0] * 23     # poi una volta al giorno
    assert main(["giro"]) == 1
    monkeypatch.setattr(allerta.cli, "_cmd_prepara", lambda args: 0)
    assert main(["giro"]) == 0                                   # scaricamento tornato: contatore azzerato
    monkeypatch.setattr(allerta.cli, "_cmd_prepara", rotto)
    assert [main(["giro"]) for _ in range(2)] == [0, 0]


def test_estrattore_azure_dalla_configurazione(tmp_path, monkeypatch):
    from allerta.azure_ai import EstrattoreAzure
    import allerta.cli
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ALLERTA_AI_ENDPOINT", "https://ais.example/")
    e = allerta.cli._estrattore()
    assert isinstance(e, EstrattoreAzure) and "ais.example/openai/deployments/gpt-4.1-mini/" in e.url


def test_argomenti_da_ambiente_se_la_riga_di_comando_e_vuota(cartella_lavoro, monkeypatch, capsys):
    """infra/command.ps1: az containerapp job start non passa argomenti con il trattino ("--dal"): arrivano in
    ALLERTA_ARGS. Con argomenti sulla riga di comando la variabile non conta."""
    import sys
    from allerta.cli import main
    monkeypatch.setattr(sys, "argv", ["allerta"])
    monkeypatch.setenv("ALLERTA_ARGS", "mostra --dal 2026-10-01")
    assert main() == 0
    assert "Moka Prova" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["allerta", "comando-che-non-esiste"])
    with pytest.raises(SystemExit):
        main()


# ---------------- Azure: Telegram spegnibile e comando risposte (24/11/2026) ----------------
def _controllo_inviato(chiave="2026-10-13_moka-prova_chimico", messaggio=7):
    from allerta.cli import DB
    from allerta.store import Store
    from allerta.telegram import codice_chiave
    with Store(DB) as s:
        s.salva_controllo(chiave, "impronta", "inviato", messaggio)
    return chiave, codice_chiave(chiave)


def _tocco(codice, azione="c", update_id=5, messaggio=7, utente=42):
    return {"update_id": update_id, "callback_query": {"id": f"cb{update_id}", "from": {"id": utente},
                                                       "message": {"message_id": messaggio, "chat": {"id": utente}},
                                                       "data": f"{azione}:{codice}"}}


def test_giro_con_telegram_spento_salta_telegram(telegram_finto, monkeypatch, capsys):
    import allerta.cli
    from allerta.cli import main
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")
    for passo in ("_cmd_prepara", "_cmd_estrai", "_cmd_genera"):
        monkeypatch.setattr(allerta.cli, passo, lambda args: 0)
    assert main(["giro"]) == 0
    assert "Telegram spento" in capsys.readouterr().out
    assert telegram_finto.chiamate == [] and telegram_finto.offsets == []


def test_giro_esce_con_1_senza_chat_admin(telegram_finto, generazione, monkeypatch, capsys):
    import allerta.cli
    from allerta.cli import main
    from allerta.configurazione import Config, salva_config
    salva_config(Config(chat_utente=None, pausa_secondi=0, giorni_max=100000), generazione / "config" / "allerta.json")
    for passo in ("_cmd_prepara", "_cmd_estrai", "_cmd_genera"):
        monkeypatch.setattr(allerta.cli, passo, lambda args: 0)
    assert main(["giro"]) == 1
    assert "chat dell'amministratore" in capsys.readouterr().out
    # con Telegram spento la chat non serve: il giro non fallisce per questo motivo
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")
    assert main(["giro"]) == 0
    assert "chat dell'amministratore" not in capsys.readouterr().out


def test_giro_con_telegram_spento_non_avvisa_dei_fallimenti(telegram_finto, monkeypatch):
    import allerta.cli
    from allerta.cli import main
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")

    def rotto(args):
        raise RuntimeError("giù")
    for passo in ("_cmd_prepara", "_cmd_estrai", "_cmd_genera"):
        monkeypatch.setattr(allerta.cli, passo, rotto)
    main(["giro"])
    assert telegram_finto.chiamate == []


def test_risposte_con_telegram_spento_esce(telegram_finto, monkeypatch, capsys):
    from allerta.cli import main
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")
    _, codice = _controllo_inviato()
    telegram_finto.updates = [_tocco(codice)]
    assert main(["risposte"]) == 0
    assert "Telegram spento" in capsys.readouterr().out and telegram_finto.offsets == []


def test_risposte_salta_se_il_giro_e_in_corso(telegram_finto, capsys):
    from allerta.cli import LOCK, main
    _, codice = _controllo_inviato()
    telegram_finto.updates = [_tocco(codice)]
    LOCK.write_text("999999")
    assert main(["risposte"]) == 0
    assert "giro in corso" in capsys.readouterr().out and telegram_finto.offsets == []
    assert LOCK.exists()


def test_risposte_registra_un_conferma(telegram_finto, capsys):
    from allerta.cli import DB, LOCK, main
    from allerta.store import Store
    chiave, codice = _controllo_inviato()
    telegram_finto.updates = [_tocco(codice)]
    assert main(["risposte"]) == 0
    assert "risposte lette: 1" in capsys.readouterr().out
    with Store(DB) as s:
        assert s.controllo(chiave)["stato"] == "confermato" and s.kv_leggi("tg_offset") == "6"
    assert telegram_finto.attese == [0] and not LOCK.exists()


def test_risposte_annulla_rimanda(telegram_finto, monkeypatch):
    import allerta.cli
    from allerta.cli import main
    chiave, codice = _controllo_inviato()
    telegram_finto.updates = [_tocco(codice, "c", 5), _tocco(codice, "u", 6)]
    rimandati = []
    monkeypatch.setattr(allerta.cli, "_rimanda_controllo", lambda api, store, cfg, k: rimandati.append(k))
    assert main(["risposte"]) == 0
    assert rimandati == [chiave]


def test_giro_usa_la_finestra_di_pubblicazione(telegram_finto, monkeypatch):
    import allerta.cli
    from allerta.cli import main
    visti = {}
    monkeypatch.setattr(allerta.cli, "_cmd_prepara", lambda args: visti.setdefault("prepara", args.dal) and 0)
    monkeypatch.setattr(allerta.cli, "_cmd_estrai",
                        lambda args: visti.setdefault("estrai", args.dal) and visti.setdefault("rileggi", args.rileggi) and 0)
    monkeypatch.setattr(allerta.cli, "_cmd_genera", lambda args: visti.setdefault("genera", args.dal) and 0)
    main(["giro"])
    attesa = date(2026, 9, 24)                       # pubblica_dal (giorni_max del test è enorme)
    assert visti == {"prepara": attesa, "estrai": attesa, "genera": attesa, "rileggi": False}


def test_confermato_non_viene_ritirato_al_giro_dopo(generazione, capsys):
    from allerta.cli import main
    _leggi(generazione, {**LETTURA_COMPLETA, "lotti": ["ZZ999"]})
    _conferma(None)
    main(["genera", "--dal", "2026-10-01"])
    capsys.readouterr()
    main(["genera", "--dal", "2026-10-01"])
    out = capsys.readouterr().out
    assert "RITIRATO" not in out and "già fatti: 1" in out


def test_telegram_senza_pubblicare_e_avviso_didascalia_mancante(telegram_finto, generazione, capsys):
    from allerta.cli import main
    _leggi(generazione, LETTURA_COMPLETA)
    main(["genera", "--dal", "2026-10-01"])
    capsys.readouterr()
    assert main(["telegram", "--senza-pubblicare"]) == 0
    assert "pubblicati: 0" in capsys.readouterr().out and not telegram_finto.tipo("album")
    (next((generazione / "uscite").iterdir()) / "didascalia_telegram.txt").unlink()
    main(["telegram"])
    assert "senza didascalia" in capsys.readouterr().out


def test_giro_scrive_l_ora_nel_log(telegram_finto, generazione, capsys, monkeypatch):
    import re
    import allerta.cli
    from allerta.cli import main
    monkeypatch.setattr(allerta.cli, "ATTESA_GIRO", 0)   # qui interessa la riga dell'ora, non l'attesa del lucchetto
    (generazione / "dati" / "giro.lock").write_text("altro giro", encoding="utf-8")
    main(["giro"])                               # anche un giro bloccato lascia la sua ora
    assert re.search(r"^=== giro \d{4}-\d{2}-\d{2} \d{2}:\d{2}$", capsys.readouterr().out, re.M)


def test_giro_bloccato_se_un_altro_e_in_corso(telegram_finto, generazione, capsys):
    from allerta.cli import main
    (generazione / "dati" / "giro.lock").write_text("altro giro", encoding="utf-8")
    assert main(["telegram"]) == 1
    assert "già in corso" in capsys.readouterr().out and not telegram_finto.chiamate


def test_collega_salva_config(telegram_finto, generazione, capsys):
    from allerta.cli import main
    from allerta.configurazione import carica_config
    telegram_finto.updates = [{"update_id": 1, "message": {"chat": {"id": 55, "type": "private"},
                                                           "from": {"username": "Francesco", "first_name": "F"},
                                                           "text": "/start"}}]
    assert main(["telegram", "collega", "--utente", "francesco"]) == 0
    assert carica_config(generazione / "config" / "allerta.json").chat_utente == 55
    assert "55" in capsys.readouterr().out


def test_telegram_spento_vale_per_ogni_comando(telegram_finto, monkeypatch, capsys):
    """Revisione finale: con ALLERTA_TELEGRAM=off nemmeno "telegram" o "risposte" parlano con il canale."""
    from allerta.cli import main
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")
    assert main(["telegram"]) == 1
    assert "Telegram spento" in capsys.readouterr().out
    assert telegram_finto.chiamate == [] and telegram_finto.offsets == []


# ---------------- dataset aperto: esporta-dati ----------------
def test_esporta_dati_scrive_i_due_file(generazione, capsys):
    from allerta.cli import main
    from allerta.models import ArchiveEntry
    from allerta.store import Store
    _leggi(generazione, LETTURA_COMPLETA)
    with Store("dati/allerta.db") as s:
        s.registra_avvisi([ArchiveEntry(id="altro", slug="altro", titolo="Altro", marca="Altra",
                                        data_pubblicazione=date(2026, 10, 14), motivo_categoria="c",
                                        pdf_urls=("/y.pdf",))])
        s.salva_pubblicazione(CHIAVE, "x", "telegram", [1])
    capsys.readouterr()
    assert main(["esporta-dati", "--cartella", "fuori"]) == 0
    assert "dataset: 2 richiami, 1 verificati -> fuori" in capsys.readouterr().out
    assert (generazione / "fuori" / "richiami.csv").exists()
    doc = json.loads((generazione / "fuori" / "richiami.json").read_bytes())
    assert len(doc["recalls"]) == 2 and sum(r["verified"] for r in doc["recalls"]) == 1


def test_esporta_dati_esclude_gli_avvisi_ritirati_e_li_riprende_se_ripubblicati(generazione):
    from allerta.cli import _dati_dataset
    from allerta.models import ArchiveEntry
    from allerta.store import Store
    _leggi(generazione, LETTURA_COMPLETA)
    with Store("dati/allerta.db") as s:
        s.registra_avvisi([ArchiveEntry(id="altro", slug="altro", titolo="Altro", marca="Altra",
                                        data_pubblicazione=date(2026, 10, 14), motivo_categoria="c",
                                        pdf_urls=("/y.pdf",))])
        ids = lambda: {r["id"] for r in json.loads(_dati_dataset()["richiami.json"])["recalls"]}
        tutti = ids()
        assert "altro" in tutti and len(tutti) == 2
        s.aggiorna_ritirati({"altro"}, set())
        assert ids() == tutti - {"altro"}
        s.aggiorna_ritirati(set(), {"altro"})
        assert ids() == tutti


# ---------------- dataset aperto: passo del giro e allarme ----------------
@pytest.fixture
def dataset_giro(telegram_finto, generazione, monkeypatch):
    """Giro con Telegram finto, passi vuoti, dataset acceso e RepoDati finto (chiamate registrate)."""
    import allerta.cli
    import allerta.github_dati
    from allerta.configurazione import Config, salva_config
    salva_config(Config(chat_utente=42, pausa_secondi=0, giorni_max=100000, dataset=True, dataset_repo="u/dati"),
                 generazione / "config" / "allerta.json")
    (generazione / "config" / "segreti.env").write_text("TELEGRAM_TOKEN=123:finto\nALLERTA_DATASET_TOKEN=segreto-xyz\n",
                                                        encoding="utf-8")
    for passo in ("_cmd_prepara", "_cmd_estrai", "_cmd_genera"):
        monkeypatch.setattr(allerta.cli, passo, lambda args: 0)
    monkeypatch.setattr(allerta.cli, "_dati_dataset", lambda: {"a.csv": b"x"})
    avvisi = []
    monkeypatch.setattr(allerta.cli, "_avvisa_giro_fallito", lambda falliti: avvisi.append(falliti))

    class Finto:
        esiti = []                      # per ogni chiamata: True/False oppure un'eccezione
        chiamate = []

        def __init__(self, token, repo, http=None):
            Finto.chiamate.append((token, repo))

        def aggiorna(self, file, messaggio):
            Finto.chiamate.append((file, messaggio))
            e = Finto.esiti.pop(0) if Finto.esiti else True
            if isinstance(e, Exception):
                raise e
            return e
    Finto.esiti, Finto.chiamate = [], []
    monkeypatch.setattr(allerta.github_dati, "RepoDati", Finto)
    Finto.avvisi = avvisi
    return Finto


def test_giro_dataset_spento_non_chiama_github(dataset_giro, generazione, capsys):
    from allerta.cli import main
    from allerta.configurazione import Config, salva_config
    salva_config(Config(chat_utente=42, pausa_secondi=0, giorni_max=100000), generazione / "config" / "allerta.json")
    assert main(["giro"]) == 0
    assert dataset_giro.chiamate == [] and "dataset" not in capsys.readouterr().out


def test_giro_dataset_aggiornato(dataset_giro, capsys):
    from allerta.cli import main
    dataset_giro.esiti = [True, False]
    assert main(["giro"]) == 0
    assert "dataset: aggiornato" in capsys.readouterr().out
    assert dataset_giro.chiamate[0] == ("segreto-xyz", "u/dati")
    assert dataset_giro.chiamate[1] == ({"a.csv": b"x"}, "Aggiornamento dei richiami")
    assert main(["giro"]) == 0
    assert "dataset: invariato" in capsys.readouterr().out


def test_dataset_fallito_tre_volte_allarme(dataset_giro, capsys):
    from allerta.cli import main
    dataset_giro.esiti = [RuntimeError("giù")] * 3
    assert [main(["giro"]) for _ in range(3)] == [0, 0, 1]
    out = capsys.readouterr().out
    assert "ERRORE nel passo dataset: RuntimeError: giù" in out and "segreto-xyz" not in out
    assert dataset_giro.avvisi == [["invio del dataset fallito da 3 giri di fila"]]


def test_dataset_riuscito_azzera_il_contatore(dataset_giro):
    from allerta.cli import main
    dataset_giro.esiti = [RuntimeError("x"), RuntimeError("x"), True, RuntimeError("x"), RuntimeError("x")]
    assert [main(["giro"]) for _ in range(5)] == [0] * 5
    assert dataset_giro.avvisi == []


def test_dataset_senza_token_e_fallimento_chiaro(dataset_giro, generazione, capsys):
    from allerta.cli import main
    (generazione / "config" / "segreti.env").write_text("TELEGRAM_TOKEN=123:finto\n", encoding="utf-8")
    assert main(["giro"]) == 0
    assert "ERRORE nel passo dataset: ValueError: mancano ALLERTA_DATASET_TOKEN" in capsys.readouterr().out
    assert dataset_giro.chiamate == []


def test_dataset_riuscito_non_nasconde_un_errore_precedente(dataset_giro, generazione):
    from allerta.cli import main
    from allerta.configurazione import Config, salva_config
    salva_config(Config(chat_utente=None, pausa_secondi=0, giorni_max=100000, dataset=True, dataset_repo="u/dati"),
                 generazione / "config" / "allerta.json")
    assert main(["giro"]) == 1
    assert dataset_giro.chiamate    # il passo è girato lo stesso


def test_dataset_con_telegram_spento_gira(dataset_giro, monkeypatch, capsys):
    from allerta.cli import main
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")
    assert main(["giro"]) == 0
    out = capsys.readouterr().out
    assert "Telegram spento" in out and "dataset: aggiornato" in out


def test_dataset_allarme_con_telegram_spento_non_avvisa(dataset_giro, monkeypatch):
    from allerta.cli import main
    monkeypatch.setenv("ALLERTA_TELEGRAM", "off")
    dataset_giro.esiti = [RuntimeError("giù")] * 3
    assert [main(["giro"]) for _ in range(3)] == [0, 0, 1]
    assert dataset_giro.avvisi == []


def _rete_giu():
    from allerta.telegram_api import ErroreTelegram
    return ErroreTelegram("getUpdates", "URLError", incerto=True)


def test_risposte_rete_giu_riprova_al_minuto_dopo(telegram_finto, capsys):
    """Dal 28/11/2026 la rete verso Telegram cade 1-6 volte al giorno per un minuto: non è un guasto da email."""
    from allerta.cli import DB, LOCK, main
    from allerta.store import Store
    telegram_finto.errore_updates = _rete_giu()
    assert main(["risposte"]) == 0
    assert "rete verso Telegram" in capsys.readouterr().out and not LOCK.exists()
    with Store(DB) as s:
        assert s.kv_leggi("telegram:rete:risposte") == "1"
    telegram_finto.errore_updates = None
    assert main(["risposte"]) == 0
    with Store(DB) as s:
        assert s.kv_leggi("telegram:rete:risposte") == "0"


def test_risposte_rete_giu_per_un_ora_fallisce(telegram_finto, capsys):
    from allerta.cli import RETE_RISPOSTE_SOGLIA, main
    telegram_finto.errore_updates = _rete_giu()
    assert [main(["risposte"]) for _ in range(RETE_RISPOSTE_SOGLIA - 1)] == [0] * (RETE_RISPOSTE_SOGLIA - 1)
    assert main(["risposte"]) == 1
    assert f"da {RETE_RISPOSTE_SOGLIA} turni di fila" in capsys.readouterr().out
    assert main(["risposte"]) == 0                                   # poi una volta ogni RETE_RISPOSTE_SOGLIA turni


def test_risposte_errore_di_telegram_non_di_rete_fallisce_subito(telegram_finto):
    from allerta.cli import main
    from allerta.telegram_api import ErroreTelegram
    telegram_finto.errore_updates = ErroreTelegram("getUpdates", "Unauthorized")
    with pytest.raises(ErroreTelegram):
        main(["risposte"])


@pytest.fixture
def giro_vuoto(telegram_finto, monkeypatch):
    import allerta.cli
    for passo in ("_cmd_prepara", "_cmd_estrai", "_cmd_genera"):
        monkeypatch.setattr(allerta.cli, passo, lambda args: 0)
    avvisi = []
    monkeypatch.setattr(allerta.cli, "_avvisa_giro_fallito", lambda falliti: avvisi.append(falliti))
    return avvisi


def test_giro_rete_telegram_giu_riprova_al_giro_dopo(telegram_finto, giro_vuoto, capsys):
    from allerta.cli import DB, main
    from allerta.store import Store
    telegram_finto.errore_updates = _rete_giu()
    assert [main(["giro"]) for _ in range(2)] == [0, 0]
    assert "rete verso Telegram" in capsys.readouterr().out and giro_vuoto == []
    telegram_finto.errore_updates = None
    assert main(["giro"]) == 0
    with Store(DB) as s:
        assert s.kv_leggi("telegram:rete:giro") == "0"


def test_giro_rete_telegram_giu_tre_giri_di_fila_fallisce(telegram_finto, giro_vuoto, capsys):
    from allerta.cli import main
    telegram_finto.errore_updates = _rete_giu()
    assert [main(["giro"]) for _ in range(2)] == [0, 0]
    assert main(["giro"]) == 1
    assert "da 3 giri di fila" in capsys.readouterr().out and len(giro_vuoto) == 1
    assert [main(["giro"]) for _ in range(23)] == [0] * 23           # poi una volta al giorno
    assert main(["giro"]) == 1


def test_giro_errore_di_telegram_non_di_rete_fallisce_subito(telegram_finto, giro_vuoto, capsys):
    from allerta.cli import main
    from allerta.telegram_api import ErroreTelegram
    telegram_finto.errore_updates = ErroreTelegram("getUpdates", "Unauthorized")
    assert main(["giro"]) == 1
    assert "ERRORE nel passo telegram" in capsys.readouterr().out and len(giro_vuoto) == 1


def test_risposte_un_turno_riuscito_azzera_il_conto(telegram_finto):
    from allerta.cli import RETE_RISPOSTE_SOGLIA, main
    telegram_finto.errore_updates = _rete_giu()
    assert {main(["risposte"]) for _ in range(RETE_RISPOSTE_SOGLIA - 1)} == {0}
    telegram_finto.errore_updates = None
    assert main(["risposte"]) == 0
    telegram_finto.errore_updates = _rete_giu()
    assert {main(["risposte"]) for _ in range(RETE_RISPOSTE_SOGLIA - 1)} == {0}


def test_giro_riuscito_azzera_il_conto_delle_risposte(telegram_finto, giro_vuoto):
    from allerta.cli import DB, main
    from allerta.store import Store
    telegram_finto.errore_updates = _rete_giu()
    main(["risposte"])
    telegram_finto.errore_updates = None
    assert main(["giro"]) == 0
    with Store(DB) as s:
        assert s.kv_leggi("telegram:rete:risposte") == "0"


def test_risposte_rete_giu_senza_contatore_fallisce(telegram_finto, monkeypatch):
    import allerta.cli
    from allerta.cli import main
    telegram_finto.errore_updates = _rete_giu()
    monkeypatch.setattr(allerta.cli, "_conta_falliti", lambda chiave, fallito, store=None: None)
    assert main(["risposte"]) == 1


def test_giro_rete_giu_a_meta_pubblicazione_non_duplica(telegram_finto, generazione, monkeypatch, capsys):
    """Rete giù mentre parte l'album: il giro non fallisce e il giro dopo non ripubblica (il post forse è uscito)."""
    import allerta.cli
    from allerta.cli import DB, main
    from allerta.store import Store
    _leggi(generazione, LETTURA_COMPLETA)
    main(["genera", "--dal", "2026-10-01"])
    for passo in ("_cmd_prepara", "_cmd_estrai", "_cmd_genera"):
        monkeypatch.setattr(allerta.cli, passo, lambda args: 0)
    telegram_finto.errore_al, telegram_finto.errore_incerto = 0, True
    assert main(["giro"]) == 0
    assert "si riprova al prossimo giro" in capsys.readouterr().out and telegram_finto.tipo("album") == []
    with Store(DB) as s:
        segnati = s.db.execute("SELECT chiave FROM kv WHERE chiave LIKE 'in_corso:%' AND valore != ''").fetchall()
    assert len(segnati) == 1                                       # forse uscito: non si ripubblica
    assert main(["giro"]) == 0
    assert telegram_finto.tipo("album") == []
    assert any("si è interrotta" in m[2] for m in telegram_finto.tipo("msg"))    # l'utente controlla il canale
