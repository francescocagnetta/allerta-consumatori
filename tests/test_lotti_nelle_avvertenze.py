"""Caselle lotto e scadenza che rimandano alle avvertenze ("LOTTI VARI - VEDI SOTTO", "VEDI SOTTO") e l'elenco
lotto + TMC scritto lì (Candyness, Candy poke e Candyness mix 450ml, 23/11/2026)."""
from datetime import date

from allerta.models import ArchiveEntry, PdfContent, Stato, VisionFields
from allerta.reconcile import riconcilia

ENTRY = ArchiveEntry(id="id1", slug="candy-poke", titolo="CANDY POKE", marca="CANDYNESS SRL",
                     data_pubblicazione=date(2026, 11, 23), motivo_categoria="Altro motivo di richiamo",
                     pdf_urls=("/a.pdf",))

FRASE = ("SI COMUNICA AI CLIENTI CHE AVESSERO GIA ACQUISTATO IL PRODOTTO DI CONSIDERARE TALI INFORMAZIONI AL FINE "
         "DEL CONSUMO.")
ELENCO = ("LOTTI (L0462026 TMC 31/03/2027- L0662026 TMC 08/08/2027 - L0952026 TMC 19/09/2027 - L1182026 TMC "
          "17/10/2027 - L1302026 TMC 16/11/2027 - L1482026 TMC 18/12/2027- L1642026 TMC 10/01/2028- L1842026 TMC "
          "21/01/2028- L1922026 TMC 05/02/2028).")
AVVERTENZE = f"{FRASE} {ELENCO}"

LOTTI = ["L0462026", "L0662026", "L0952026", "L1182026", "L1302026", "L1482026", "L1642026", "L1842026", "L1922026"]
SCADENZE = ["2027-03-31", "2027-08-08", "2027-09-19", "2027-10-17", "2027-11-16", "2027-12-18", "2028-01-10",
            "2028-01-21", "2028-02-05"]


def _testo(avvertenze: str) -> str:
    """Il testo del PDF come lo estrae pypdf: etichette del modulo, poi i valori, le avvertenze su più righe."""
    a_capo = avvertenze.replace("TALI ", "TALI \n", 1).replace("2027- L0662026", "2027- L0662026\n", 1)
    return ("Data: \nDenominazione di vendita: \nMarchio del prodotto: \nAvvertenze: \nLotto di produzione: \n"
            "Data di scadenza o termine minimo di conservazione: \nRICHIAMO \n20/11/2026 \nCANDY POKE \nCANDYNESS \n"
            f"{a_capo} \nCANDYNESS SRL \nCANDYNESS \nLOTTI VARI - VEDI SOTTO \nCANDYNESS SRL \nVEDI SOTTO \n260GR \n"
            "ETICHETTA INGREDIENTI NON CONFORME \nBRESCIA - VIA LUIGI ABBIATI, 30B \n")


def _pdf(avvertenze: str = AVVERTENZE, kind: str = "text") -> PdfContent:
    return PdfContent(kind=kind, form_values=(), text=_testo(avvertenze), pagine_jpg=(b"x",))


def _visto(avvertenze: str = AVVERTENZE, lotti=("LOTTI VARI - VEDI SOTTO",), scadenze=("VEDI SOTTO",)):
    return VisionFields(tipo_avviso="richiamo", marchio="CANDYNESS", denominazione="CANDY POKE", lotti=lotti,
                        scadenze=scadenze, peso_volume="260GR", produttore="CANDYNESS SRL",
                        sede_stabilimento="BRESCIA - VIA LUIGI ABBIATI, 30B",
                        motivo="ETICHETTA INGREDIENTI NON CONFORME", avvertenze=avvertenze, data_modulo="20/11/2026")


def test_lotti_e_scadenze_presi_dall_elenco_nelle_avvertenze():
    r = riconcilia(ENTRY, _pdf(), _visto())
    assert [(c.valore, c.stato) for c in r.lotti] == [(x, Stato.VERIFICATO) for x in LOTTI]
    assert [(c.valore, c.stato) for c in r.scadenze] == [(x, Stato.VERIFICATO) for x in SCADENZE]
    assert r.pronto


def test_avvertenze_senza_l_elenco_dei_lotti():
    r = riconcilia(ENTRY, _pdf(), _visto())
    assert (r.avvertenze.valore, r.avvertenze.stato) == (FRASE, Stato.VERIFICATO)
    assert not any("non è una data" in n for n in r.note)


