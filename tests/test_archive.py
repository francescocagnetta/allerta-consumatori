from datetime import date
from allerta.archive import parse_nodes, raggruppa, unisci
from allerta.models import Campo, Richiamo, Stato


def _node(id_, titolo, data, marca="No Brand", motivo="Richiamo per rischio microbiologico", dep=False, pdf=True):
    files = [{"filemime": "application/pdf", "url": f"/sites/default/files/{id_}.pdf"}] if pdf else []
    return {"id": id_, "path": {"alias": f"/ext-avviso-sicurezza-alimentare/{id_}"}, "title": titolo,
            "dataPubblicazione": data, "field_marca": marca, "field_depubblicato": dep,
            "relationships": {"field_file_allegato": files, "field_motivo_segnalazione": {"name": motivo}}}


def test_parse_nodes_campi_e_filtri():
    nodes = [
        _node("a", "Valtellina Casera DOP", "09/10/2026"),
        _node("b", "Vecchio", "01/01/2020", dep=True),               # depubblicato → escluso
        {"id": "c", "path": {"alias": "/x/c"}, "title": "Senza data"},  # senza data → escluso
        _node("d", "Senza PDF", "10/10/2026", pdf=False),
    ]
    entries = parse_nodes(nodes)
    assert [e.id for e in entries] == ["a", "d"]
    a = entries[0]
    assert a.slug == "a" and a.data_pubblicazione == date(2026, 10, 9)
    assert a.pdf_urls == ("/sites/default/files/a.pdf",)
    assert entries[1].pdf_urls == ()


def test_parse_nodes_salta_date_malformate():
    assert parse_nodes([_node("a", "X", "2026-10-09")]) == []


def test_raggruppa_stesso_prodotto_stesso_giorno():
    e = parse_nodes([
        _node("a", "Valtellina Casera DOP", "09/10/2026", marca="No Brand"),
        _node("b", "Valtellina  casera DOP", "09/10/2026", marca="No brand"),
        _node("c", "Valtellina Casera DOP", "10/10/2026", marca="No Brand"),
        _node("d", "Altro", "09/10/2026"),
    ])
    gruppi = raggruppa(e)
    assert [[x.id for x in g] for g in gruppi] == [["a", "b"], ["c"], ["d"]]


def _r(ids, lotti, nota=None):
    v = Campo("x", Stato.VERIFICATO)
    return Richiamo(archive_ids=ids, marca="M", prodotto="P", data_pubblicazione=date(2026, 10, 9),
                    motivo_categoria="c", tipo_avviso="richiamo", pdf_kind="text",
                    lotti=[Campo(l, Stato.VERIFICATO) for l in lotti], scadenze=[Campo("2026-11-01", Stato.VERIFICATO)],
                    peso_volume=v, produttore=v, sede_stabilimento=v, motivo=v, avvertenze=v,
                    note=[nota] if nota else [])


def test_unisci_lotti_senza_doppioni():
    r = unisci([_r(("a",), ["L1", "L2"], "n1"), _r(("b",), ["l1 ", "L3"], "n2")])
    assert r.archive_ids == ("a", "b")
    assert [c.valore for c in r.lotti] == ["L1", "L2", "L3"]
    assert [c.valore for c in r.scadenze] == ["2026-11-01"]
    assert r.note == ["n1", "n2"]


def test_unisci_con_avviso_incompleto_non_pronto():
    from dataclasses import replace
    ok, vuoto = _r(("a",), ["L1"]), replace(_r(("b",), []), incompleto=True)
    assert not unisci([ok, vuoto]).pronto
    assert not unisci([vuoto, ok]).pronto


def test_parse_nodes_salta_nodi_senza_id_o_percorso():
    nodes = [_node("a", "X", "09/10/2026"), {"title": "rotto", "dataPubblicazione": "09/10/2026"}]
    assert [e.id for e in parse_nodes(nodes)] == ["a"]


def test_unisci_prende_tipo_pdf_da_un_avviso_letto():
    from dataclasses import replace
    vuoto = replace(_r(("b",), []), pdf_kind="assente", tipo_avviso="sconosciuto", incompleto=True)
    r = unisci([vuoto, _r(("a",), ["L1"])])
    assert r.pdf_kind == "text" and r.tipo_avviso == "richiamo"


def test_parse_nodes_tiene_il_percorso():
    node = _node("a", "Richiamo X", "09/10/2026")
    node["path"]["alias"] = "/it/avvisi/avvisi-e-richiami-di-prodotti-alimentari/richiamo-x/"
    e = parse_nodes([node])[0]
    assert e.percorso == "/it/avvisi/avvisi-e-richiami-di-prodotti-alimentari/richiamo-x"
    assert e.slug == "richiamo-x"
    assert e.url_pagina == "https://www.salute.gov.it/new/it/avvisi/avvisi-e-richiami-di-prodotti-alimentari/richiamo-x"

def test_parse_nodes_alias_radice_da_percorso_vuoto():
    node = _node("a", "Richiamo Y", "09/10/2026")
    node["path"]["alias"] = "/"
    e = parse_nodes([node])[0]
    assert e.percorso == ""
    assert e.slug == ""
    assert e.url_pagina == ""
