"""Maiuscole normali per i testi che il Ministero scrive TUTTI in maiuscolo (decisione dell'utente, 21/10/2026).
Le parole restano quelle ufficiali; un testo con maiuscole e minuscole miste resta com'è (le maiuscole lì sono volute,
es. "intolleranti al SEDANO"). Lotti e codici non passano mai di qui."""
import re

GENERI = ("Listeria", "Salmonella", "Escherichia", "Clostridium", "Bacillus", "Staphylococcus", "Campylobacter",
          "Yersinia", "Vibrio", "Cronobacter", "Anisakis")            # nomi scientifici: maiuscola anche in mezzo
SIGLE = {"dop", "igp", "igt", "doc", "docg", "stg", "uht", "ue", "eu", "ean", "spa", "srl", "snc", "sas", "ce", "cee"}
MINUSCOLE = {"di", "da", "del", "della", "dei", "degli", "delle", "e", "ed", "al", "alla", "ai", "agli", "alle", "in",
             "con", "per", "su", "a", "o", "il", "lo", "la", "i", "gli", "le"}


def tutto_maiuscolo(t: str) -> bool:
    # le parole con cifre non contano: "200g", "100ml" hanno l'unità minuscola anche in un testo tutto maiuscolo
    lettere = [c for w in t.split() if not re.search(r"\d", w) for c in w if c.isalpha()]
    return len(lettere) >= 4 and sum(c.isupper() for c in lettere) / len(lettere) > 0.9


def nome_marca(t: str) -> str:
    """Iniziali maiuscole, preposizioni minuscole; codici con cifre o punti (A.M.M.53) e sigle come sono."""
    if not tutto_maiuscolo(t):
        return t

    def una(w: str, prima: bool) -> str:
        if re.search(r"[\d.]", w) or w.lower().strip("()") in SIGLE:
            return w
        if not prima and w.lower() in MINUSCOLE:
            return w.lower()
        return "-".join(x[:1] + x[1:].lower() for x in w.split("-"))
    return " ".join(una(w, i == 0) for i, w in enumerate(t.split(" ")))


def frase(t: str, marca: str = "") -> str:
    """Maiuscola a inizio frase e il resto minuscolo; restano maiuscole le sigle (DOP), le lettere sole che non sono
    unità di misura (vitamina "B", ma "300 g"), i generi dei batteri, gli additivi (E171) e le parole della marca."""
    if not tutto_maiuscolo(t):
        return t
    della_marca = {w.lower() for w in re.findall(r"[^\W\d_]{4,}", marca)}
    pezzi, fuori, inizio, prima = re.split(r"(\s+)", t), [], True, ""
    for w in pezzi:
        if not w.strip():
            fuori.append(w)
            continue
        nudo = w.strip(".,;:()'\"-/").lower()
        if nudo in SIGLE or (len(nudo) == 1 and nudo.isalpha() and nudo not in MINUSCOLE and not inizio
                             and not re.search(r"\d$", prima)):
            x = w.upper()
        elif nudo in della_marca:
            x = nome_marca(w)
        elif re.fullmatch(r"e\d{3,4}[a-z]?", nudo):  # additivi: E171, E150a ("E 425" staccato no: è anche "e")
            x = re.sub(r"e(?=\d)", "E", w.lower(), count=1)
        else:
            x = w.lower()
        if inizio:
            x = x[:1].upper() + x[1:]
        fuori.append(x)
        inizio, prima = bool(re.search(r"[.!?]$", w)), w
    s = "".join(fuori)
    for g in GENERI:
        s = re.sub(rf"\b{g.lower()}\b", g, s)
    return s
