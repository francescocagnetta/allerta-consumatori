from datetime import date

from allerta.episodi import raccogli_episodi
from allerta.models import ArchiveEntry

FISICO = "Richiamo per rischio fisico"


def _e(id_, giorno, titolo, marca="FRANCHI", cat=FISICO, mese=10):
    return ArchiveEntry(id=id_, slug=id_, titolo=titolo, marca=marca, data_pubblicazione=date(2026, mese, giorno),
                        motivo_categoria=cat, pdf_urls=(f"/{id_}.pdf",))


def _c(valore, stato="verificato"):
    return {"valore": valore, "stato": stato}


def _r(ids, giorno, titolo, marca="FRANCHI", cat=FISICO, lotto_stato="verificato", motivo="Corpo estraneo",
       avvertenze="Non consumare", avv_stato="verificato", mese=10):
    lotti = [_c("L1", lotto_stato)]
    pronto = lotto_stato == "verificato"
    return {"archive_ids": list(ids), "marca": marca, "prodotto": titolo, "motivo_categoria": cat,
            "data_pubblicazione": date(2026, mese, giorno).isoformat(), "lotti": lotti, "scadenze": [_c("2027-01-01")],
            "peso_volume": _c("250g"), "produttore": _c("P"), "sede_stabilimento": _c("S"), "motivo": _c(motivo),
            "avvertenze": _c(avvertenze, avv_stato), "note": [], "incompleto": False, "pronto": pronto}


def test_due_prodotti_stesso_giorno_un_episodio():
    avvisi = [_e("a", 2, "Salamella dolce"), _e("b", 2, "Salamella intera")]
    estr = [_r(["a"], 2, "Salamella dolce"), _r(["b"], 2, "Salamella intera")]
    (ep,) = raccogli_episodi(avvisi, estr)
    assert ep.stato == "pronto" and len(ep.prodotti) == 2 and ep.motivi == ()
    assert ep.chiave == "2026-10-02_franchi_fisico"
    assert ep.ids == ("a", "b")


def test_categoria_diversa_episodi_diversi():
    avvisi = [_e("a", 2, "Salame", cat="Richiamo per rischio chimico"),
              _e("b", 2, "Coppa", cat="Richiamo per rischio microbiologico")]
    estr = [_r(["a"], 2, "Salame", cat="Richiamo per rischio chimico"),
            _r(["b"], 2, "Coppa", cat="Richiamo per rischio microbiologico")]
    assert len(raccogli_episodi(avvisi, estr)) == 2


def test_prodotto_non_letto_episodio_in_attesa():
    avvisi = [_e("a", 2, "Salamella dolce"), _e("b", 2, "Salamella intera")]
    (ep,) = raccogli_episodi(avvisi, [_r(["a"], 2, "Salamella dolce")])
    assert ep.stato == "in_attesa"


def test_prodotto_non_pronto_tutto_da_controllare():
    avvisi = [_e("a", 2, "Salamella dolce"), _e("b", 2, "Salamella intera")]
    estr = [_r(["a"], 2, "Salamella dolce"), _r(["b"], 2, "Salamella intera", lotto_stato="da_verificare")]
    (ep,) = raccogli_episodi(avvisi, estr)
    assert ep.stato == "da_controllare"
    assert any("Salamella intera" in m for m in ep.motivi)


def test_avvertenze_non_verificate_da_controllare():
    (ep,) = raccogli_episodi([_e("a", 2, "Salamella")], [_r(["a"], 2, "Salamella", avv_stato="conflitto")])
    assert ep.stato == "da_controllare" and any("avvertenze da verificare" in m for m in ep.motivi)


def test_richiamo_incompleto_dice_perche_nel_controllo():
    r = {**_r(["a"], 2, "Salamella"), "note": ["l'allegato è la notifica RASFF, non il modulo del Ministero"],
         "incompleto": True, "pronto": False}
    (ep,) = raccogli_episodi([_e("a", 2, "Salamella")], [r])
    assert ep.stato == "da_controllare"
    assert "Salamella: l'allegato è la notifica RASFF, non il modulo del Ministero" in ep.motivi


