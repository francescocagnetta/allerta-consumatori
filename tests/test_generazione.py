import dataclasses
import json
import shutil
from pathlib import Path

import pytest

from allerta.generazione import Contesto, genera_episodio, impronta
from allerta.grafica import Grafica
from esempi import OCRA, ep, prodotto

FIX = Path(__file__).parent / "fixtures"
FILE_ATTESI = {"card_1_avviso.png", "card_2_approfondimento.png", "post_completo.txt", "post_instagram.txt",
               "didascalia_telegram.txt", "manifest.json"}


@pytest.fixture(scope="module")
def g():
    with Grafica() as gr:
        yield gr


@pytest.fixture
def ctx(tmp_path):
    avvisi_dir = tmp_path / "avvisi"
    avvisi_dir.mkdir()
    shutil.copy(FIX / "pdf" / "modulo_testo.pdf", avvisi_dir / "b1.pdf")
    e = ep()
    return Contesto(schede=[OCRA], avvisi=list(e.prodotti[0].avvisi), estrazioni=[e.prodotti[0].richiamo],
                    parole_vietate=["veleno"], cartella_avvisi=avvisi_dir)


def test_genera_tutti_i_file(tmp_path, ctx, g):
    esito = genera_episodio(ep(), ctx, tmp_path / "uscite", g)
    assert esito.stato == "pronto" and esito.motivi == ()
    assert {p.name for p in esito.cartella.iterdir()} == FILE_ATTESI
    m = json.loads((esito.cartella / "manifest.json").read_text(encoding="utf-8"))
    assert m["chiave"] == ep().chiave and m["ids"] == ["b1"] and m["approfondimento"] == "ocratossina-a"
    assert m["anteprima"] is False
    assert set(m["file"]) == FILE_ATTESI - {"manifest.json"}


def test_senza_scheda_revisionata_niente_card_2(tmp_path, ctx, g):
    ctx = dataclasses.replace(ctx, schede=[dataclasses.replace(OCRA, revisionata_da=None)])
    esito = genera_episodio(ep(), ctx, tmp_path / "uscite", g)
    assert not (esito.cartella / "card_2_approfondimento.png").exists()
    assert json.loads((esito.cartella / "manifest.json").read_text(encoding="utf-8"))["approfondimento"] is None


def test_anteprima_usa_scheda_non_revisionata(tmp_path, ctx, g):
    ctx = dataclasses.replace(ctx, schede=[dataclasses.replace(OCRA, revisionata_da=None)])
    esito = genera_episodio(ep(), ctx, tmp_path / "anteprime", g, anteprima=True)
    assert (esito.cartella / "card_2_approfondimento.png").exists()
    assert json.loads((esito.cartella / "manifest.json").read_text(encoding="utf-8"))["anteprima"] is True


def test_parola_vietata_da_controllare(tmp_path, ctx, g):
    esito = genera_episodio(ep(), dataclasses.replace(ctx, parole_vietate=["giralo"]), tmp_path / "uscite", g)
    assert esito.stato == "da_controllare" and esito.cartella is None
    assert any("giralo" in m for m in esito.motivi) and not (tmp_path / "uscite").exists()


def test_rigenerazione_sostituisce_la_cartella(tmp_path, ctx, g):
    prima = genera_episodio(ep(), ctx, tmp_path / "uscite", g)
    (prima.cartella / "estraneo.txt").write_text("x")
    dopo = genera_episodio(ep(), ctx, tmp_path / "uscite", g)
    assert dopo.cartella == prima.cartella and not (dopo.cartella / "estraneo.txt").exists()
    assert not any(p.name.endswith(".tmp") for p in (tmp_path / "uscite").iterdir())


def test_impronta_cambia_con_i_dati():
    assert impronta(ep(), OCRA, ()) == impronta(ep(), OCRA, ())
    assert impronta(ep(prodotto(lotti=("ALTRO",))), OCRA, ()) != impronta(ep(), OCRA, ())
    assert impronta(ep(), dataclasses.replace(OCRA, revisionata_da=None), ()) != impronta(ep(), OCRA, ())


def test_pdf_rovinato_nessuna_foto(tmp_path, ctx, g):
    (ctx.cartella_avvisi / "b1.pdf").write_bytes(b"%PDF-1.4 rotto")
    assert genera_episodio(ep(), ctx, tmp_path / "uscite", g).stato == "pronto"


def test_allergene_dal_motivo_nel_post(tmp_path, ctx, g):
    from allerta.schede import carica_schede
    p = prodotto()
    p.richiamo["motivo"] = {"valore": "Riscontrate tracce di proteine del latte non dichiarate", "stato": "verificato"}
    schede = carica_schede(Path(__file__).parent.parent / "schede")          # scheda allergeni revisionata
    esito = genera_episodio(ep(p), dataclasses.replace(ctx, schede=schede), tmp_path / "uscite", g)
    assert "in questo richiamo: latte." in (esito.cartella / "post_completo.txt").read_text(encoding="utf-8")


def test_scrive_didascalia_telegram(tmp_path, ctx, g):
    esito = genera_episodio(ep(), ctx, tmp_path / "uscite", g)
    d = (esito.cartella / "didascalia_telegram.txt").read_text(encoding="utf-8")
    assert d.startswith("⚠️ <b>Richiamo Bialetti: ") and "<code>LC5 BD149T</code>" in d


def test_didascalia_troppo_lunga_da_controllare(tmp_path, ctx, g):
    p = prodotto()
    p.richiamo["avvertenze"] = {"valore": "Avvertenza molto lunga. " * 46, "stato": "verificato"}
    esito = genera_episodio(ep(p), ctx, tmp_path / "uscite", g)
    assert esito.stato == "da_controllare" and any("1.024" in m for m in esito.motivi) and esito.cartella is None


def test_piu_di_10_immagini_da_controllare(tmp_path, ctx, g):
    tanti = ep(*[prodotto(f"Cornetto {i}", f"c{i}", (f"L{i}",)) for i in range(200)])   # card 1 + card 2 + 10 pagine
    esito = genera_episodio(tanti, ctx, tmp_path / "uscite", g)
    assert esito.stato == "da_controllare" and any("10 immagini" in m for m in esito.motivi)


def test_quattro_prodotti_che_non_ci_stanno_vanno_in_elenco(tmp_path, ctx, g, monkeypatch):
    from allerta.grafica import Grafica, TestoTroppoLungo
    normale = Grafica.card_avviso

    def piena(self, e, foto, anteprima=False, compatta=False):
        if not compatta:
            raise TestoTroppoLungo("card avviso")
        return normale(self, e, foto, anteprima, compatta=True)
    monkeypatch.setattr(Grafica, "card_avviso", piena)
    quattro = ep(*[prodotto(f"Sottolio numero {i}", f"s{i}", (f"L{i}",)) for i in range(4)])
    esito = genera_episodio(quattro, ctx, tmp_path / "uscite", g)
    assert esito.stato == "pronto" and (esito.cartella / "elenco_1.png").exists()
    uno = ep()
    monkeypatch.setattr(Grafica, "card_avviso", lambda *a, **k: (_ for _ in ()).throw(TestoTroppoLungo("card avviso")))
    assert genera_episodio(uno, ctx, tmp_path / "uscite2", g).stato == "da_controllare"