def test_elenco_con_etichetta_elenco_lotti():
    avv = AVVERTENZE.replace("LOTTI (", "ELENCO LOTTI (")
    r = riconcilia(ENTRY, _pdf(avv), _visto(avv))
    assert [c.valore for c in r.lotti] == LOTTI
    assert r.avvertenze.valore == FRASE


def test_voce_scritta_diversamente_lascia_tutto_com_era():
    """Un lotto con uno spazio dentro ("L 0662026") non si legge come voce intera: niente pezzi di codice e
    niente elenco a metà (un lotto perso è peggio di un controllo in più)."""
    avv = AVVERTENZE.replace("L0662026", "L 0662026")
    r = riconcilia(ENTRY, _pdf(avv), _visto(avv))
    assert [c.valore for c in r.lotti] == ["VARI - VEDI SOTTO"]
    assert r.scadenze == []
    assert r.avvertenze.valore == avv
    assert not r.pronto


def test_lotto_senza_scadenza_in_fondo_lascia_tutto_com_era():
    avv = AVVERTENZE.replace("05/02/2028).", "05/02/2028 - L2002026).")
    r = riconcilia(ENTRY, _pdf(avv), _visto(avv))
    assert [c.valore for c in r.lotti] == ["VARI - VEDI SOTTO"]
    assert not r.pronto


def test_casella_lotto_compilata_non_usa_le_avvertenze():
    r = riconcilia(ENTRY, _pdf(), _visto(lotti=("L0462026",), scadenze=("31/03/2027",)))
    assert [c.valore for c in r.lotti] == ["L0462026"]
    assert r.avvertenze.valore == AVVERTENZE


def test_scansione_resta_da_verificare():
    r = riconcilia(ENTRY, _pdf(kind="image"), _visto())
    assert [c.valore for c in r.lotti] == LOTTI
    assert {c.stato for c in r.lotti + r.scadenze} == {Stato.DA_VERIFICARE}
    assert not r.pronto


def test_scadenza_uguale_alla_data_del_modulo_da_verificare():
    avv = AVVERTENZE.replace("31/03/2027", "20/11/2026")
    r = riconcilia(ENTRY, _pdf(avv), _visto(avv))
    assert (r.scadenze[0].valore, r.scadenze[0].stato) == ("2026-11-20", Stato.DA_VERIFICARE)
    assert not r.pronto


def test_avvertenze_lette_male_nessuna_estrazione():
    """Le avvertenze lette non sono nel testo del PDF (CONFLITTO): l'elenco non si usa."""
    r = riconcilia(ENTRY, _pdf(), _visto(AVVERTENZE.replace("L0952026", "L0952028")))
    assert [c.valore for c in r.lotti] == ["VARI - VEDI SOTTO"]
    assert not r.pronto


# ---- gpt-4.1-mini prende già i lotti dall'elenco nelle avvertenze (prova del 24/11/2026) ----
DATE_LETTE = ("31/03/2027", "08/08/2027", "19/09/2027", "17/10/2027", "16/11/2027", "18/12/2027", "10/01/2028",
              "21/01/2028", "05/02/2028")


def test_lotti_gia_presi_dall_elenco():
    r = riconcilia(ENTRY, _pdf(), _visto(lotti=tuple(LOTTI), scadenze=DATE_LETTE))
    assert [(c.valore, c.stato) for c in r.lotti] == [(x, Stato.VERIFICATO) for x in LOTTI]
    assert [(c.valore, c.stato) for c in r.scadenze] == [(x, Stato.VERIFICATO) for x in SCADENZE]
    assert r.avvertenze.valore == FRASE and r.pronto
    r = riconcilia(ENTRY, _pdf(), _visto(lotti=tuple(LOTTI), scadenze=("VEDI SOTTO",)))
    assert [c.valore for c in r.scadenze] == SCADENZE and r.pronto


def test_lotti_diversi_dall_elenco_nessuna_estrazione():
    letti = tuple(LOTTI[:1] + ["L0662027"] + LOTTI[2:])
    r = riconcilia(ENTRY, _pdf(), _visto(lotti=letti, scadenze=DATE_LETTE))
    assert r.avvertenze.valore == AVVERTENZE and not r.pronto


def test_scadenze_diverse_dall_elenco_nessuna_estrazione():
    date = ("31/03/2027",) + DATE_LETTE[2:] + ("08/08/2027",)
    r = riconcilia(ENTRY, _pdf(), _visto(lotti=tuple(LOTTI), scadenze=date))
    assert r.avvertenze.valore == AVVERTENZE
