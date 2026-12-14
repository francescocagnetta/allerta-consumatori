import io
from pathlib import Path

from allerta.foto import SCALA, foto_prodotto

FIX = Path(__file__).parent / "fixtures" / "pdf"


def test_foto_ritagliata():
    im = foto_prodotto((FIX / "modulo_testo.pdf").read_bytes())
    assert im is not None
    assert im.height > im.width and im.height <= 1200
    bordo = [im.getpixel((x, 0)) for x in range(im.width)] + [im.getpixel((0, y)) for y in range(im.height)]
    assert any(sum(p[:3]) < 3 * 240 for p in bordo)          # il bianco attorno è stato tolto


def test_scansione_nessuna_foto():
    assert foto_prodotto((FIX / "modulo_scansione.pdf").read_bytes()) is None


def test_pdf_senza_immagini_nessuna_foto():
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument.new()
    doc.new_page(595, 842)
    out = io.BytesIO()
    doc.save(out)
    assert foto_prodotto(out.getvalue()) is None


def test_due_riquadri_una_sola_foto():
    # "immagine uno" e "immagine due" del modulo: si tiene la foto più grande, non l'unione con il vuoto in mezzo
    im = foto_prodotto((FIX / "modulo_due_foto.pdf").read_bytes())
    assert im is not None and im.width < 2 * im.height


def test_logo_in_intestazione_ignorato():
    # carta intestata dell'azienda in alto, foto del prodotto nel riquadro in basso: si prende la foto
    im = foto_prodotto((FIX / "modulo_con_intestazione.pdf").read_bytes())
    assert im is not None and im.width < 2 * im.height      # il logo è largo e basso (3:1), la foto no


def test_modulo_incollato_come_immagine_foto_in_basso():
    # nessun testo nel PDF, ma il modulo è incollato a strisce e la foto della confezione è un'immagine a sé,
    # nei riquadri in basso: si usa (decisione dell'utente, 21/10/2026)
    im = foto_prodotto((FIX / "modulo_incollato_come_immagine.pdf").read_bytes())
    assert im is not None and im.height > im.width                  # la confezione di pasta, verticale


def test_modulo_a_strisce_prende_la_confezione_non_le_strisce():
    im = foto_prodotto((FIX / "modulo_a_strisce.pdf").read_bytes())
    assert im is not None and 1.2 < im.width / im.height < 1.8       # la scatoletta, non una striscia


def test_modulo_su_sfondo_a_tutta_pagina_prende_la_foto():
    # modulo con testo, disegnato su un'immagine grande quanto la pagina (il modello vuoto, con i riquadri):
    # quell'immagine è lo sfondo, non una foto; le foto vere sono nei riquadri in basso (caso del 22/10/2026)
    im = foto_prodotto((FIX / "modulo_su_sfondo_a_tutta_pagina.pdf").read_bytes(), altezza_max=10_000)
    assert im is not None
    assert im.height < 841 * SCALA / 3                               # un riquadro, non la pagina intera
    assert im.height > 2 * im.width                                  # una confezione sola, alta e stretta


def test_scansione_con_altre_immagini_nessuna_foto():
    # una pagina intera scansionata (qui con un'immagine in più sopra): nessun ritaglio affidabile
    assert foto_prodotto((FIX / "scansione_con_foto_sovrapposta.pdf").read_bytes()) is None