def test_note_di_un_richiamo_completo_non_finiscono_nel_controllo():
    r = {**_r(["a"], 2, "Salamella", lotto_stato="da_verificare"), "note": ["marca diversa: archivio 'A', modulo 'B'"]}
    (ep,) = raccogli_episodi([_e("a", 2, "Salamella")], [r])
    assert not any("marca diversa" in m for m in ep.motivi)


def test_motivi_diversi_da_controllare():
    avvisi = [_e("a", 2, "Uno"), _e("b", 2, "Due")]
    diversi = [_r(["a"], 2, "Uno", motivo="Presenza di Listeria"), _r(["b"], 2, "Due", motivo="Presenza di vetro")]
    (ep,) = raccogli_episodi(avvisi, diversi)
    assert ep.stato == "da_controllare"
    uguali = [_r(["a"], 2, "Uno", motivo="Presenza di Listeria"), _r(["b"], 2, "Due", motivo="PRESENZA  DI LISTERIA")]
    (ep,) = raccogli_episodi(avvisi, uguali)
    assert ep.stato == "pronto"


def test_spazio_prima_della_virgola_non_rende_diverse_le_avvertenze():
    # Emmedue 26/10: "IL PRODOTTO , CHE" in un modulo e "IL PRODOTTO, CHE" nell'altro
    avvisi = [_e("a", 2, "Uno"), _e("b", 2, "Due")]
    estr = [_r(["a"], 2, "Uno", avvertenze="NON CONSUMARE IL PRODOTTO , CHE VA RESTITUITO"),
            _r(["b"], 2, "Due", avvertenze="NON CONSUMARE IL PRODOTTO, CHE VA RESTITUITO")]
    (ep,) = raccogli_episodi(avvisi, estr)
    assert ep.stato == "pronto" and ep.motivi == ()


def test_punto_finale_non_rende_diversi_motivo_e_avvertenze():
    # Poggino Salumi 18/11: "tel. 0761 353034" in un modulo e "tel. 0761 353034." nell'altro; il post toglie il punto
    avvisi = [_e("a", 2, "Uno"), _e("b", 2, "Due")]
    estr = [_r(["a"], 2, "Uno", motivo="Presenza di Salmonella", avvertenze="Non consumare. Per informazioni: tel. 0761"),
            _r(["b"], 2, "Due", motivo="Presenza di Salmonella. ", avvertenze="Non consumare. Per informazioni: tel. 0761.")]
    (ep,) = raccogli_episodi(avvisi, estr)
    assert ep.stato == "pronto" and ep.motivi == ()


def test_revoche_escluse():
    avvisi = [_e("r", 2, "Revocato", cat="Revoca per scadenza prodotto")]
    assert raccogli_episodi(avvisi, []) == []


def test_chiave_marchio_generico_usa_titolo():
    avvisi = [_e("v", 9, "Valtellina Casera DOP", marca="No brand", cat="Richiamo per rischio microbiologico")]
    (ep,) = raccogli_episodi(avvisi, [])
    assert "valtellina-casera-dop" in ep.chiave and ep.chiave.endswith("_microbiologico")


def test_dal_filtra_per_data():
    avvisi = [_e("a", 2, "Vecchio", mese=9), _e("b", 2, "Nuovo")]
    estr = [_r(["a"], 2, "Vecchio", mese=9), _r(["b"], 2, "Nuovo")]
    assert [e.chiave for e in raccogli_episodi(avvisi, estr, dal=date(2026, 10, 1))] == ["2026-10-02_franchi_fisico"]


def test_estrazione_parziale_del_prodotto_in_attesa():
    # tre avvisi dello stesso prodotto (tre lotti), estrazione salvata solo per due: non è pronto
    avvisi = [_e("a", 2, "Salamella"), _e("b", 2, "Salamella"), _e("c", 2, "Salamella")]
    (ep,) = raccogli_episodi(avvisi, [_r(["a", "b"], 2, "Salamella")])
    assert ep.stato == "in_attesa"


def test_estrazione_vecchia_superata_da_quella_completa():
    avvisi = [_e("a", 2, "Salamella"), _e("b", 2, "Salamella"), _e("c", 2, "Salamella")]
    vecchia, nuova = _r(["a", "c"], 2, "Salamella"), _r(["a", "b", "c"], 2, "Salamella")
    nuova["lotti"] = [_c("L1"), _c("L2"), _c("L3")]
    for estr in ([vecchia, nuova], [nuova, vecchia]):
        (ep,) = raccogli_episodi(avvisi, estr)
        assert ep.stato == "pronto" and len(ep.prodotti[0].richiamo["lotti"]) == 3


