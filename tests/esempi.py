"""Episodi di esempio per i test della tappa 3 (dati del richiamo Bialetti della prova approvata)."""
from datetime import date

from allerta.episodi import Episodio, Prodotto
from allerta.models import ArchiveEntry
from allerta.schede import Fonte, Scheda

OCRA = Scheda(id="ocratossina-a", nome="Ocratossina A", categoria="micotossina", sinonimi=(r"ocratossin",),
              cos_e="Una micotossina.", dove_si_trova="Caffè.", effetti="Reni.", quando_rischio="Nel tempo.",
              limite_legge="Limite 3 µg/kg.", fonti=(Fonte("t", "https://x"),), verificata_il=date(2026, 10, 18),
              revisionata_da="Francesco")
TITOLO = "Perfetto moka macinato aromatizzato al caramello"


def c(v, stato="verificato"):
    return {"valore": v, "stato": stato}


def prodotto(titolo=TITOLO, id_="b1", lotti=("LC5 BD149T",), scadenze=("2027-05-29",), peso=c("250g"),
              marca="Bialetti"):
    e = ArchiveEntry(id=id_, slug=id_, titolo=titolo, marca=marca, data_pubblicazione=date(2026, 10, 13),
                     motivo_categoria="Richiamo per rischio chimico", pdf_urls=(f"/sites/default/files/{id_}.pdf",))
    r = {"archive_ids": [id_], "marca": marca, "prodotto": titolo, "data_pubblicazione": "2026-10-13",
         "motivo_categoria": "Richiamo per rischio chimico", "lotti": [c(x) for x in lotti],
         "scadenze": [c(x) for x in scadenze], "peso_volume": peso, "produttore": c("Bialetti Industrie S.p.A"),
         "sede_stabilimento": c("Via Fogliano, 1 25030 Coccaglio"),
         "motivo": c("Livelli di ocratossina A sopra i limiti consentiti"),
         "avvertenze": c("Si invitano i clienti a non consumare il prodotto e restituirlo al punto vendita"),
         "pronto": True}
    return Prodotto(titolo, (e,), r)


def ep(*prodotti, marca="Bialetti"):
    return Episodio("2026-10-13_bialetti_chimico", date(2026, 10, 13), marca, "Richiamo per rischio chimico",
                    tuple(prodotti) or (prodotto(),), "pronto", ())
