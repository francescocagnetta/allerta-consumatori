from allerta.testi import data_mostrata, formato, parole_vietate_in
from allerta.testi import testi_post as componi_post   # "testi_post" verrebbe raccolto come test
from esempi import OCRA, TITOLO
from esempi import c as _c
from esempi import ep as _ep
from esempi import prodotto as _prodotto

POST_BIALETTI = f"""RICHIAMO – Bialetti: {TITOLO}

Riguarda solo:
• {TITOLO} (250 g) – lotto LC5 BD149T – scadenza 29/05/2027

Motivo: Livelli di ocratossina A sopra i limiti consentiti.
Avvertenze: Si invitano i clienti a non consumare il prodotto e restituirlo al punto vendita.

ℹ️ Ocratossina A – Una micotossina.
Dove si trova: Caffè.
Limite 3 µg/kg.

Produttore: Bialetti Industrie S.p.A – Via Fogliano, 1 25030 Coccaglio
Fonte: Ministero della Salute, avviso pubblicato il 13 ottobre 2026.
Avviso ufficiale: https://www.salute.gov.it/new/sites/default/files/b1.pdf

L'avviso riguarda solo i lotti indicati.
Giralo a chi potrebbe averlo in casa.

#richiamoalimentare #sicurezzaalimentare #Bialetti"""


def test_data_mostrata():
    assert data_mostrata("2027-05-29") == "29/05/2027"


def test_scadenza_senza_anno_mostrata_come_stampata():
    assert data_mostrata("14 OTT") == "14 OTT"


def test_formato():
    assert formato("250g") == "250 g" and formato("1 kg") == "1 kg"


def test_post_completo_bialetti():
    assert componi_post(_ep(), OCRA, ())["post_completo"] == POST_BIALETTI


def test_post_piu_prodotti_una_riga_ciascuno():
    ep = _ep(_prodotto("Salamella dolce", "s1", ("A1",)), _prodotto("Salamella intera", "s2", ("A2",)))
    t = componi_post(ep, None, ())["post_completo"]
    assert t.startswith("RICHIAMO – Bialetti: 2 prodotti\n")
    assert "• Salamella dolce (250 g) – lotto A1 – scadenza 29/05/2027" in t
    assert "• Salamella intera (250 g) – lotto A2 – scadenza 29/05/2027" in t
    assert t.count("Avviso ufficiale:") == 2 and "ℹ️" not in t


def test_formato_non_verificato_omesso():
    t = componi_post(_ep(_prodotto(peso=_c("250g", "da_verificare"))), None, ())["post_completo"]
    assert f"• {TITOLO} – lotto" in t and "(250 g)" not in t


def test_instagram_sopra_2200_usa_elenco_nelle_immagini():
    ep = _ep(*[_prodotto(f"Cornetto farcito numero {i} con crema", f"c{i}", (f"L{i}ABCDEF",)) for i in range(60)])
    t = componi_post(ep, None, ())
    assert len(t["post_instagram"]) <= 2200 and "Elenco completo nelle immagini." in t["post_instagram"]
    assert "Avviso ufficiale" not in t["post_instagram"] and "L59ABCDEF" in t["post_completo"]


def test_marchio_generico_senza_hashtag():
    ep = _ep(_prodotto(marca="No brand"), marca="No brand")
    t = componi_post(ep, None, ())
    assert t["post_completo"].endswith("#richiamoalimentare #sicurezzaalimentare")


def test_parole_vietate_esenti_i_testi_ufficiali():
    assert parole_vietate_in("Attenzione: è un veleno!", ["veleno"], []) == ["veleno"]
    assert parole_vietate_in("Motivo: presenza di veleno per topi.", ["veleno"], ["presenza di veleno per topi"]) == []
    assert parole_vietate_in("Nessuno è al sicuro", ["nessuno e al sicuro"], []) == ["nessuno e al sicuro"]
    assert parole_vietate_in("velenosamente", ["veleno"], []) == []      # solo parole intere


def test_data_solo_mese_anno():
    # "FEBBRAIO 2027" normalizzata in "2027-02" (tappa 1)
    assert data_mostrata("2027-02") == "02/2027"