# ---------------- nome del prodotto: sito del Ministero o modulo ----------------
from allerta.generazione import impronta_dati  # noqa: E402


def _con_nome(r, nome, stato="verificato"):
    return {**r, "denominazione": _c(nome, stato)}


def test_titolo_rotto_sul_sito_usa_il_nome_del_modulo():
    r = _con_nome(_r(["t"], 21, "FILETTI DI TONNO SURGELAT\u00bf"), "FILETTI DI TONNO SURGELATO", "da_verificare")
    (ep,) = raccogli_episodi([_e("t", 21, "FILETTI DI TONNO SURGELAT\u00bf")], [r])
    assert ep.prodotti[0].titolo == "Filetti di tonno surgelato"
    assert ep.stato == "da_controllare"
    assert any("nome del prodotto da verificare" in m and "SURGELAT\u00bf" in m for m in ep.motivi)


def test_titolo_del_sito_che_non_e_il_prodotto_usa_il_nome_del_modulo():
    r = _con_nome(_r(["c"], 13, "Cooperlat Soc. Coop: Agr."), "Latte parzialmente scremato pastorizzato")
    (ep,) = raccogli_episodi([_e("c", 13, "Cooperlat Soc. Coop: Agr.")], [r])
    assert ep.prodotti[0].titolo == "Latte parzialmente scremato pastorizzato"
    assert ep.stato == "pronto"                    # nome ritrovato nel testo del PDF: niente controllo in più


def test_titolo_del_sito_simile_al_modulo_resta():
    r = _con_nome(_r(["h"], 24, "HAMBURGER DI BUFALO - 170g skin"), "Hamburger di bufalo", "da_verificare")
    (ep,) = raccogli_episodi([_e("h", 24, "HAMBURGER DI BUFALO - 170g skin")], [r])
    assert ep.prodotti[0].titolo == "HAMBURGER DI BUFALO - 170g skin" and ep.stato == "pronto"


def test_nome_del_modulo_non_cambia_le_decisioni_se_il_titolo_resta():
    # rileggere un richiamo (ora la lettura conserva anche il nome del modulo) non deve annullare conferme e scarti
    senza = _r(["h"], 24, "HAMBURGER DI BUFALO")
    (a,) = raccogli_episodi([_e("h", 24, "HAMBURGER DI BUFALO")], [senza])
    (b,) = raccogli_episodi([_e("h", 24, "HAMBURGER DI BUFALO")], [_con_nome(senza, "Hamburger di bufalo")])
    assert impronta_dati(a) == impronta_dati(b)
    (c,) = raccogli_episodi([_e("h", 24, "HAMBURGER DI BUFALO")], [_con_nome(senza, "Spiedini di pollo alla brace")])
    assert impronta_dati(c) != impronta_dati(a)


def test_maiuscole_normali_per_nome_e_marca():
    (ep,) = raccogli_episodi([_e("s", 2, "SALAMELLA DOLCE SOTTOVUOTO", marca="FRANCHI SALUMI")],
                             [_r(["s"], 2, "SALAMELLA DOLCE SOTTOVUOTO", marca="FRANCHI SALUMI")])
    assert ep.prodotti[0].titolo == "Salamella dolce sottovuoto" and ep.marca == "Franchi Salumi"
    assert ep.chiave == "2026-10-02_franchi-salumi_fisico"                 # la chiave non cambia


def test_maiuscole_del_nome_non_contano_nelle_impronte():
    import dataclasses
    r = _con_nome(_r(["t"], 21, "FILETTI DI TONNO SURGELAT¿"), "FILETTI DI TONNO SURGELATO", "da_verificare")
    (ep,) = raccogli_episodi([_e("t", 21, "FILETTI DI TONNO SURGELAT¿")], [r])
    assert ep.prodotti[0].titolo == "Filetti di tonno surgelato"
    maiuscolo = dataclasses.replace(ep, prodotti=tuple(dataclasses.replace(p, titolo=p.titolo.upper()) for p in ep.prodotti))
    assert impronta_dati(ep) == impronta_dati(maiuscolo)
