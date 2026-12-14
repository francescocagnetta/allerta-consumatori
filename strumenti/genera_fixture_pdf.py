"""Rigenera in modo deterministico i PDF di prova in tests/fixtures/pdf/.

I PDF sono FINTI: marchi, prodotti, lotti, persone e "foto" sono inventati (le foto sono forme e colori disegnati
qui sotto). Riproducono i casi strutturali difficili dei moduli di richiamo reali, senza ridistribuirli:

  modulo_testo.pdf                       modulo appiattito: strato di testo, foto spezzata in 6 strisce
  modulo_compilabile.pdf                 campi AcroForm (con un finto XFA) compilati, etichette come testo
  modulo_con_intestazione.pdf            carta intestata (logo largo in alto) + foto nel riquadro in basso
  modulo_due_foto.pdf                    due riquadri "immagine uno / due" distinti, con la foto a pezzi
  modulo_incollato_come_immagine.pdf     nessun testo: il modulo e' incollato a strisce, foto in basso
  modulo_a_strisce.pdf                   come sopra, con una seconda immagine larga accanto alla foto
  modulo_su_sfondo_a_tutta_pagina.pdf    testo disegnato sopra un'immagine grande quanto la pagina
  modulo_scansione.pdf                   solo un'immagine a pagina intera, nessun testo
  scansione_con_foto_sovrapposta.pdf     scansione a pagina intera con altre immagini sopra

Uso (dalla radice del repository):  python strumenti/genera_fixture_pdf.py
Usa solo Pillow (e i font OFL in fonts/); il PDF e' scritto a mano.
"""
import io
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RADICE = Path(__file__).resolve().parent.parent
USCITA = RADICE / "tests" / "fixtures" / "pdf"
FONT = RADICE / "fonts" / "selawik" / "selawk.ttf"
FONT_B = RADICE / "fonts" / "selawik" / "selawkb.ttf"

A4 = (595.32, 841.92)
LETTER = (612.0, 792.0)
NERO, ROSSO = (0, 0, 0), (0.6, 0, 0)

# Dati inventati del modulo (stessi valori letti dai test).
DATI = {
    "titolo": "RICHIAMO", "data": "09/10/2026", "marchio": "Moka Prova",
    "denominazione": "Caffe macinato aromatizzato al caramello",
    "osa": "Torrefazione Esempio S.r.l.", "lotto": "LX7 QT204Z", "stabilimento": "Moka Prova",
    "produttore": "Torrefazione Esempio S.r.l.", "sede": "Via dell'Esempio, 1 00000 Cittadella Finta",
    "scadenza": "29-05-2027", "peso": "250g",
    "motivo": "Livelli di ocratossina A sopra i limiti consentiti",
    "avvertenze": "Si invitano i clienti a non consumare il prodotto e restituirlo al punto vendita",
}


# ---------------------------------------------------------------------------------------------------------------
# Scrittura PDF a mano
# ---------------------------------------------------------------------------------------------------------------
def _pdf_str(s: str) -> bytes:
    b = s.encode("cp1252")
    return b"(" + b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _num(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


class Documento:
    def __init__(self):
        self.oggetti: list[bytes] = []

    def nuovo(self, corpo: bytes = b"") -> int:
        self.oggetti.append(corpo)
        return len(self.oggetti)

    def imposta(self, n: int, corpo: bytes) -> None:
        self.oggetti[n - 1] = corpo

    def stream(self, dizionario: str, dati: bytes) -> int:
        corpo = (f"<< {dizionario} /Length {len(dati)} >>\nstream\n").encode() + dati + b"\nendstream"
        return self.nuovo(corpo)

    def immagine(self, im: Image.Image) -> int:
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=85)
        spazio = "/DeviceGray" if im.mode == "L" else "/DeviceRGB"
        return self.stream(f"/Type /XObject /Subtype /Image /Width {im.width} /Height {im.height} "
                           f"/ColorSpace {spazio} /BitsPerComponent 8 /Filter /DCTDecode", buf.getvalue())

    def salva(self, radice: int, info: int) -> bytes:
        out = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
        offset = []
        for i, corpo in enumerate(self.oggetti, 1):
            offset.append(len(out))
            out += f"{i} 0 obj\n".encode() + corpo + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(self.oggetti) + 1}\n0000000000 65535 f \n".encode()
        for o in offset:
            out += f"{o:010d} 00000 n \n".encode()
        out += (f"trailer\n<< /Size {len(self.oggetti) + 1} /Root {radice} 0 R /Info {info} 0 R >>\n"
                f"startxref\n{xref}\n%%EOF\n").encode()
        return bytes(out)


