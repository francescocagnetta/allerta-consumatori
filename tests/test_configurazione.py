import pytest

from allerta.configurazione import Config, carica_config, carica_segreti, salva_config


def test_config_predefinita_se_manca_il_file(tmp_path):
    cfg = carica_config(tmp_path / "manca.json")
    assert cfg == Config() and cfg.canale == "@allertaconsumatori" and cfg.chat_utente is None
    assert (cfg.silenzio_dalle, cfg.silenzio_alle, cfg.ore_scarto, cfg.giorni_max) == (22, 7, 24, 30)
    assert cfg.pubblica_dal == "2026-09-24"


def test_config_salva_e_rilegge(tmp_path):
    p = tmp_path / "allerta.json"
    salva_config(Config(chat_utente=12345), p)
    assert carica_config(p).chat_utente == 12345


def test_segreti_formato_e_commenti(tmp_path):
    p = tmp_path / "segreti.env"
    p.write_text("# chiave del bot\n\nTELEGRAM_TOKEN=abc:DEF\n", encoding="utf-8")
    assert carica_segreti(p) == {"TELEGRAM_TOKEN": "abc:DEF"}


def test_segreti_file_assente(tmp_path):
    assert carica_segreti(tmp_path / "manca.env") == {}


def test_ambiente_sovrascrive_il_file(tmp_path):
    """Su Azure endpoint, deployment e Telegram vengono dalle variabili d'ambiente dei lavori."""
    p = tmp_path / "allerta.json"
    salva_config(Config(canale="@prova"), p)
    cfg = carica_config(p, {"ALLERTA_AI_ENDPOINT": "https://x/", "ALLERTA_AI_DEPLOYMENT": "dep",
                            "ALLERTA_TELEGRAM": "off"})
    assert (cfg.ai_endpoint, cfg.ai_deployment) == ("https://x/", "dep")
    assert cfg.telegram is False and cfg.canale == "@prova"


def test_senza_ambiente_valori_del_file(tmp_path):
    p = tmp_path / "allerta.json"
    salva_config(Config(canale="@prova"), p)
    cfg = carica_config(p, {})
    assert (cfg.ai_endpoint, cfg.ai_deployment) == (None, "gpt-4.1-mini")
    assert cfg.telegram is True and cfg.canale == "@prova"
    assert carica_config(p, {"ALLERTA_TELEGRAM": "on"}).telegram is True


def test_valori_sconosciuti_errore(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        carica_config(tmp_path / "manca.json", {"ALLERTA_TELEGRAM": "forse"})


def test_chiavi_sconosciute_nel_file_ignorate(tmp_path):
    p = tmp_path / "allerta.json"
    p.write_text('{"canale": "@prova", "chiave_che_non_esiste": 1}', encoding="utf-8")
    assert carica_config(p) == Config(canale="@prova")


def test_segreti_da_ambiente_se_manca_il_file(tmp_path):
    assert carica_segreti(tmp_path / "manca.env", {"TELEGRAM_TOKEN": "t", "ALTRO": "x"}) == {"TELEGRAM_TOKEN": "t"}
    assert carica_segreti(tmp_path / "manca.env", {}) == {}


def test_segreti_il_file_vince(tmp_path):
    p = tmp_path / "segreti.env"
    p.write_text("TELEGRAM_TOKEN=dal-file\n", encoding="utf-8")
    assert carica_segreti(p, {"TELEGRAM_TOKEN": "da-ambiente"}) == {"TELEGRAM_TOKEN": "dal-file"}


def test_chat_admin_da_ambiente_vince_sul_file(tmp_path):
    p = tmp_path / "allerta.json"
    salva_config(Config(chat_utente=1), p)
    assert carica_config(p, {"ALLERTA_TELEGRAM_ADMIN_CHAT": "108"}).chat_utente == 108
    assert carica_config(p, {"ALLERTA_TELEGRAM_ADMIN_CHAT": "-1001"}).chat_utente == -1001


def test_chat_admin_non_numerica_e_un_errore(tmp_path):
    with pytest.raises(ValueError, match="ALLERTA_TELEGRAM_ADMIN_CHAT"):
        carica_config(tmp_path / "manca.json", {"ALLERTA_TELEGRAM_ADMIN_CHAT": "@utente"})


def test_config_dataset_on_off_e_valore_sbagliato(tmp_path):
    import pytest
    p = tmp_path / "manca.json"
    assert carica_config(p, {}).dataset is False and carica_config(p, {}).dataset_repo is None
    cfg = carica_config(p, {"ALLERTA_DATASET": "on", "ALLERTA_DATASET_REPO": "utente/dati"})
    assert cfg.dataset is True and cfg.dataset_repo == "utente/dati"
    assert carica_config(p, {"ALLERTA_DATASET": "off"}).dataset is False
    with pytest.raises(ValueError, match="ALLERTA_DATASET"):
        carica_config(p, {"ALLERTA_DATASET": "forse"})


def test_segreto_dataset_da_ambiente(tmp_path):
    assert carica_segreti(tmp_path / "manca.env", {"ALLERTA_DATASET_TOKEN": "t"}) == {"ALLERTA_DATASET_TOKEN": "t"}
    p = tmp_path / "segreti.env"
    p.write_text("TELEGRAM_TOKEN=a\nALLERTA_DATASET_TOKEN=b\n", encoding="utf-8")
    assert carica_segreti(p)["ALLERTA_DATASET_TOKEN"] == "b"