def test_data_con_articolo():
    from allerta.testi import data_con_articolo
    assert data_con_articolo("2026-10-13") == "il 13 ottobre 2026"
    assert data_con_articolo("2026-10-08") == "l'8 ottobre 2026" and data_con_articolo("2026-10-11") == "l'11 ottobre 2026"
    assert data_con_articolo("2026-10-01") == "il 1° ottobre 2026"


def test_marchio_generico_non_mostrato_come_marca():
    e = _ep(_prodotto("Valtellina Casera DOP", marca="No brand"), marca="No brand")
    t = componi_post(e, None, ())
    assert t["post_completo"].startswith("RICHIAMO – Valtellina Casera DOP\n") and "No brand" not in t["post_instagram"]


def test_campo_mancante_non_manda_in_errore():
    p = _prodotto()
    p.richiamo["avvertenze"] = {"valore": None, "stato": "mancante"}
    assert "Avvertenze: ." in componi_post(_ep(p), None, ())["post_completo"]      # solo in anteprima


def test_allergene_nominato_nel_post():
    t = componi_post(_ep(), OCRA, (), allergeni=("latte",))["post_completo"]
    assert "Allergene non dichiarato in questo richiamo: latte." in t
    due = componi_post(_ep(), OCRA, (), allergeni=("latte", "soia"))["post_completo"]
    assert "Allergeni non dichiarati in questo richiamo: latte, soia." in due
    assert "in questo richiamo" not in componi_post(_ep(), OCRA, ())["post_completo"]


def test_formato_non_ripetuto_se_gia_nel_titolo():
    t = componi_post(_ep(_prodotto("Snack Sticks (Fuet/Chorizo), 80g", peso=_c("80g"))), None, ())["post_completo"]
    assert "• Snack Sticks (Fuet/Chorizo), 80g – lotto" in t and "(80 g)" not in t


# ---------------- didascalia Telegram ----------------
from allerta.testi import didascalia_telegram, lunghezza_telegram  # noqa: E402
from allerta.testi import testo_visibile as visibile  # noqa: E402 ("test..." verrebbe raccolto come test)


def test_didascalia_bialetti_completa():
    d = didascalia_telegram(_ep(), OCRA, ("almeno il 2° richiamo del 2026 per Ocratossina A",))
    assert d == f"""⚠️ <b>Richiamo Bialetti: {TITOLO} (250 g)</b>
<i>Ocratossina A</i>

🔢 Lotto <code>LC5 BD149T</code>
📅 Scadenza 29/05/2027

<b>Motivo:</b> Livelli di ocratossina A sopra i limiti consentiti.
<b>Cosa fare:</b> Si invitano i clienti a non consumare il prodotto e restituirlo al punto vendita.

📊 Almeno il 2° richiamo del 2026 per Ocratossina A.

📄 <a href="https://www.salute.gov.it/new/sites/default/files/b1.pdf">Avviso ufficiale del Ministero</a> · 13/10/2026
<i>Riguarda solo i lotti indicati. Giralo a chi potrebbe averlo in casa.</i>
#richiamoalimentare #Bialetti"""
    assert lunghezza_telegram(visibile(d)) <= 1024


def test_didascalia_allergene_nel_titolo():
    d = didascalia_telegram(_ep(), OCRA, (), allergeni=("latte",))
    assert d.split("\n")[1] == "<i>Latte non dichiarato</i>"
    due = didascalia_telegram(_ep(), OCRA, (), allergeni=("latte", "soia"))
    assert due.split("\n")[1] == "<i>Latte e soia non dichiarati</i>"
    assert didascalia_telegram(_ep(), None, ()).split("\n")[1] == ""        # senza scheda nessuna riga del motivo


def test_didascalia_protegge_i_caratteri_speciali():
    d = didascalia_telegram(_ep(_prodotto("Snack <Fuet> & Chorizo")), None, ())
    assert "Snack &lt;Fuet&gt; &amp; Chorizo" in d and "<Fuet>" not in d
    assert "Snack <Fuet> & Chorizo" in visibile(d)


