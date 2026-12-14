"""Foto del prodotto ritagliata dal modulo PDF: mai foto prese altrove o generate (spec, sezione 12)."""
import pypdfium2 as pdfium
import pypdfium2.raw as raw
from PIL import Image, ImageChops

SCALA = 6
SOGLIA_BIANCO = 12
MAX_COPERTURA = 0.6      # oltre: l'immagine è la pagina intera (scansione), non la foto del prodotto
TOLLERANZA = 3           # punti: strisce più vicine di così sono la stessa foto
FASCIA_INTESTAZIONE = 0.75   # immagini tutte sopra questa altezza della pagina: logo della carta intestata
ZONA_FOTO = 0.4              # PDF senza testo: le foto stanno tutte sotto questa altezza (riquadri in basso)


def _area(b: tuple) -> float:
    return (b[2] - b[0]) * (b[3] - b[1])


def _foto_separate(riquadri: list[tuple]) -> list[tuple]:
    """Unisce le strisce che si toccano: il modulo spezza una foto in tante strisce, ma ha due riquadri
    ("immagine uno" e "immagine due") che vanno tenuti distinti."""
    gruppi = [list(r) for r in riquadri]
    unito = True
    while unito:
        unito = False
        for i in range(len(gruppi)):
            for j in range(i + 1, len(gruppi)):
                a, b = gruppi[i], gruppi[j]
                if (a[0] - TOLLERANZA <= b[2] and b[0] - TOLLERANZA <= a[2]
                        and a[1] - TOLLERANZA <= b[3] and b[1] - TOLLERANZA <= a[3]):
                    gruppi[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del gruppi[j]
                    unito = True
                    break
            if unito:
                break
    return [tuple(g) for g in gruppi]


def foto_prodotto(pdf: bytes, altezza_max: int = 1200) -> Image.Image | None:
    doc = pdfium.PdfDocument(pdf)
    try:
        # senza testo il PDF è una scansione o un modulo incollato come immagine (a strisce)
        senza_testo = not any(p.get_textpage().get_text_range().strip() for p in doc)
        for page in doc:
            w, h = page.get_size()
            riquadri = [b for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=5)
                        if (b := o.get_bounds())[1] < FASCIA_INTESTAZIONE * h]
            if senza_testo:
                # una pagina scansionata intera non si ritaglia; delle strisce incollate valgono solo le immagini
                # nei riquadri "Inserire immagine" in basso: le altre sono pezzi del modulo
                if any((b[2] - b[0]) * (b[3] - b[1]) > MAX_COPERTURA * w * h for b in riquadri):
                    return None
                riquadri = [b for b in riquadri if b[3] <= ZONA_FOTO * h]
            else:
                # modulo con testo disegnato su un'immagine grande quanto la pagina (il modello vuoto con i
                # riquadri): è lo sfondo, non una foto; le foto vere sono le immagini nei riquadri
                riquadri = [b for b in riquadri if _area(b) <= MAX_COPERTURA * w * h]
            if not riquadri:
                continue
            # la foto più grande (a parità, la più a sinistra: "immagine uno")
            sx, sy, dx, dy = max(_foto_separate(riquadri), key=lambda g: ((g[2] - g[0]) * (g[3] - g[1]), -g[0]))
            if (dx - sx) * (dy - sy) > MAX_COPERTURA * w * h:
                return None
            # restano solo le immagini: niente scritte del modulo ("Inserire immagine uno:") né cornici,
            # né lo sfondo a tutta pagina dei moduli con testo
            for o in list(page.get_objects(max_depth=1)):
                if o.type in (raw.FPDF_PAGEOBJ_TEXT, raw.FPDF_PAGEOBJ_PATH) or (
                        o.type == raw.FPDF_PAGEOBJ_IMAGE and not senza_testo
                        and _area(o.get_bounds()) > MAX_COPERTURA * w * h):
                    page.remove_obj(o)
                    o.close()
            page.gen_content()
            img = page.render(scale=SCALA).to_pil().convert("RGB")
            # le coordinate del PDF partono dal basso
            img = img.crop((int(sx * SCALA), int((h - dy) * SCALA), int(dx * SCALA), int((h - sy) * SCALA)))
            bianco = Image.new("RGB", img.size, (255, 255, 255))
            bbox = ImageChops.difference(img, bianco).convert("L").point(lambda v: 255 if v > SOGLIA_BIANCO else 0).getbbox()
            if not bbox:
                return None
            img = img.crop(bbox)
            if img.height > altezza_max:
                img = img.resize((round(img.width * altezza_max / img.height), altezza_max), Image.LANCZOS)
            return img
        return None
    finally:
        doc.close()