class Pagina:
    """Una pagina: coordinate PDF (origine in basso a sinistra)."""

    def __init__(self, doc: Documento, dimensioni: tuple[float, float]):
        self.doc, (self.w, self.h) = doc, dimensioni
        self.ops: list[bytes] = []
        self.immagini: dict[str, int] = {}
        self.annots: list[int] = []

    def testo_pdf(self, x, y, s, size=9, grassetto=False):
        f = "F2" if grassetto else "F1"
        self.ops.append(f"BT /{f} {_num(size)} Tf {_num(x)} {_num(y)} Td ".encode() + _pdf_str(s) + b" Tj ET")

    def rect_pdf(self, x, y, w, h, colore=NERO, lw=0.7):
        r, g, b = colore
        self.ops.append(f"{_num(lw)} w {r} {g} {b} RG {_num(x)} {_num(y)} {_num(w)} {_num(h)} re S".encode())

    def linea_pdf(self, x1, y1, x2, y2, colore=NERO, lw=0.7):
        r, g, b = colore
        self.ops.append(f"{_num(lw)} w {r} {g} {b} RG {_num(x1)} {_num(y1)} m {_num(x2)} {_num(y2)} l S".encode())

    def immagine_pdf(self, im: Image.Image, x, y, w, h):
        nome = f"Im{len(self.immagini) + 1}"
        self.immagini[nome] = self.doc.immagine(im)
        self.ops.append(f"q {_num(w)} 0 0 {_num(h)} {_num(x)} {_num(y)} cm /{nome} Do Q".encode())

    def chiudi(self, pagine_id: int, font: dict[str, int]) -> int:
        contenuto = self.doc.stream("", b"\n".join(self.ops))
        xo = "".join(f"/{n} {i} 0 R " for n, i in self.immagini.items())
        fonts = "".join(f"/{n} {i} 0 R " for n, i in font.items())
        annots = f"/Annots [{' '.join(f'{a} 0 R' for a in self.annots)}] " if self.annots else ""
        return self.doc.nuovo((f"<< /Type /Page /Parent {pagine_id} 0 R /MediaBox [0 0 {_num(self.w)} {_num(self.h)}] "
                               f"/Contents {contenuto} 0 R /Resources << /Font << {fonts}>> /XObject << {xo}>> >> "
                               f"{annots}>>").encode())


