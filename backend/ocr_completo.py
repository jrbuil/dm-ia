import sys, io, re, time
from pathlib import Path
import numpy as np
import pymupdf
import pytesseract
from PIL import Image

pytesseract.pytesseract.tesseract_cmd = r"C:\Users\jramon.buil\AppData\Local\Tesseract-OCR\tesseract.exe"

PDFS = Path("data/pdfs")
SALIDA = Path("data/texto")
DPI = 300


def renderizar(pagina):
    pix = pagina.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)


def recortar_margenes(gris):
    tinta = gris < 140
    ys, xs = np.where(tinta)
    if len(xs) == 0:
        return gris
    m = 10
    return gris[max(ys.min() - m, 0): ys.max() + m, max(xs.min() - m, 0): xs.max() + m]


def buscar_hueco_central(gris, forzar=True):
    """Devuelve la x de la calle central. Con forzar=True siempre parte la página
    por el mínimo de tinta de la zona central (libros de dos columnas)."""
    h, w = gris.shape
    cuerpo = gris[int(h * 0.08): int(h * 0.92)]
    tinta = (cuerpo < 140).mean(axis=0)
    k = max(int(w * 0.006), 3)
    suave = np.convolve(tinta, np.ones(k) / k, mode="same")

    ini, fin = int(w * 0.42), int(w * 0.58)
    zona = suave[ini:fin]
    x = ini + int(np.argmin(zona))

    if forzar:
        return x

    media = (suave[int(w * 0.08): int(w * 0.35)].mean() + suave[int(w * 0.65): int(w * 0.92)].mean()) / 2
    if media > 0 and zona.min() < 0.25 * media:
        return x
    return None

def limpiar(texto):
    lineas = []
    for l in texto.splitlines():
        l = l.strip()
        letras = sum(c.isalpha() for c in l)
        if len(l) < 3 or letras < 3:
            continue
        if letras / len(l) < 0.5:
            continue
        lineas.append(l)
    t = "\n".join(lineas)
    t = re.sub(r"-\n(?=[a-záéíóúñ])", "", t)       # unir palabras partidas
    return t


def ocr(gris):
    return pytesseract.image_to_string(Image.fromarray(gris), lang="spa", config="--psm 4")


def procesar_pagina(pagina):
    gris = recortar_margenes(renderizar(pagina))
    x = buscar_hueco_central(gris)
    if x is None:
        texto = ocr(gris)
    else:
        texto = ocr(gris[:, :x]) + "\n" + ocr(gris[:, x:])
    return limpiar(texto), (2 if x else 1)


def procesar_libro(pdf, desde=None, hasta=None):
    doc = pymupdf.open(pdf)
    carpeta = SALIDA / pdf.stem
    carpeta.mkdir(parents=True, exist_ok=True)
    total = len(doc)
    desde = desde or 1
    hasta = hasta or total
    t0, hechas = time.time(), 0
    for n in range(desde, hasta + 1):
        f = carpeta / f"pagina_{n:04d}.txt"
        if f.exists():
            continue
        try:
            texto, cols = procesar_pagina(doc[n - 1])
        except Exception as e:
            texto, cols = f"[[ERROR OCR: {e}]]", 0
        f.write_text(texto, encoding="utf-8")
        hechas += 1
        media = (time.time() - t0) / hechas
        resto = (hasta - n) * media / 60
        print(f"{pdf.stem[:35]} pág {n}/{hasta} ({cols} col) · ~{resto:.0f} min restantes", end="\r")
    print()
    # Unificar en un solo fichero con marcas de página
    partes = []
    for f in sorted(carpeta.glob("pagina_*.txt")):
        num = int(f.stem.split("_")[1])
        partes.append(f"[[PAGINA {num}]]\n{f.read_text(encoding='utf-8')}")
    (SALIDA / f"{pdf.stem}.txt").write_text("\n\n".join(partes), encoding="utf-8")
    print("Unificado en", SALIDA / f"{pdf.stem}.txt")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python backend/ocr_completo.py <parte del nombre> [desde] [hasta]")
        sys.exit(1)
    clave = sys.argv[1].lower()
    desde = int(sys.argv[2]) if len(sys.argv) > 2 else None
    hasta = int(sys.argv[3]) if len(sys.argv) > 3 else None
    candidatos = [p for p in PDFS.glob("*.pdf") if clave in p.name.lower()]
    if not candidatos:
        print("Ningún PDF coincide con", clave)
        sys.exit(1)
    for pdf in candidatos:
        procesar_libro(pdf, desde, hasta)