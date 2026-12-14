"""Card: modelli HTML fissi trasformati in PNG con Playwright (spec, sezione 12).
L'aspetto è quello della prova approvata del 19/10/2026."""
import base64
import html
import io
import math

from PIL import Image
from playwright.sync_api import sync_playwright

from .episodi import Episodio, Prodotto
from .schede import Scheda
from .testi import (SCADENZA_NON_INDICATA, avvertenze, formato_di, lotti, marca_vera, motivo, quanti_tutti,
                    riga_allergeni, scadenze, scadenze_mostrate, senza_scadenze, tutti_i_lotti)

VERSIONE_MODELLI = "2026-10-22.1"     # entra nell'impronta: cambiandola si rigenera tutto
RIGHE_PER_ELENCO = 18                  # 20 entravano solo al 70%, e non più con la testata a grandezza fissa (26/11)
MAX_RIGHE_CARD = 4
MIN_SCALA = 0.7                        # il testo si riduce fino al 70%, poi è un errore
MAX_LOTTI_IN_COLONNA = 4               # oltre, i lotti stanno uno accanto all'altro
CARATTERI_LOTTO = 14                   # un codice più lungo ha il carattere ridotto in proporzione
FASCIA = "ANTEPRIMA · NON PUBBLICARE"

# tutte le dimensioni dei caratteri in rem: lo script di adattamento riduce la base (10px) a passi del 5%
CSS = """
* { box-sizing: border-box; margin: 0; }
html { font-size: 10px; }
body { font-family: 'Segoe UI', system-ui, sans-serif; background: #F5F2EC; color: #17181C; }
.pag { position: relative; overflow: hidden; display: flex; flex-direction: column; background: #F5F2EC; }
.testa { background: #17181C; color: #fff; padding: 34px 60px 30px; display: flex; justify-content: space-between;
         align-items: center; flex-shrink: 0; }
/* logo ed etichetta in px: restano a grandezza piena quando ADATTA riduce il testo (26/11: cambiavano tra le card) */
.logo { font-weight: 800; font-size: 30px; letter-spacing: .5px; }
.logo b { color: #F2B33D; }
.tag { background: #C62828; color: #fff; font-weight: 800; font-size: 26px; padding: 8px 18px; border-radius: 8px;
       letter-spacing: 1px; }
.tag.info { background: #F2B33D; color: #17181C; }
.etich { font-size: 2.2rem; font-weight: 700; letter-spacing: 1.5px; color: #6B6C73; text-transform: uppercase; }
.val { font-size: 3.8rem; font-weight: 700; line-height: 1.18; margin: 4px 0 22px; overflow-wrap: anywhere; }
.lotto { border: 4px solid #C62828; background: #FDECEC; border-radius: 18px; padding: 18px 26px; }
.lotto .etich { color: #8E1B1B; }
.cod { font-family: Consolas, monospace; font-weight: 700; font-size: 5.2rem; }
.nw { white-space: nowrap; }    /* un codice lotto non va mai a capo: se non entra, si riduce il testo */
.box { background: #fff; border-radius: 18px; padding: 22px 28px; }
.scuro { background: #17181C; color: #fff; }
.scuro .etich { color: #F2B33D; }
.riga { display: flex; gap: 28px; align-items: center; background: #fff; border-radius: 16px; padding: 14px 20px;
        border-left: 8px solid #C62828; }
.riga img { height: 150px; border-radius: 8px; }
.riga .dati { flex: 1; min-width: 0; }
.piede { color: #6B6C73; font-size: 2.1rem; line-height: 1.35; }
.bozza { position: absolute; top: 114px; left: 0; right: 0; background: #F2B33D; color: #17181C; text-align: center;
         font-weight: 800; font-size: 2rem; padding: 6px; letter-spacing: 2px; }
"""

