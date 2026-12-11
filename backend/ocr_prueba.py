import pymupdf, pytesseract, io
from PIL import Image
from pathlib import Path

pytesseract.pytesseract.tesseract_cmd = r"C:\Users\jramon.buil\AppData\Local\Tesseract-OCR\tesseract.exe"

PDF = Path("data/pdfs/D&D 3.5 - Manual de Monstruos I.pdf")
PAGINAS = [20, 21, 50, 100, 200]   # índices base 0; ajusta si quieres

doc = pymupdf.open(PDF)
for n in PAGINAS:
    pix = doc[n].get_pixmap(dpi=300)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    texto = pytesseract.image_to_string(img, lang="spa", config="--psm 3")
    print(f"\n===== PÁGINA {n+1} =====\n{texto[:1500]}")