def test_testo_visibile_senza_tag_e_senza_indirizzi():
    assert visibile('<b>a &amp; b</b> <a href="https://x.it/lungo.pdf">PDF</a>') == "a & b PDF"


def test_didascalia_piu_prodotti_un_blocco_ciascuno():
    ep = _ep(_prodotto("Cornetto alla crema", "c1", ("L1", "L9")), _prodotto("Cornetto al cacao", "c2", ("L2",)))
    d = didascalia_telegram(ep, None, ())
    assert d.startswith("⚠️ <b>Richiamo Bialetti: 2 prodotti</b>")
    assert "Cornetto alla crema (250 g)\n🔢 Lotto <code>L1</code> · <code>L9</code>\n📅 Scadenza" in d
    assert "\n\nCornetto al cacao (250 g)\n🔢 Lotto <code>L2</code>" in d


def test_didascalia_elenco_lungo_va_nelle_immagini():
    ep = _ep(*[_prodotto(f"Cornetto farcito numero {i}", f"c{i}", (f"L{i}ABC",)) for i in range(60)])
    d = didascalia_telegram(ep, None, ())
    assert "<b>Richiamo Bialetti: 60 prodotti</b>" in d and "📋 Elenco completo nelle immagini." in d
    assert "L59ABC" not in d and lunghezza_telegram(visibile(d)) <= 1024


def test_didascalia_avvertenze_lunghissime_none():
    p = _prodotto()
    p.richiamo["avvertenze"] = _c("Avvertenza molto lunga. " * 46)
    assert didascalia_telegram(_ep(p), OCRA, ()) is None


def test_didascalia_facoltativi_in_ordine():
    # un facoltativo compare solo se ci sono tutti quelli prima di lui (statistica, giralo, hashtag);
    # la nota sui lotti e l'allergene nel titolo ci sono sempre
    voci = ["📊", "Giralo", "#richiamoalimentare"]
    visti = set()
    for n in range(0, 900, 7):
        p = _prodotto()
        p.richiamo["avvertenze"] = _c("x" * n)
        d = didascalia_telegram(_ep(p), OCRA, ("una statistica",), allergeni=("latte",))
        if d is None:
            continue
        assert "<i>Latte non dichiarato</i>" in d and "Riguarda solo i lotti indicati." in d
        presenti = [v in d for v in voci]
        assert presenti == sorted(presenti, reverse=True), (n, presenti)
        visti.add(sum(presenti))
    assert {0, 1, 3} <= visti                       # casi con nessuno, solo la statistica, tutti


def test_lunghezza_utf16():
    assert lunghezza_telegram("📊") == 2 and lunghezza_telegram("àb") == 2


def test_motivo_e_cosa_fare_tutti_maiuscoli_diventano_frasi():
    p = _prodotto()
    p.richiamo["motivo"] = _c("PRESENZA DI SALMONELLA SPP")
    p.richiamo["avvertenze"] = _c("NON CONSUMARE IL PRODOTTO. RESTITUIRE AL PUNTO VENDITA")
    d = didascalia_telegram(_ep(p), None, ())
    assert "<b>Motivo:</b> Presenza di Salmonella spp." in d
    assert "<b>Cosa fare:</b> Non consumare il prodotto. Restituire al punto vendita." in d


def test_niente_spazio_prima_della_punteggiatura():
    p = _prodotto()
    p.richiamo["avvertenze"] = _c("NON CONSUMARE IL PRODOTTO , CHE VA RESTITUITO ; GRAZIE")
    d = didascalia_telegram(_ep(p), None, ())
    assert "<b>Cosa fare:</b> Non consumare il prodotto, che va restituito; grazie." in d


def _con_intervallo():
    p = _prodotto(scadenze=("2026-10-26", "2026-11-11"))
    p.richiamo["scadenze"][0]["intervallo"], p.richiamo["scadenze"][1]["intervallo"] = "dal", "al"
    return p


def test_scadenza_intervallo_nel_post():
    ep = _ep(_con_intervallo())
    assert "📅 Scadenza dal 26/10/2026 al 11/11/2026" in didascalia_telegram(ep, None, ())
    assert "scadenza dal 26/10/2026 al 11/11/2026" in componi_post(ep, None, ())["post_completo"]