# riduce la base dei caratteri finché niente sporge dalla pagina; restituisce la scala, o -1 se non basta
ADATTA = """(minimo) => {
  const pag = document.querySelector('.pag');
  const sporge = () => {
    if (pag.scrollHeight > pag.clientHeight + 1 || pag.scrollWidth > pag.clientWidth + 1) return true;
    const r = pag.getBoundingClientRect();
    for (const el of pag.querySelectorAll('*')) {
      const b = el.getBoundingClientRect();
      if (b.width && (b.bottom > r.bottom + 1 || b.right > r.right + 1)) return true;
    }
    return false;
  };
  let f = 1.0;
  while (sporge() && f - 0.05 >= minimo - 1e-9) {
    f = Math.round((f - 0.05) * 100) / 100;
    document.documentElement.style.fontSize = (10 * f) + 'px';
  }
  return sporge() ? -1 : f;
}"""


class TestoTroppoLungo(Exception):
    __test__ = False      # non è un test, anche se il nome inizia per "Test"


e = html.escape


def _uri(img: Image.Image | None) -> str | None:
    if img is None:
        return None
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _pagina(w: int, h: int, corpo: str, anteprima: bool = False) -> str:
    fascia = f'<div class="bozza">{FASCIA}</div>' if anteprima else ""
    return (f"<html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
            f"<div class='pag' style='width:{w}px;height:{h}px'>{corpo}{fascia}</div></body></html>")


def _testa(tag: str, classe: str = "") -> str:
    return (f"<div class='testa'><div class='logo'>Allerta <b>Consumatori</b></div>"
            f"<div class='tag {classe}'>{tag}</div></div>")


def _lotto(p: Prodotto, dim: float = 5.2) -> str:
    ll = lotti(p)
    titolo = "Lotti" if tutti_i_lotti(p) else "Solo questo lotto" if len(ll) == 1 else "Solo questi lotti"
    if len(ll) > MAX_LOTTI_IN_COLONNA:
        # tanti lotti (Latteria Chiuro, 29/10: 18): uno accanto all'altro, a capo solo tra un codice e l'altro
        cod = (f"<div class='cod' style='font-size:{min(dim, 3.2)}rem; display:flex; flex-wrap:wrap; column-gap:0.9em'>"
               + "".join(f"<span class='nw'>{e(x)}</span>" for x in ll) + "</div>")
    else:
        # codici lunghi ("dal 23/10/2026 al 18/11/2026"): carattere più piccolo, mai a capo dentro un codice
        lungo = max((len(x) for x in ll), default=1)
        d = round(min(dim, dim * CARATTERI_LOTTO / lungo), 2)
        cod = "".join(f"<div class='cod nw' style='font-size:{d}rem'>{e(x)}</div>" for x in ll)
    scad = ", ".join(scadenze_mostrate(p))
    return (f"<div class='lotto'><div class='etich'>{titolo}</div>{cod}"
            f"<div class='etich' style='margin-top:10px'>Scadenza</div><div class='val' style='margin:0'>{e(scad)}</div></div>")


def _riga(p: Prodotto, foto: Image.Image | None, dim: float = 3.0) -> str:
    img = f"<img src='{_uri(foto)}'>" if foto else ""
    f = formato_di(p)
    dettagli = _dettagli(p)
    return (f"<div class='riga'>{img}<div class='dati'><div class='val' style='font-size:{dim}rem;margin:0'>"
            f"{e(p.titolo)}{e(f' ({f})') if f else ''}</div>"
            f"<div class='cod' style='font-size:{dim * 0.8:.2f}rem;color:#8E1B1B'>{dettagli}</div></div></div>")


def _dettagli(p: Prodotto) -> str:
    """Lotti e scadenze di una riga: si va a capo solo tra un codice e l'altro, mai dentro un codice."""
    nw = lambda xs: ", ".join(f"<span class='nw'>{e(x)}</span>" for x in xs)  # noqa: E731
    scad = nw(scadenze_mostrate(p)) if scadenze(p) else e(SCADENZA_NON_INDICATA)   # una frase può andare a capo
    return f"Lotto {nw(lotti(p))} · Scadenza {scad}"


def _piede(ep: Episodio) -> str:
    giorno = ep.data.strftime("%d/%m/%Y")
    return (f"<div class='piede' style='padding:26px 60px 34px'>Fonte: Ministero della Salute, avviso pubblicato "
            f"il {giorno} · salute.gov.it</div>")


