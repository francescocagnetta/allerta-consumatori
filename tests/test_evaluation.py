from allerta.evaluation import confronta, leggi_golden, riepilogo


def _estratto(lotti, scadenze):
    return {"lotti": [{"valore": v, "stato": s} for v, s in lotti],
            "scadenze": [{"valore": v, "stato": s} for v, s in scadenze]}


def test_confronto_e_riepilogo():
    est = _estratto([("LC5 BD149T", "verificato"), ("XX1", "verificato")],
                    [("2027-05-29", "verificato")])
    esiti = confronta("k", est, lotti_attesi=["LC5BD149T", "L2"], scadenze_attese=["29/05/2027"])
    # LC5 BD149T ok; L2 non estratto (segnalato: richiamo non "pronto"); XX1 inventato e "verificato" → silenzioso
    assert riepilogo(esiti) == {"totale": 4, "corretti": 2, "segnalati": 1, "errori_silenziosi": 1}


def test_valore_dubbio_sbagliato_non_e_silenzioso():
    est = _estratto([("A-269-E", "da_verificare")], [("2026-10-31", "da_verificare")])
    r = riepilogo(confronta("k", est, ["A-269-F"], ["31/10/26"]))
    # A-269-F atteso ma assente + A-269-E estratto in più (dubbio): 2 segnalati, nessuno silenzioso
    assert r == {"totale": 3, "corretti": 1, "segnalati": 2, "errori_silenziosi": 0}


def test_lotto_mancante_in_richiamo_pronto_e_silenzioso():
    est = _estratto([("L1", "verificato")], [("2026-11-01", "verificato")])
    est["pronto"] = True
    r = riepilogo(confronta("k", est, ["L1", "L2"], ["2026-11-01"]))
    assert r["errori_silenziosi"] == 1


def test_leggi_golden(tmp_path):
    p = tmp_path / "g.csv"
    p.write_text("chiave;marca;prodotto;lotti;scadenze;immagini\n"
                 "a|b;Bialetti;Moka;LC5 BD149T | LC5 BD150T;29-05-2027;x.jpg\n"
                 "c;X;Y;;;y.jpg\n", encoding="utf-8")
    assert leggi_golden(p) == [{"chiave": "a|b", "lotti": ["LC5 BD149T", "LC5 BD150T"], "scadenze": ["29-05-2027"]}]


def test_valuta_golden_salta_chiavi_sconosciute(tmp_path):
    from allerta.evaluation import valuta_golden
    esiti, avvisi = valuta_golden([{"chiave": "manca", "lotti": ["L1"], "scadenze": []}], {}, tmp_path,
                                  lambda e, p: None)
    assert esiti == [] and any("manca" in a for a in avvisi)