def _costruisci(pagine: list[Pagina], titolo: str, acroform: str = "") -> bytes:
    """pagine: già disegnate, tutte sullo stesso Documento. Restituisce i byte del PDF."""
    doc = pagine[0].doc
    f1 = doc.nuovo(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = doc.nuovo(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    elenco = doc.nuovo()
    ids = [p.chiudi(elenco, {"F1": f1, "F2": f2}) for p in pagine]
    doc.imposta(elenco, (f"<< /Type /Pages /Kids [{' '.join(f'{i} 0 R' for i in ids)}] /Count {len(ids)} >>").encode())
    radice = doc.nuovo()
    info = doc.nuovo(b"<< /Title " + _pdf_str(titolo) + b" /Producer (strumenti/genera_fixture_pdf.py) >>")
    extra = acroform.replace("{F1}", str(f1)) if acroform else ""
    doc.imposta(radice, f"<< /Type /Catalog /Pages {elenco} 0 R {extra}>>".encode())
    return doc.salva(radice, info)


# ---------------------------------------------------------------------------------------------------------------
# Tele di disegno: lo stesso modulo si disegna in PDF (vettoriale) o su un'immagine (per le scansioni)
# Coordinate di progetto: pagina A4 595x842 pt, origine in alto a sinistra.
# ---------------------------------------------------------------------------------------------------------------
class TelaPdf:
    def __init__(self, pag: Pagina, scala: float = 1.0, ox: float = 0.0, oy: float = 0.0):
        self.p, self.s, self.ox, self.oy = pag, scala, ox, oy
        self.coda: list[tuple] = []

    def _x(self, x):
        return self.ox + x * self.s

    def _y(self, y):
        return self.p.h - (self.oy + y * self.s)

    def rect(self, x, y, w, h, colore=NERO, lw=0.7):
        self.p.rect_pdf(self._x(x), self._y(y + h), w * self.s, h * self.s, colore, lw)

    def linea(self, x1, y1, x2, y2, colore=NERO, lw=0.7):
        self.p.linea_pdf(self._x(x1), self._y(y1), self._x(x2), self._y(y2), colore, lw)

    def testo(self, x, y, s, size=9, grassetto=False, valore=False):
        if valore:
            # i valori vanno nel contenuto DOPO tutte le etichette (come nel modulo reale): cosi' l'estrazione del
            # testo li mette su righe proprie e non accanto all'etichetta
            self.coda.append((x, y, s, size, grassetto))
        else:
            self.p.testo_pdf(self._x(x), self._y(y), s, size * self.s, grassetto)

    def svuota(self):
        for x, y, s, size, grassetto in self.coda:
            self.p.testo_pdf(self._x(x), self._y(y), s, size * self.s, grassetto)
        self.coda = []

    def immagine(self, im, x, y, w, h):
        self.p.immagine_pdf(im, self._x(x), self._y(y + h), w * self.s, h * self.s)


class TelaImmagine:
    def __init__(self, scala: float = 2.0):
        self.s = scala
        self.im = Image.new("RGB", (round(A4[0] * scala), round(A4[1] * scala)), "white")
        self.d = ImageDraw.Draw(self.im)

    @staticmethod
    def _c(colore):
        return tuple(round(255 * v) for v in colore)

    def rect(self, x, y, w, h, colore=NERO, lw=0.7):
        self.d.rectangle([x * self.s, y * self.s, (x + w) * self.s, (y + h) * self.s], outline=self._c(colore),
                         width=max(1, round(lw * self.s)))

    def linea(self, x1, y1, x2, y2, colore=NERO, lw=0.7):
        self.d.line([x1 * self.s, y1 * self.s, x2 * self.s, y2 * self.s], fill=self._c(colore),
                    width=max(1, round(lw * self.s)))

    def testo(self, x, y, s, size=9, grassetto=False, valore=False):
        font = ImageFont.truetype(str(FONT_B if grassetto else FONT), round(size * self.s))
        self.d.text((x * self.s, y * self.s), s, font=font, fill=(0, 0, 0), anchor="ls")

    def immagine(self, im, x, y, w, h):
        self.im.paste(im.resize((round(w * self.s), round(h * self.s)), Image.LANCZOS),
                      (round(x * self.s), round(y * self.s)))


# Riquadri delle foto (x, y, larghezza, altezza) nelle coordinate di progetto
FOTO1 = (28, 600, 262, 200)
FOTO2 = (316, 600, 262, 200)


def disegna_modulo(t, v: dict | None, etichette=True, valori=True) -> None:
    """Il modulo di richiamo (layout inventato, ispirato alla struttura del modulo ministeriale)."""
    v = v or {}

    def campo(x, y, w, h, chiave):
        t.rect(x, y, w, h)
        if valori and v.get(chiave):
            t.testo(x + 3, y + h - 5, v[chiave], 9, valore=True)

    def et(x, y, s):
        if etichette:
            t.testo(x, y, s, 9)

    t.rect(28, 123, 270, 29, lw=1.2)
    if valori and v.get("titolo"):
        t.testo(34, 146, v["titolo"], 15, valore=True)
    et(30, 176, "Data:")
    campo(67, 161, 78, 18, "data")
    et(162, 176, "Marchio del prodotto:")
    campo(298, 161, 280, 18, "marchio")
    et(28, 201, "Denominazione di vendita:")
    campo(163, 187, 415, 20, "denominazione")
    et(28, 226, "Nome o ragione sociale dell'OSA")
    et(28, 238, "a nome del quale il prodotto è")
    et(28, 250, "commercializzato:")
    campo(193, 213, 385, 41, "osa")
    t.linea(28, 258, 578, 258, ROSSO)
    et(30, 281, "Lotto di produzione:")
    campo(152, 268, 181, 19, "lotto")
    et(30, 309, "Marchio di identificazione dello stabilimento/del produttore:")
    campo(332, 295, 246, 19, "stabilimento")
    et(30, 336, "Nome del produttore:")
    campo(150, 322, 428, 19, "produttore")
    et(30, 372, "Sede dello stabilimento:")
    campo(150, 358, 428, 19, "sede")
    et(30, 399, "Data di scadenza o termine minimo di conservazione:")
    campo(303, 385, 94, 19, "scadenza")
    et(30, 426, "Descrizione peso/volume unità di vendita:")
    campo(243, 413, 335, 18, "peso")
    t.linea(28, 438, 578, 438, ROSSO)
    t.rect(28, 447, 550, 70)
    et(33, 459, "Motivo del richiamo:")
    if valori and v.get("motivo"):
        t.testo(33, 473, v["motivo"], 9, valore=True)
    t.rect(28, 523, 550, 69)
    et(33, 535, "Avvertenze:")
    if valori and v.get("avvertenze"):
        t.testo(33, 549, v["avvertenze"], 9, valore=True)
    t.rect(*FOTO1, colore=ROSSO)
    t.rect(*FOTO2, colore=ROSSO)
    et(30, 796, "Inserire immagine uno:")
    et(318, 796, "Inserire immagine due:")


# ---------------------------------------------------------------------------------------------------------------
# "Foto" dei prodotti: forme e colori disegnati qui, nessuna immagine esterna
# ---------------------------------------------------------------------------------------------------------------
def _scritta(d, xy, s, size, colore=(255, 255, 255), grassetto=True):
    f = ImageFont.truetype(str(FONT_B if grassetto else FONT), size)
    d.text(xy, s, font=f, fill=colore, anchor="mm")


def foto_sacchetto(w: int, h: int) -> Image.Image:
    """Sacchetto verticale di caffe', fondo bianco."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    m = int(w * 0.04)
    d.polygon([(m, h * 0.03), (w - m, h * 0.03), (w - m * 0.5, h * 0.97), (m * 1.5, h * 0.97)], fill=(58, 42, 34))
    d.rectangle([m, h * 0.03, w - m, h * 0.08], fill=(120, 100, 85))
    d.rounded_rectangle([w * 0.18, h * 0.22, w * 0.82, h * 0.55], radius=int(w * 0.06), fill=(245, 235, 220))
    _scritta(d, (w / 2, h * 0.32), "MOKA", int(w * 0.17), (58, 42, 34))
    _scritta(d, (w / 2, h * 0.44), "PROVA", int(w * 0.17), (190, 90, 30))
    d.rectangle([w * 0.1, h * 0.66, w * 0.9, h * 0.82], fill=(205, 105, 35))
    _scritta(d, (w / 2, h * 0.74), "caramello", int(w * 0.13))
    return im


def foto_scatola_pasta(w: int, h: int) -> Image.Image:
    """Confezione verticale di pasta ripiena, finestra con tortellini disegnati."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.1, h * 0.04, w * 0.9, h * 0.96], fill=(40, 120, 70))
    d.rectangle([w * 0.1, h * 0.04, w * 0.9, h * 0.14], fill=(235, 200, 60))
    _scritta(d, (w / 2, h * 0.09), "PASTA FINTA", int(w * 0.10), (40, 80, 50))
    d.rounded_rectangle([w * 0.2, h * 0.25, w * 0.8, h * 0.62], radius=int(w * 0.08), fill=(250, 245, 225))
    for i in range(6):
        cx, cy = w * (0.3 + 0.2 * (i % 3)), h * (0.34 + 0.15 * (i // 3))
        d.ellipse([cx - w * 0.08, cy - w * 0.08, cx + w * 0.08, cy + w * 0.08], fill=(225, 175, 90), outline=(170, 120, 50))
        d.ellipse([cx - w * 0.03, cy - w * 0.03, cx + w * 0.03, cy + w * 0.03], fill=(250, 245, 225))
    _scritta(d, (w / 2, h * 0.78), "Ripieni di prova", int(w * 0.09))
    d.rectangle([w * 0.1, h * 0.86, w * 0.9, h * 0.96], fill=(30, 90, 55))
    return im


def foto_lattina(w: int, h: int) -> Image.Image:
    """Scatoletta di tonno vista da un lato (piu' larga che alta)."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    e = h * 0.28
    d.rectangle([w * 0.1, e / 2 + h * 0.1, w * 0.9, h * 0.9 - e / 2], fill=(200, 40, 45))
    d.ellipse([w * 0.1, h * 0.9 - e, w * 0.9, h * 0.9], fill=(200, 40, 45))
    d.ellipse([w * 0.1, h * 0.1, w * 0.9, h * 0.1 + e], fill=(190, 195, 200), outline=(120, 125, 130))
    d.ellipse([w * 0.2, h * 0.1 + e * 0.2, w * 0.8, h * 0.1 + e * 0.8], outline=(140, 145, 150), width=3)
    d.rounded_rectangle([w * 0.25, h * 0.42, w * 0.75, h * 0.75], radius=8, fill=(250, 240, 200))
    _scritta(d, (w / 2, h * 0.52), "PESCE", int(h * 0.13), (200, 40, 45))
    _scritta(d, (w / 2, h * 0.66), "DI PROVA", int(h * 0.11), (40, 60, 120))
    return im


def foto_confezione_multipla(w: int, h: int) -> Image.Image:
    """Immagine larga: tre scatolette in fila."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    for i, col in enumerate([(200, 40, 45), (40, 110, 170), (60, 150, 80)]):
        x0 = w * (0.06 + 0.31 * i)
        d.rectangle([x0, h * 0.25, x0 + w * 0.27, h * 0.85], fill=col)
        d.ellipse([x0, h * 0.15, x0 + w * 0.27, h * 0.35], fill=(190, 195, 200))
        _scritta(d, (x0 + w * 0.135, h * 0.6), "PROVA", int(h * 0.16))
    return im


def foto_cartone(w: int, h: int) -> Image.Image:
    """Scatola di cartone con etichetta bianca e un pesce stilizzato."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.08, h * 0.12, w * 0.92, h * 0.92], fill=(190, 150, 100), outline=(140, 105, 65), width=3)
    d.rectangle([w * 0.08, h * 0.12, w * 0.92, h * 0.24], fill=(170, 130, 85))
    d.rectangle([w * 0.2, h * 0.38, w * 0.8, h * 0.8], fill=(250, 250, 245))
    d.ellipse([w * 0.3, h * 0.46, w * 0.62, h * 0.62], fill=(90, 130, 190))
    d.polygon([(w * 0.62, h * 0.54), (w * 0.72, h * 0.46), (w * 0.72, h * 0.62)], fill=(90, 130, 190))
    _scritta(d, (w / 2, h * 0.72), "PESCE FINTO 5 kg", int(h * 0.07), (60, 60, 60))
    return im


def foto_snack(w: int, h: int) -> Image.Image:
    """Confezione alta e stretta (la foto occupa poco della larghezza dell'immagine)."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    cx, mw = w / 2, w * 0.21
    d.polygon([(cx - mw, h * 0.04), (cx + mw, h * 0.04), (cx + mw * 0.92, h * 0.96), (cx - mw * 0.92, h * 0.96)],
              fill=(170, 45, 40))
    d.rectangle([cx - mw, h * 0.04, cx + mw, h * 0.09], fill=(110, 30, 28))
    d.rectangle([cx - mw * 0.8, h * 0.3, cx + mw * 0.8, h * 0.5], fill=(245, 225, 160))
    _scritta(d, (cx, h * 0.4), "SNACK", int(mw * 0.5), (120, 40, 30))
    d.ellipse([cx - mw * 0.5, h * 0.6, cx + mw * 0.5, h * 0.6 + mw], fill=(120, 70, 40))
    return im


def foto_logo(w: int, h: int) -> Image.Image:
    """Logo largo e basso della carta intestata."""
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([2, 2, w - 3, h - 3], radius=h // 5, fill=(30, 70, 140))
    d.ellipse([h * 0.15, h * 0.15, h * 0.85, h * 0.85], fill=(250, 200, 50))
    _scritta(d, (w * 0.58, h * 0.5), "AZIENDA ESEMPIO", int(h * 0.25))
    return im


def foto_paesaggio(w: int, h: int) -> Image.Image:
    """Immagine qualsiasi sovrapposta a una scansione (cielo, collina, sole)."""
    im = Image.new("RGB", (w, h), (150, 195, 235))
    d = ImageDraw.Draw(im)
    d.ellipse([w * 0.7, h * 0.1, w * 0.85, h * 0.1 + w * 0.15], fill=(250, 220, 90))
    d.polygon([(0, h), (0, h * 0.7), (w * 0.4, h * 0.5), (w, h * 0.75), (w, h)], fill=(70, 140, 80))
    return im


def _fette(im: Image.Image, n: int) -> list[Image.Image]:
    """Taglia un'immagine in n strisce orizzontali (dall'alto) di altezza quasi uguale."""
    lim = [round(im.height * i / n) for i in range(n + 1)]
    return [im.crop((0, lim[i], im.width, lim[i + 1])) for i in range(n)]


def _scansione(valori: dict | None, seed: int, rotazione: float = 0.6) -> Image.Image:
    """Il modulo compilato come scansione: toni di grigio, leggermente storto, qualche macchia."""
    t = TelaImmagine(2.0)
    disegna_modulo(t, valori)
    im = t.im.convert("L").rotate(rotazione, resample=Image.BICUBIC, fillcolor=255)
    rnd = random.Random(seed)
    d = ImageDraw.Draw(im)
    for _ in range(60):
        x, y = rnd.randrange(im.width), rnd.randrange(im.height)
        d.ellipse([x, y, x + rnd.randrange(1, 3), y + rnd.randrange(1, 3)], fill=rnd.randrange(120, 200))
    return im


# ---------------------------------------------------------------------------------------------------------------
# I PDF
# ---------------------------------------------------------------------------------------------------------------
def modulo_testo() -> bytes:
    doc = Documento()
    pg = Pagina(doc, A4)
    t = TelaPdf(pg)
    disegna_modulo(t, DATI)
    t.svuota()
    # la foto e' spezzata in 6 strisce che si toccano (come fa il modulo reale), nel riquadro uno
    # larghezza 90 pt, altezza 180 pt: dal pdf y 59 a 239
    foto = foto_sacchetto(180, 360)
    bordi = [239, 207, 175, 143, 110, 78, 59]
    n = len(bordi) - 1
    for i in range(n):
        y_alto, y_basso = bordi[i], bordi[i + 1]
        fascia = foto.crop((0, round(foto.height * i / n), foto.width, round(foto.height * (i + 1) / n)))
        pg.immagine_pdf(fascia, 30, y_basso, 90, y_alto - y_basso)
    return _costruisci([pg], "Modulo di richiamo (finto, testo appiattito)")


def modulo_compilabile() -> bytes:
    doc = Documento()
    pg = Pagina(doc, LETTER)
    s = LETTER[1] / A4[1]
    t = TelaPdf(pg, s, (LETTER[0] - A4[0] * s) / 2, 0)
    disegna_modulo(t, DATI, etichette=True, valori=False)
    # un campo di testo (con aspetto) per ogni riquadro del modulo
    campi = [("titolo", "Header.Elenco[0]", (28, 123, 270, 29)), ("data", "Body.data[0]", (67, 161, 78, 18)),
             ("marchio", "Body.marchio_prodotto[0]", (298, 161, 280, 18)),
             ("denominazione", "Body.denominazione_vendita[0]", (163, 187, 415, 20)),
             ("osa", "Body.OSA_id[0]", (193, 213, 385, 41)),
             ("lotto", "Body.marchio_stabilimento[1]", (152, 268, 181, 19)),     # il lotto sta in questo campo
             ("stabilimento", "Body.marchio_stabilimento[0]", (332, 295, 246, 19)),
             ("produttore", "Body.nome_produttore[0]", (150, 322, 428, 19)),
             ("sede", "Body.sede_stabilimento[0]", (150, 358, 428, 19)),
             ("scadenza", "Body.data_scadenza[0]", (303, 385, 94, 19)),
             ("peso", "Body.peso_volume[0]", (243, 413, 335, 18)),
             ("motivo", "Body.motivo[0]", (28, 462, 550, 55)), ("avvertenze", "Body.avvertenze[0]", (28, 538, 550, 54))]
    valori = dict(DATI, stabilimento="077ZK31459", lotto="K08842", marchio="Prodotti Esempio",
                  denominazione="CREMA DI CECI FINTA", osa="ESEMPIO FOODS S.P.A.", produttore="ESEMPIO FOODS S.R.L.",
                  sede="VIA DELLA PROVA 1, CITTADELLA FINTA XX", scadenza="08-11-2026", peso="130 g",
                  motivo="Difetto di leggibilita' della scadenza stampata nell'imballo interno")
    ids = []
    for chiave, nome, (x, y, w, h) in campi:
        valore = valori.get(chiave, "")
        if chiave == "avvertenze":
            valore = ""                  # alcuni campi restano vuoti
        pdf_x, pdf_y, pdf_w, pdf_h = t._x(x), t._y(y + h), w * s, h * s
        ap = doc.stream(f"/Type /XObject /Subtype /Form /BBox [0 0 {_num(pdf_w)} {_num(pdf_h)}] "
                        f"/Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                        f"/Encoding /WinAnsiEncoding >> >> >>",
                        b"/Tx BMC q BT /F1 9 Tf 3 " + _num(pdf_h - 12).encode() + b" Td " + _pdf_str(valore) +
                        b" Tj ET Q EMC")
        v = b"/V " + _pdf_str(valore) + b" " if valore else b""
        w_id = doc.nuovo(b"<< /Type /Annot /Subtype /Widget /FT /Tx /T " + _pdf_str(nome) + b" " + v +
                         (f"/Rect [{_num(pdf_x)} {_num(pdf_y)} {_num(pdf_x + pdf_w)} {_num(pdf_y + pdf_h)}] "
                          f"/F 4 /DA (/F1 9 Tf 0 g) /AP << /N {ap} 0 R >> "
                          f"{'/Ff 4096 ' if chiave in ('motivo', 'avvertenze') else ''}>>").encode())
        ids.append(w_id)
    pg.annots = ids
    xdp = (b'<xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/"><template xmlns="http://www.xfa.org/schema/xfa-template/2.8/">'
           b'<subform name="modulo1"/></template></xdp:xdp>')
    xfa_t = doc.stream("", xdp)
    xfa_d = doc.stream("", b'<xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/"><xfa:datasets xmlns:xfa="http://www.xfa.org/'
                           b'schema/xfa-data/1.0/"><xfa:data/></xfa:datasets></xdp:xdp>')
    acro = (f"/AcroForm << /Fields [{' '.join(f'{i} 0 R' for i in ids)}] /DA (/F1 0 Tf 0 g) "
            f"/DR << /Font << /F1 {{F1}} 0 R >> >> /XFA [(template) {xfa_t} 0 R (datasets) {xfa_d} 0 R] >> ")
    return _costruisci([pg], "Modulo di richiamo (finto, compilabile)", acro)


def modulo_con_intestazione() -> bytes:
    doc = Documento()
    pg = Pagina(doc, A4)
    t = TelaPdf(pg)
    dati = dict(DATI, marchio="Verdure Esempio", denominazione="ZUPPA DI VERDURE FINTA 500 G",
                osa="VERDURE ESEMPIO S.C.A.R.L.", produttore="VERDURE ESEMPIO S.C.A.R.L.",
                sede="VIA DELLA PROVA SNC, CITTADELLA FINTA (XX)", peso="600 GRAMMI", lotto="0510",
                stabilimento="VERDURE ESEMPIO S.C.A.R.L.", data="07/10/2026",
                motivo="Presenza di sedano non dichiarato in etichetta",
                avvertenze="Si invitano i consumatori allergici o intolleranti al SEDANO a non consumare il prodotto")
    disegna_modulo(t, dati)
    t.svuota()
    # carta intestata: logo largo e basso in alto (sopra il 75% dell'altezza), da ignorare
    pg.immagine_pdf(foto_logo(822, 220), 29, 730, 411, 110)
    # foto nel riquadro uno: una fettina sottile sopra, che tocca la foto (stesso oggetto tagliato in due)
    foto = foto_scatola_pasta(460, 360)
    pg.immagine_pdf(foto.crop((0, 0, 460, 10)), 37, 230, 230, 5)
    pg.immagine_pdf(foto.crop((0, 10, 460, 360)), 37, 55, 230, 175)
    return _costruisci([pg], "Modulo di richiamo (finto, con intestazione)")


def modulo_due_foto() -> bytes:
    doc = Documento()
    pg = Pagina(doc, LETTER)
    s = LETTER[1] / A4[1]
    t = TelaPdf(pg, s, (LETTER[0] - A4[0] * s) / 2, 0)
    dati = dict(DATI, marchio="Pesce Esempio s.r.l.", denominazione="Calamaro finto pulito aperto",
                osa="DISTRIBUZIONE FINTA S.R.L.", produttore="Pesce Esempio s.r.l.", data="23/09/2026",
                lotto="26-250XXXXX, 26-251XXXXX", stabilimento="ITX0X00 CE", sede="Via della Prova, 2 - 00000 Cittadella (XX)",
                scadenza="28/02/2029", peso="Cartone peso netto: 5,4 kg",
                motivo="Presenza di cadmio oltre i limiti previsti dalla normativa vigente",
                avvertenze="Non consumare il prodotto e riconsegnarlo al punto vendita")
    disegna_modulo(t, dati)
    t.svuota()
    # "immagine uno": la foto e' spezzata in tre pezzi che si toccano; "immagine due": una sola foto.
    # I due riquadri restano separati da un vuoto (11 pt): non vanno uniti.
    x1, x2 = t._x(FOTO1[0]) + 4, t._x(FOTO2[0]) + 4
    y_basso, y_alto = t._y(FOTO1[1] + FOTO1[3]) + 4, t._y(FOTO1[1]) - 4
    larg1 = t._x(FOTO1[0] + FOTO1[2]) - 4 - x1
    foto = foto_cartone(484, 360)
    alte = [(y_alto - y_basso) * f for f in (0.4, 0.4, 0.2)]
    y = y_alto
    for pezzo, a in zip(_fette(foto, 3), alte):
        pg.immagine_pdf(pezzo, x1, y - a, larg1, a)
        y -= a
    larg2 = t._x(FOTO2[0] + FOTO2[2]) - 4 - x2
    pg.immagine_pdf(foto_cartone(520, 360), x2, y_basso, larg2, y_alto - y_basso)
    return _costruisci([pg], "Modulo di richiamo (finto, due foto)")


def _strisce_modulo(pg: Pagina, valori: dict, regione_pdf: tuple, tagli: list[float]) -> None:
    """Il modulo compilato (senza riquadri foto) incollato a strisce: regione_pdf = (x, y_alto, larghezza, altezza)."""
    t = TelaImmagine(2.0)
    disegna_modulo(t, valori)
    pagina = t.im.crop((round(28 * 2), round(118 * 2), round(580 * 2), round(598 * 2)))
    x, y_alto, w, h = regione_pdf
    tot = sum(tagli)
    py, riga = y_alto, 0
    for taglio in tagli:
        a = h * taglio / tot
        fascia = pagina.crop((0, round(pagina.height * riga / tot), pagina.width, round(pagina.height * (riga + taglio) / tot)))
        pg.immagine_pdf(fascia, x, py - a, w, a)
        py -= a
        riga += taglio


def modulo_incollato_come_immagine() -> bytes:
    doc = Documento()
    pg = Pagina(doc, LETTER)
    dati = dict(DATI, marchio="Pasta Esempio", denominazione="Tortellini finti ai formaggi",
                osa="PASTIFICIO ESEMPIO S.R.L.", produttore="PASTIFICIO ESEMPIO S.R.L.", lotto="L0000 A1",
                stabilimento="Pastificio Esempio", sede="Via della Prova 3, Cittadella Finta (XX)",
                scadenza="10/03/2027", peso="250 g",
                motivo="Possibile presenza di corpi estranei in plastica", data="09/10/2026")
    # nessun testo: tre strisce del modulo (454 pt in tutto) e, sotto, la confezione come immagine a sé
    _strisce_modulo(pg, dati, (46, 772, 531, 454), [182, 181, 91])
    pg.immagine_pdf(foto_scatola_pasta(458, 580), 188, 21, 229, 290)
    return _costruisci([pg], "Modulo di richiamo (finto, incollato come immagine)")


def modulo_a_strisce() -> bytes:
    doc = Documento()
    pg = Pagina(doc, A4)
    dati = dict(DATI, marchio="Conserve Esempio", denominazione="Pesce all'olio di prova",
                osa="CONSERVE ESEMPIO S.R.L.", produttore="CONSERVE ESEMPIO S.R.L.", lotto="L 1234 B",
                stabilimento="Conserve Esempio", sede="Via della Prova 4, Cittadella Finta (XX)",
                scadenza="31/07/2028", peso="3 x 80 g", motivo="Presenza di corpi estranei metallici",
                data="19/10/2026")
    # tre strisce del modulo, con un po' di vuoto tra l'una e l'altra, e due immagini in basso:
    # la confezione (piu' grande) e una immagine larga accanto
    t = TelaImmagine(2.0)
    disegna_modulo(t, dati)
    pagina = t.im.crop((round(28 * 2), round(118 * 2), round(580 * 2), round(598 * 2)))
    lim = [0, 134, 303, 447]            # altezze in pt delle tre strisce: 134, 169, 144
    pos = [(756, 134), (611, 169), (432, 144)]
    for (y_alto, a), (i0, i1) in zip(pos, zip(lim, lim[1:])):
        fascia = pagina.crop((0, round(pagina.height * i0 / 447), pagina.width, round(pagina.height * i1 / 447)))
        pg.immagine_pdf(fascia, 36, y_alto - a, 523, a)
    pg.immagine_pdf(foto_confezione_multipla(482, 180), 318, 173, 241, 90)
    pg.immagine_pdf(foto_lattina(508, 344), 44, 91, 254, 172)
    return _costruisci([pg], "Modulo di richiamo (finto, a strisce)")


def modulo_su_sfondo_a_tutta_pagina() -> bytes:
    doc = Documento()
    pg = Pagina(doc, A4)
    # il modello vuoto (con i riquadri) come immagine grande quanto la pagina, appena fuori dal bordo
    t = TelaImmagine(2.0)
    disegna_modulo(t, None)
    pg.immagine_pdf(t.im, 0, -1, 595, 842)
    # solo i valori, come testo, sopra lo sfondo
    dati = {"data": "29/09/2026", "marchio": "Snack Esempio", "denominazione": "Snack Sticks finti (X/Y), 80g",
            "osa": "Supermercati Finti Italia", "lotto": "Lotto 260014 / 260015", "stabilimento": "XX 00.00000/XX UE",
            "produttore": "Salumi Esempio SA", "sede": "c/Via de la Prueba 1, Cittadella - Finta, Spagna",
            "scadenza": "25/12/2026 - 26/12/2026",
            "motivo": "Riscontrate tracce di proteine del latte non dichiarate.", "peso": "80g",
            "avvertenze": "Si invitano i clienti a non consumare il prodotto e restituirlo al punto vendita."}
    t = TelaPdf(pg)
    disegna_modulo(t, dati, etichette=False)
    t.svuota()
    # le foto vere: due confezioni alte e strette nei riquadri in basso
    for x in (89, 363):
        pg.immagine_pdf(foto_snack(141 * 2, 188 * 2), x, 30, 141, 188)
    return _costruisci([pg], "Modulo di richiamo (finto, su sfondo a tutta pagina)")


def modulo_scansione() -> bytes:
    doc = Documento()
    pg = Pagina(doc, (595.44, 841.68))
    dati = dict(DATI, marchio="Latticini Esempio", denominazione="Formaggio finto fresco",
                osa="LATTICINI ESEMPIO S.R.L.", produttore="LATTICINI ESEMPIO S.R.L.", lotto="L2026-0042",
                stabilimento="Latticini Esempio", sede="Via della Prova 5, Cittadella Finta (XX)",
                scadenza="15/11/2026", peso="200 g", motivo="Presenza di Listeria monocytogenes", data="12/10/2026")
    pg.immagine_pdf(_scansione(dati, 1), 0, 0, 595.44, 841.68)
    return _costruisci([pg], "Modulo di richiamo (finto, scansione)")


def scansione_con_foto_sovrapposta() -> bytes:
    doc = Documento()
    pg = Pagina(doc, (595.2, 841.44))
    dati = dict(DATI, marchio="Frutta Esempio", denominazione="Succo finto di frutta", osa="FRUTTA ESEMPIO S.P.A.",
                produttore="FRUTTA ESEMPIO S.P.A.", lotto="L0042", stabilimento="Frutta Esempio",
                sede="Via della Prova 6, Cittadella Finta (XX)", scadenza="01/06/2027", peso="1 l",
                motivo="Rilevata contaminazione da muffe", data="14/10/2026")
    pg.immagine_pdf(_scansione(dati, 2, 0.3), 0, 0, 595.2, 841.44)
    # un'altra immagine in mezzo alla pagina (la "foto") e una minuscola, sopra la scansione
    pg.immagine_pdf(foto_paesaggio(422 * 2, 382 * 2), 56, 293, 422, 382)
    pg.immagine_pdf(foto_logo(76, 32), 148, 132, 19, 8)
    return _costruisci([pg], "Modulo di richiamo (finto, scansione con foto)")


FILE = {
    "modulo_testo.pdf": modulo_testo,
    "modulo_compilabile.pdf": modulo_compilabile,
    "modulo_con_intestazione.pdf": modulo_con_intestazione,
    "modulo_due_foto.pdf": modulo_due_foto,
    "modulo_incollato_come_immagine.pdf": modulo_incollato_come_immagine,
    "modulo_a_strisce.pdf": modulo_a_strisce,
    "modulo_su_sfondo_a_tutta_pagina.pdf": modulo_su_sfondo_a_tutta_pagina,
    "modulo_scansione.pdf": modulo_scansione,
    "scansione_con_foto_sovrapposta.pdf": scansione_con_foto_sovrapposta,
}


def main(cartella: Path = USCITA) -> int:
    cartella.mkdir(parents=True, exist_ok=True)
    for vecchio in cartella.glob("*.pdf"):
        if vecchio.name not in FILE:
            vecchio.unlink()                 # solo i file generati dallo script restano qui
    for nome, genera in FILE.items():
        (cartella / nome).write_bytes(genera())
        print("scritto", nome)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else USCITA))
