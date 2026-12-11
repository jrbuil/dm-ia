import sys, base64, time
from pathlib import Path
import pymupdf
import anthropic
from dotenv import load_dotenv

load_dotenv(override=True)
client = anthropic.Anthropic()

PDFS = Path("data/pdfs")
SALIDA = Path("data/reglas_clave")
MODELO = "claude-haiku-5-5"
DPI = 150

PROMPT = (
    "Transcribe fielmente esta página de un manual de rol (D&D 3.5, en español). "
    "Respeta el orden de lectura por columnas (primero la izquierda, luego la derecha). "
    "Convierte las tablas a tablas Markdown conservando todas las cifras y signos (+/-). "
    "No resumas, no añadas comentarios. Ignora ilustraciones y marcos. "
    "Devuelve solo el texto transcrito en Markdown."
)


def extraer_texto(resp):
    return "".join(b.text for b in resp.content if b.type == "text")


def transcribir(pagina):
    png = pagina.get_pixmap(dpi=DPI).tobytes("png")
    resp = client.messages.create(
        model=MODELO,
        max_tokens=6000,
        thinking={"type": "disabled"},   # solo válido en Haiku 5.5
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(png).decode()}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    return extraer_texto(resp).strip(), resp.usage, resp.stop_reason


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print('Uso: python backend/transcribir_paginas.py "<parte del nombre>" <desde> <hasta>')
        sys.exit(1)
    clave, desde, hasta = sys.argv[1].lower(), int(sys.argv[2]), int(sys.argv[3])
    pdf = next((p for p in PDFS.glob("*.pdf") if clave in p.name.lower()), None)
    if not pdf:
        print("Ningún PDF coincide con", clave)
        sys.exit(1)

    carpeta = SALIDA / pdf.stem
    carpeta.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(pdf)
    print("max_tokens=6000, thinking=disabled")   # para comprobar que es la versión nueva
    tin = tout = 0
    for n in range(desde, hasta + 1):
        f = carpeta / f"pagina_{n:04d}.md"
        if f.exists() and f.stat().st_size > 0:
            continue
        try:
            texto, uso, motivo = transcribir(doc[n - 1])
        except Exception as e:
            print(f"\npág {n}: ERROR {e}")
            continue
        tin += uso.input_tokens
        tout += uso.output_tokens
        if motivo == "max_tokens" or not texto:
            print(f"\n[AVISO] pág {n}: cortada o vacía ({motivo}, {uso.output_tokens} tokens salida). No se guarda.")
            continue
        f.write_text(texto, encoding="utf-8")
        print(f"pág {n}/{hasta} · {uso.output_tokens} tokens salida · acumulado {tin}/{tout}", end="\r")
        time.sleep(0.3)
    print(f"\nListo. Tokens totales: {tin} entrada, {tout} salida")