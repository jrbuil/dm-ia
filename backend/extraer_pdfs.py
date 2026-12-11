import pymupdf
from pathlib import Path

PDFS = Path("data/pdfs")
SALIDA = Path("data/texto")

for pdf in sorted(PDFS.glob("*Jugador*.pdf")):
    doc = pymupdf.open(pdf)
    partes = []
    for i, pag in enumerate(doc, start=1):
        try:
            texto = pag.get_text().strip()
        except Exception as e:
            texto = f"[[ERROR: {e}]]"
        partes.append(f"[[PAGINA {i}]]\n{texto}")
    (SALIDA / f"{pdf.stem}.txt").write_text("\n\n".join(partes), encoding="utf-8")
    print(pdf.name, len(doc), "págs")