import pytest

from allerta.vision import SCHEMA, EstrazioneFallita, da_dict

LETTURA = {
    "tipo_avviso": "richiamo", "marchio": "Bialetti", "denominazione": "Perfetto moka",
    "lotti": ["LC5 BD149T", " "], "scadenze": ["29-05-2027"], "peso_volume": "250g",
    "produttore": "Bialetti Industrie S.p.A", "sede_stabilimento": "", "motivo": "Ocratossina A",
    "avvertenze": "Non consumare", "data_modulo": "09/10/2026",
}
def test_schema_richiede_tutti_i_campi():
    assert set(SCHEMA["required"]) == set(LETTURA)


def test_da_dict_converte_e_ripulisce():
    v = da_dict(LETTURA)
    assert v.lotti == ("LC5 BD149T",)          # voci vuote eliminate
    assert v.sede_stabilimento is None          # stringa vuota → None
    assert v.tipo_avviso == "richiamo"


@pytest.mark.parametrize("guasto", [
    {k: v for k, v in LETTURA.items() if k != "lotti"},   # campo mancante
    {**LETTURA, "tipo_avviso": "boh"},                     # valore non ammesso
    {**LETTURA, "lotti": "LC5 BD149T"},                    # lista attesa
])
def test_da_dict_rifiuta_letture_rovinate(guasto):
    with pytest.raises(EstrazioneFallita):
        da_dict(guasto)


def test_da_dict_rifiuta_elementi_non_testo():
    with pytest.raises(EstrazioneFallita):
        da_dict({**LETTURA, "lotti": [{"a": 1}]})


def test_codice_stabilimento_facoltativo_nelle_letture():
    assert da_dict(LETTURA).codice_stabilimento is None
    assert da_dict({**LETTURA, "codice_stabilimento": "IT 11 6 CE"}).codice_stabilimento == "IT 11 6 CE"
    assert "codice_stabilimento" in SCHEMA["properties"]