class Grafica:
    def __enter__(self) -> "Grafica":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self._page = self._browser.new_page(device_scale_factor=1)
        return self

    def __exit__(self, *exc) -> None:
        self._browser.close()
        self._pw.stop()

    def _png(self, contenuto: str, w: int, h: int, nome: str) -> bytes:
        self._page.set_viewport_size({"width": w, "height": h})
        self._page.set_content(contenuto)
        self.ultima_scala = self._page.evaluate(ADATTA, MIN_SCALA)     # 1.0 = testo a grandezza piena
        if self.ultima_scala < 0:
            raise TestoTroppoLungo(nome)
        return self._page.screenshot(type="png")

    # ---------------- card 1: avviso ----------------
    def _html_card_avviso(self, ep: Episodio, foto: list[Image.Image | None], anteprima: bool = False,
                          compatta: bool = False) -> str:
        """compatta: i prodotti non ci stanno tutti (oltre 4, o 4 con testi lunghi): 3 nella card, tutti nell'elenco."""
        n, marca = len(ep.prodotti), marca_vera(ep)
        in_elenco = n > MAX_RIGHE_CARD or (compatta and n > 1)
        cosa = "il lotto" if senza_scadenze(ep) else "lotto e scadenza"     # nessuna scadenza nel modulo
        if n == 1:
            p, f = ep.prodotti[0], foto[0]
            img = f"<img src='{_uri(f)}' style='height:620px; max-width:420px; object-fit:contain; border-radius:12px'>" if f else ""
            fmt = formato_di(p)
            dati = ((f"<div class='etich'>Marca</div><div class='val'>{e(marca)}</div>" if marca else "")
                    + f"<div class='etich'>Prodotto</div><div class='val'>{e(p.titolo)}</div>"
                    + (f"<div class='etich'>Formato</div><div class='val'>{e(fmt)}</div>" if fmt else "")
                    + _lotto(p))
            alto = (f"<div style='display:flex; gap:44px; padding:40px 60px 0'>{img}"
                    f"<div style='flex:1; min-width:0'>{dati}</div></div>")
            chiusura = ("L'avviso riguarda tutti i lotti di questo prodotto." if tutti_i_lotti(p) else
                        f"L'avviso riguarda solo i lotti indicati. Se hai questo prodotto, controlla {cosa} sulla confezione.")
        else:
            mostrati = ep.prodotti[:3] if in_elenco else ep.prodotti
            chi = e(marca) if marca else "Richiamo"
            titolo = (f"<div class='val' style='font-size:5rem;margin:0 0 18px'>{chi}"
                      + (f" {'richiama ' if marca else 'di '}{n} prodotti" if in_elenco else "") + "</div>")
            righe = "".join(_riga(p, f) for p, f in zip(mostrati, foto))
            altri = ("<div class='val' style='font-size:3rem;margin:18px 0 0'>Elenco completo nel post e nelle "
                     "immagini successive.</div>" if in_elenco else "")
            alto = (f"<div style='padding:36px 60px 0'>{titolo}<div style='display:flex; flex-direction:column; gap:14px'>"
                    f"{righe}</div>{altri}</div>")
            chiusura = {"nessuno": f"L'avviso riguarda solo i lotti indicati. Controlla {cosa} sulla confezione.",
                        "tutti": "L'avviso riguarda tutti i lotti di questi prodotti.",
                        "alcuni": f"Per alcuni prodotti l'avviso riguarda tutti i lotti. Controlla {cosa} sulla confezione."
                        }[quanti_tutti(ep)]
        corpo = f"""{_testa('RICHIAMO')}{alto}
        <div style='padding:26px 60px 0; display:flex; flex-direction:column; gap:18px'>
          <div class='box'><div class='etich' style='color:#C62828'>Motivo</div>
            <div class='val' style='font-size:3.4rem;margin:6px 0 0'>{e(motivo(ep))}</div></div>
          <div class='box scuro'><div class='etich'>Avvertenze</div>
            <div class='val' style='font-size:3rem;font-weight:600;margin:6px 0 0'>{e(avvertenze(ep))}</div></div>
        </div>
        <div style='margin:auto 60px 0; padding-top:20px; font-size:3rem; font-weight:700'>{chiusura}</div>
        {_piede(ep)}"""
        return _pagina(1080, 1350, corpo, anteprima)

    def card_avviso(self, ep: Episodio, foto: list[Image.Image | None], anteprima: bool = False,
                    compatta: bool = False) -> bytes:
        return self._png(self._html_card_avviso(ep, foto, anteprima, compatta), 1080, 1350, "card avviso")

    # ---------------- card 2: approfondimento ----------------
    def _html_card_approfondimento(self, scheda: Scheda, statistiche: tuple[str, ...], anteprima: bool = False,
                                   allergeni: tuple[str, ...] = ()) -> str:
        # solo l'essenziale, a caratteri grandi: la card si guarda su un telefono (circa 13-14 punti);
        # "dove si trova" e "limite di legge" stanno nel testo del post
        voci = [("Cos'è", scheda.cos_e), ("Effetti", scheda.effetti), ("Quando è un rischio", scheda.quando_rischio)]
        sezioni = "".join(f"<div class='etich' style='color:#C62828;font-size:2.6rem'>{t}</div>"
                          f"<div class='val' style='font-size:3.8rem;font-weight:500;line-height:1.25'>{e(v)}</div>"
                          for t, v in voci if v)
        numeri = "".join(f"<div class='box' style='flex:1'><div class='val' style='font-size:3rem;margin:0'>{e(s)}</div></div>"
                         for s in statistiche)
        fonti = " · ".join(e(f.titolo.split(" – ")[0]) for f in scheda.fonti)
        nota = " · statistiche dall'archivio del Ministero della Salute" if statistiche else ""
        corpo = f"""{_testa('APPROFONDIMENTO', 'info')}
        <div style='padding:36px 60px 0'>
          <div style='font-size:6.4rem; font-weight:800; margin-bottom:24px'>{e(scheda.nome)}</div>
          {f"<div class='lotto' style='margin-bottom:22px;padding:14px 22px'><div class='val' style='font-size:3.8rem;margin:0'>{e(riga_allergeni(allergeni))}</div></div>" if allergeni else ""}
          {sezioni}
          <div style='display:flex; gap:20px; margin-top:4px'>{numeri}</div>
        </div>
        <div class='piede' style='margin-top:auto; padding:20px 60px 34px'>Fonti: {fonti}{nota}</div>"""
        return _pagina(1080, 1350, corpo, anteprima)

    def card_approfondimento(self, scheda: Scheda, statistiche: tuple[str, ...], anteprima: bool = False,
                             allergeni: tuple[str, ...] = ()) -> bytes:
        return self._png(self._html_card_approfondimento(scheda, statistiche, anteprima, allergeni), 1080, 1350,
                         "card approfondimento")

    # ---------------- elenco completo (episodi con più di 4 prodotti) ----------------
    def elenco(self, ep: Episodio, anteprima: bool = False, compatta: bool = False) -> list[bytes]:
        if len(ep.prodotti) <= MAX_RIGHE_CARD and not (compatta and len(ep.prodotti) > 1):
            return []
        pagine = math.ceil(len(ep.prodotti) / RIGHE_PER_ELENCO)
        out = []
        for k in range(pagine):
            gruppo = ep.prodotti[k * RIGHE_PER_ELENCO:(k + 1) * RIGHE_PER_ELENCO]
            righe = "".join(
                f"<div style='padding:8px 0; border-bottom:1px solid #DDD8CF'><div class='val' style='font-size:2.4rem;margin:0'>"
                f"{e(p.titolo)}</div><div class='cod' style='font-size:2rem;color:#8E1B1B'>{_dettagli(p)}</div></div>"
                for p in gruppo)
            corpo = (f"{_testa('RICHIAMO')}<div style='padding:30px 60px 0'><div class='val' style='font-size:3.6rem'>"
                     f"{e(marca_vera(ep) or 'Richiamo')}: elenco prodotti · {k + 1} di {pagine}</div>{righe}</div>"
                     f"<div style='margin-top:auto'></div>{_piede(ep)}")
            out.append(self._png(_pagina(1080, 1350, corpo, anteprima), 1080, 1350, f"elenco {k + 1}"))
        return out
