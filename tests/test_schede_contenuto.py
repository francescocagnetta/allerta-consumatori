import json
from pathlib import Path

from allerta.schede import carica_schede, riconosci

RADICE = Path(__file__).parent.parent
ATTESE = {"listeria", "salmonella", "escherichia-coli-stec", "botulino", "norovirus-epatite-a", "ocratossina-a",
          "aflatossine", "alcaloidi-tropanici", "istamina", "mercurio", "cadmio", "ossido-di-etilene",
          "residui-antimicrobici", "allergeni", "corpi-estranei", "migrazione-materiali", "deterioramento",
          "etichettatura"}


def test_tutte_le_schede_presenti_e_valide():
    schede = carica_schede(RADICE / "schede")
    assert {s.id for s in schede} == ATTESE


def test_allergeni_di_legge():
    (s,) = [s for s in carica_schede(RADICE / "schede") if s.id == "allergeni"]
    assert len(s.allergeni) == 14


def test_motivi_reali_e_sonde_riconosciuti_esattamente():
    # motivi reali dell'archivio più sonde contro i falsi positivi (nome del prodotto, "etichetta", "TMC"...)
    schede = carica_schede(RADICE / "schede")
    attesi = json.loads((RADICE / "tests/fixtures/motivi_reali.json").read_text(encoding="utf-8"))
    sbagliati = {}
    for motivo, atteso in attesi.items():
        trovate, allergeni = riconosci(motivo, schede)
        ottenuto = {"schede": [s.id for s in trovate], "allergeni": allergeni}
        if ottenuto != atteso:
            sbagliati[motivo] = ottenuto
    assert sbagliati == {}
