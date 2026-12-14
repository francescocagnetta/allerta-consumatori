from datetime import date

from allerta.models import ArchiveEntry
from allerta.schede import Fonte, Scheda
from allerta.statistiche import calcola_statistiche, scegli_statistiche

LISTERIA = Scheda(id="listeria", nome="Listeria", categoria="batterio", sinonimi=(r"listeri",), cos_e="x",
                  dove_si_trova="x", effetti="x", quando_rischio="x", limite_legge=None,
                  fonti=(Fonte("t", "https://x"),), verificata_il=date(2026, 10, 18), revisionata_da=None)


def _e(id_, giorno, mese=10, anno=2026, marca="Zeta", titolo="Formaggio", cat="Richiamo per rischio microbiologico"):
    return ArchiveEntry(id=id_, slug=id_, titolo=titolo, marca=marca, data_pubblicazione=date(anno, mese, giorno),
                        motivo_categoria=cat, pdf_urls=())


def _r(ids, giorno, marca="Zeta", titolo="Formaggio", motivo="Presenza di Listeria monocytogenes",
       cat="Richiamo per rischio microbiologico", mese=10):
    return {"archive_ids": list(ids), "marca": marca, "prodotto": titolo, "motivo_categoria": cat,
            "data_pubblicazione": date(2026, mese, giorno).isoformat(), "motivo": {"valore": motivo, "stato": "verificato"}}


AVVISI = [
    _e("a", 2, mese=1, marca="Zeta", titolo="Mozzarella"),
    _e("b", 5, mese=3, marca="Altro", titolo="Caffè macinato", cat="Richiamo per rischio chimico"),
    _e("c1", 9, marca="Zeta", titolo="Valtellina Casera DOP"), _e("c2", 9, marca="Zeta", titolo="Valtellina Casera DOP"),
    _e("c3", 9, marca="Zeta", titolo="Bitto DOP"),            # stesso giorno, marchio e categoria: stesso episodio di c
    _e("d", 12, marca="No Brand", titolo="Pecorino"),
    _e("r", 13, titolo="Revocato", cat="Revoca per scadenza prodotto"),
    _e("x", 14, titolo="Revocato anche questo", cat="Altro motivo di revoca"),
    _e("v", 1, mese=12, anno=2025, marca="Zeta", titolo="Ricotta"),
]


def _tipi(stats):
    return {s.tipo: s for s in stats}


def test_statistiche_complete():
    r = _r(["c1", "c2"], 9, titolo="Valtellina Casera DOP")
    estrazioni = [_r(["a"], 2, mese=1, titolo="Mozzarella"), r, _r(["c3"], 9, titolo="Bitto DOP")]
    t = _tipi(calcola_statistiche(r, AVVISI, estrazioni, [LISTERIA]))
    assert t["marchio"].testo == "è la 3ª volta in 12 mesi che il marchio Zeta ha richiami"   # v(12/2025), a, c
    assert t["agente"].testo == "almeno il 2° richiamo del 2026 per Listeria"               # a, c (c3 è lo stesso)
    # solo statistiche che dicono qualcosa sul richiamo: niente posizione nell'anno né quota della categoria
    assert set(t) == {"marchio", "agente"}


def test_marchio_generico_senza_statistica():
    for marca in ("No Brand", "no marchio"):
        avvisi = [_e("n1", 1, mese=5, marca=marca, titolo="Ricotta"), _e("n2", 12, marca=marca, titolo="Pecorino")]
        r = _r(["n2"], 12, marca=marca, titolo="Pecorino")
        assert "marchio" not in _tipi(calcola_statistiche(r, avvisi, [r], [LISTERIA]))


def test_primo_richiamo_dell_anno_senza_statistiche():
    avvisi = [_e("x", 3, mese=1, marca="Unica", titolo="Sapone")]
    r = _r(["x"], 3, mese=1, marca="Unica", titolo="Sapone", motivo="corpo estraneo")
    assert calcola_statistiche(r, avvisi, [r], [LISTERIA]) == []


def test_scegli_statistiche_priorita():
    r = _r(["c1", "c2"], 9, titolo="Valtellina Casera DOP")
    stats = calcola_statistiche(r, AVVISI, [_r(["a"], 2, mese=1, titolo="Mozzarella"), r], [LISTERIA])
    assert [s.tipo for s in scegli_statistiche(stats)] == ["agente", "marchio"]


def test_marchio_conta_giorni_diversi():
    # due prodotti dello stesso marchio richiamati lo stesso giorno sono un solo episodio
    avvisi = [_e("s1", 2, marca="Franchi", titolo="Salamella dolce"), _e("s2", 2, marca="Franchi", titolo="Salamella intera")]
    r = _r(["s1"], 2, marca="Franchi", titolo="Salamella dolce", motivo="corpo estraneo")
    assert "marchio" not in _tipi(calcola_statistiche(r, avvisi, [r], [LISTERIA]))


def test_piu_prodotti_dello_stesso_episodio_non_ripetono_l_agente():
    # 4 confezioni dello stesso richiamo (stesso giorno e marchio): è il primo episodio di Listeria, non il 4°
    avvisi = [_e(f"m{i}", 25, mese=9, marca="Maxi", titolo=f"Calamaro {i}") for i in range(4)]
    estrazioni = [_r([f"m{i}"], 25, mese=9, marca="Maxi", titolo=f"Calamaro {i}") for i in range(4)]
    for r in estrazioni:
        t = _tipi(calcola_statistiche(r, avvisi, estrazioni, [LISTERIA]))
        assert "agente" not in t


def test_marchi_diversi_lo_stesso_giorno_non_si_contano_a_vicenda():
    avvisi = [_e("p", 21, mese=9, marca="Probios", titolo="Mais"), _e("f", 21, mese=9, marca="Fior", titolo="Mais")]
    estrazioni = [_r(["p"], 21, mese=9, marca="Probios", titolo="Mais"), _r(["f"], 21, mese=9, marca="Fior", titolo="Mais")]
    for r in estrazioni:
        assert "agente" not in _tipi(calcola_statistiche(r, avvisi, estrazioni, [LISTERIA]))

