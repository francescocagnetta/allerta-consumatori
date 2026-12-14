import json
from datetime import date as _date

import pytest

from allerta.schede import Fonte, Scheda, SchedaNonValida, carica_schede, norm_testo, riconosci

BASE = {
    "id": "listeria", "nome": "Listeria monocytogenes", "categoria": "batterio",
    "sinonimi": ["listeria"], "cos_e": "Un batterio.", "dove_si_trova": "Formaggi.", "effetti": "Listeriosi.",
    "quando_rischio": "Gravidanza.", "limite_legge": None,
    "fonti": [{"titolo": "EFSA", "url": "https://www.efsa.europa.eu/it/topics/topic/listeria"}],
    "verificata_il": "2026-10-18", "revisionata_da": None,
}


def _scrivi(tmp_path, dati, nome=None):
    p = tmp_path / f"{nome or dati.get('id', 'x')}.json"
    p.write_text(json.dumps(dati) if isinstance(dati, dict) else dati, encoding="utf-8")
    return p


def test_carica_scheda_valida(tmp_path):
    _scrivi(tmp_path, BASE)
    (s,) = carica_schede(tmp_path)
    assert s.id == "listeria" and s.fonti[0].url.startswith("https://") and not s.revisionata
    assert s.to_dict()["fonti"] == [{"titolo": "EFSA", "url": "https://www.efsa.europa.eu/it/topics/topic/listeria"}]


def test_scheda_revisionata(tmp_path):
    _scrivi(tmp_path, {**BASE, "revisionata_da": "Francesco"})
    assert carica_schede(tmp_path)[0].revisionata


def test_cartella_mancante(tmp_path):
    with pytest.raises(SchedaNonValida, match="non trovata"):
        carica_schede(tmp_path / "manca")


@pytest.mark.parametrize("guasto", [
    "{non json",
    {k: v for k, v in BASE.items() if k != "effetti"},
    {**BASE, "sinonimi": ["(aperta"]},
    {**BASE, "fonti": [{"titolo": "senza url", "url": "ftp://x"}]},
    {**BASE, "fonti": []},
    {**BASE, "categoria": "boh"},
    {**BASE, "id": "altro-id"},
    {**BASE, "sinonimi": "listeri"},
    {**BASE, "sinonimi": [""]},
    {**BASE, "allergeni": {"latte": "latte"}},
    {**BASE, "allergeni": {"latte": [" "]}},
])
def test_scheda_non_valida_rifiutata(tmp_path, guasto):
    _scrivi(tmp_path, guasto, nome="listeria")
    with pytest.raises(SchedaNonValida, match="listeria.json"):
        carica_schede(tmp_path)


def test_norm_testo():
    assert norm_testo("  Presenza di   ÈSCHERICHIA coli ") == "presenza di escherichia coli"


def _s(id_, sinonimi, allergeni=None, categoria="batterio"):
    return Scheda(id=id_, nome=id_, categoria=categoria, sinonimi=tuple(sinonimi), cos_e="x", dove_si_trova="x",
                  effetti="x", quando_rischio="x", limite_legge=None, fonti=(Fonte("t", "https://x"),),
                  verificata_il=_date(2026, 10, 18), revisionata_da=None, allergeni=allergeni or {})


SCHEDE = [
    _s("listeria", [r"listeri"]), _s("salmonella", [r"salmonell"]),
    _s("allergeni", [r"allergen", r"non dichiarat"], {"crostacei": (r"crostace", r"gamber"), "latte": (r"\blatte\b",)},
       categoria="allergene"),
]


def test_riconosce_un_agente():
    trovate, allergeni = riconosci("presenza di Listeria monocytogenes", SCHEDE)
    assert [s.id for s in trovate] == ["listeria"] and allergeni == []


def test_riconosce_piu_agenti():
    trovate, _ = riconosci("Presenza di SALMONELLA e di Listeria; salmonella spp.", SCHEDE)
    assert [s.id for s in trovate] == ["salmonella", "listeria"]   # nell'ordine in cui compaiono nel motivo


def test_allergeni_nominati():
    trovate, allergeni = riconosci("Errata etichettatura. Presenza allergene CROSTACEI.", SCHEDE)
    assert [s.id for s in trovate] == ["allergeni"] and allergeni == ["crostacei"]


def test_allergeni_solo_se_scheda_allergeni():
    trovate, allergeni = riconosci("per sospetto deterioramento del latte", SCHEDE)
    assert trovate == [] and allergeni == []


def test_motivo_vuoto():
    assert riconosci(None, SCHEDE) == ([], [])


def test_allergeni_solo_nel_contesto_del_problema():
    # "latte" fa parte del nome del prodotto, l'allergene non dichiarato sono i crostacei
    trovate, allergeni = riconosci("Mozzarella di latte vaccino. Presenza allergene CROSTACEI.", SCHEDE)
    assert [s.id for s in trovate] == ["allergeni"] and allergeni == ["crostacei"]
