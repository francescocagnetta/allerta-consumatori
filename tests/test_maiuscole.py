from allerta.maiuscole import frase, nome_marca as marca


def test_testo_tutto_maiuscolo_diventa_frase():
    assert frase("POSSIBILE PRESENZA DI ISTAMINA IN QUANTITÀ SUPERIORE.") == "Possibile presenza di istamina in quantità superiore."
    assert frase("NON CONSUMARE IL PRODOTTO. RESTITUIRE AL PUNTO VENDITA") == \
        "Non consumare il prodotto. Restituire al punto vendita"


def test_testo_misto_resta_com_e():
    t = "Si invitano i consumatori allergici o intolleranti al SEDANO a NON CONSUMARE il prodotto."
    assert frase(t) == t


def test_sigle_lettere_sole_e_batteri():
    assert frase("ROCCAVERANO DOP") == "Roccaverano DOP"
    assert frase("PEDIAVIT COMPLESSO B") == "Pediavit complesso B"
    assert frase("PRESENZA DI SALMONELLA SPP") == "Presenza di Salmonella spp"
    assert frase("POSSIBILE PRESENZA DI LISTERIA MONOCYTOGENES") == "Possibile presenza di Listeria monocytogenes"


def test_unita_dopo_un_numero_minuscola():
    assert frase("VITELLO TONNATO 300 G") == "Vitello tonnato 300 g"
    assert frase("TACCHINO ARROSTO AL LIMONE GR. 170") == "Tacchino arrosto al limone gr. 170"


def test_la_marca_dentro_il_nome_resta_marca():
    assert frase("TRAMEZZINO COOP PROSCIUTTO COTTO 150G", marca="COOP") == "Tramezzino Coop prosciutto cotto 150g"
    assert frase("COOP PRECAUZIONALMENTE HA GIA' RITIRATO IL PRODOTTO", marca="COOP") == \
        "Coop precauzionalmente ha gia' ritirato il prodotto"


def test_marca():
    assert marca("SELEZIONE PIÙ") == "Selezione Più"
    assert marca("HAMBURGER DI BUFALO - GRAN SELEZIONE") == "Hamburger di Bufalo - Gran Selezione"
    assert marca("A.M.M.53 PASTICCERIA-GASTRONOMIA") == "A.M.M.53 Pasticceria-Gastronomia"
    assert marca("Bialetti") == "Bialetti" and marca("Sol&Mar") == "Sol&Mar"


def test_testi_corti_o_senza_lettere_restano():
    assert frase("BIO") == "BIO" and frase("L260/26") == "L260/26" and frase("") == ""


def test_sigla_ce():
    assert frase('COME PREVISTO DAL REG. (CE) 1169/2011') == "Come previsto dal reg. (CE) 1169/2011"


def test_additivi_restano_maiuscoli():
    """Candyness 23/11/2026: "COLORANTI E102 ED E129" usciva "coloranti e102 ed e129"."""
    assert frase("PRESENZA DEL COLORANTE E171 (NON PRESENTE) E DEI COLORANTI E102 ED E129.") == \
        "Presenza del colorante E171 (non presente) e dei coloranti E102 ed E129."
    assert frase("ADDENSANTE (E425) NON CONSENTITO") == "Addensante (E425) non consentito"
    assert frase("COLORANTE CARAMELLO E150A NON DICHIARATO") == "Colorante caramello E150a non dichiarato"


def test_congiunzione_davanti_a_un_numero_resta_minuscola():
    assert frase("RICHIAMATI I LOTTI 1234 E 5678") == "Richiamati i lotti 1234 e 5678"


def test_unita_attaccata_al_numero_non_conta():
    assert frase("TIRAMISU' 200g") == "Tiramisu' 200g"
    assert frase("FILETTI DI ALICI 100ml") == "Filetti di alici 100ml"
