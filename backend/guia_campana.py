import sys, hashlib
from pathlib import Path
import anthropic
from dotenv import load_dotenv
import config

load_dotenv(override=True)
client = anthropic.Anthropic()

MODELO_EXTRACCION = config.MODELO_RESUMEN
MODELO_GUIA = getattr(config, "MODELO_GUIA", config.MODELO_RESUMEN)
SALIDA = Path("data/campana.md")
REVISION = Path("data/campana_revision.md")
PARCIAL = Path("data/campana_parcial.md")
NOTAS = Path("data/campana_notas")
NOTAS.mkdir(parents=True, exist_ok=True)
TANDA, SOLAPE = 6, 1


def paginas():
    """Une OCR y transcripciones con visión; la transcripción manda si existe."""
    ocr, limpias = {}, {}
    for d in Path("data/texto").glob("*Eberron*"):
        if d.is_dir():
            for f in d.glob("pagina_*.txt"):
                ocr[int(f.stem.split("_")[1])] = f.read_text(encoding="utf-8")
    for d in Path("data/reglas_clave").glob("*Eberron*"):
        if d.is_dir():
            for f in d.glob("pagina_*.md"):
                if f.stat().st_size > 0:
                    limpias[int(f.stem.split("_")[1])] = f.read_text(encoding="utf-8")
    return sorted({**ocr, **limpias}.items()), len(limpias), len(ocr)


def _stream(args):
    with client.messages.stream(**args) as s:
        return s.get_final_message()


def llamar(modelo, sistema, usuario, max_tokens):
    t = config.thinking_off(modelo)
    args = dict(model=modelo, max_tokens=max_tokens, system=sistema,
                messages=[{"role": "user", "content": usuario}])
    if t:
        args["extra_body"] = {"thinking": t}
    try:
        r = _stream(args)
    except anthropic.BadRequestError as ex:
        if not t:
            raise
        print(f"[AVISO] {modelo} rechazó thinking={t}: {ex}\n        Reintento sin ese parámetro.")
        args.pop("extra_body")
        r = _stream(args)
    texto = "".join(b.text for b in r.content if b.type == "text").strip()
    if r.stop_reason == "max_tokens" or not texto:
        PARCIAL.write_text(texto or "(vacío)", encoding="utf-8")
        raise RuntimeError(f"{modelo}: stop_reason={r.stop_reason}, salida={r.usage.output_tokens} tokens, "
                           f"bloques={[b.type for b in r.content]} (lo recibido, en {PARCIAL})")
    return texto


EXTRAER = (
    "Eres analista de aventuras de rol (D&D 3.5, Eberron). Del fragmento que te doy, extrae en Markdown, SIN "
    "inventar nada y sin copiar párrafos literales:\n"
    "- Escenas o encuentros en orden: lugar, qué ocurre y cómo se desencadena.\n"
    "- PNJ: nombre, rol, motivación, lo que saben y secretos.\n"
    "- Criaturas: nombre y cantidad (sin estadísticas).\n"
    "- Pruebas de habilidad y su CD, trampas y secretos, con lo que se obtiene al superarlas.\n"
    "- Pistas que llevan a la siguiente escena, tesoro y recompensas, consecuencias y ramificaciones.\n"
    "Indica entre paréntesis la página de origen de cada dato. Si el texto está dañado por el OCR o algo no "
    "está claro, escribe «(dudoso)» en lugar de adivinarlo."
)

FUSIONAR = (
    "Eres el escribano de un Dungeon Master. Con las notas por tandas de una aventura (algunas tandas se "
    "solapan en una página; no dupliques lo repetido), escribe la GUÍA DE CAMPAÑA definitiva en Markdown, "
    "máximo 2500 palabras, con esta estructura exacta:\n"
    "# GUÍA DE CAMPAÑA (solo DM)\n"
    "## Premisa y objetivo\n## Antagonistas y motivaciones\n"
    "## Estructura\n"
    "### G1. Título (págs. X-Y)\n- Objetivo:\n- Lugar:\n- Qué ocurre:\n- PNJ:\n- Criaturas:\n"
    "- Pruebas y CD:\n- Secretos:\n- Pistas hacia la siguiente:\n- Tesoro:\n- Desenlaces posibles:\n"
    "(una entrada por escena o encuentro, numeradas G1, G2... en el orden de la aventura)\n"
    "## PNJ clave\n## Cómo reconducir a los jugadores\n"
    "Conserva exactamente nombres, lugares y cifras. No inventes: si las notas son contradictorias o "
    "dudosas, márcalo con «(por verificar)». Responde solo con la guía, sin comentarios previos."
)

REVISAR = (
    "Eres revisor de una guía de campaña de rol. Compara la GUÍA con las NOTAS de origen y responde en "
    "Markdown, sin modificar la guía, con estas secciones: ## Omisiones (escenas, PNJ, pistas o CD de las "
    "notas que faltan en la guía), ## Contradicciones, ## Datos añadidos que no figuran en las notas, "
    "## Datos dudosos o por verificar, ## Orden de las escenas (¿es coherente?). Sé concreto: cita la "
    "escena (G1, G2...) y la página. Si una sección no tiene problemas, escribe «Sin hallazgos»."
)


def extraer(pags, rehacer):
    notas, paso = [], TANDA - SOLAPE
    for i in range(0, len(pags), paso):
        grupo = pags[i:i + TANDA]
        if not grupo or (i > 0 and len(grupo) <= SOLAPE):
            break
        texto = "\n\n".join(f"[PÁG. {n}]\n{t}" for n, t in grupo)
        clave = hashlib.sha1(texto.encode("utf-8")).hexdigest()[:10]
        f = NOTAS / f"tanda_{grupo[0][0]:03d}_{grupo[-1][0]:03d}_{clave}.md"
        if f.exists() and not rehacer:
            print(f"Tanda págs. {grupo[0][0]}-{grupo[-1][0]}: ya hecha (caché)")
            notas.append(f.read_text(encoding="utf-8"))
        else:
            print(f"Tanda págs. {grupo[0][0]}-{grupo[-1][0]}…")
            r = llamar(MODELO_EXTRACCION, EXTRAER, texto, 5000)
            f.write_text(r, encoding="utf-8")
            notas.append(r)
        if i + TANDA >= len(pags):
            break
    return notas


def con_respaldo(sistema, usuario, max_tokens):
    """Prueba con el modelo de la guía y, si falla, con el de extracción."""
    try:
        return llamar(MODELO_GUIA, sistema, usuario, max_tokens)
    except RuntimeError as ex:
        print("[AVISO]", ex)
        if MODELO_GUIA == MODELO_EXTRACCION:
            raise
        print("Reintentando con", MODELO_EXTRACCION)
        return llamar(MODELO_EXTRACCION, sistema, usuario, max_tokens)


if __name__ == "__main__":
    rehacer = "--rehacer" in sys.argv
    pags, n_limpias, n_ocr = paginas()
    if not pags:
        print("No hay páginas de Eberron en data/texto ni data/reglas_clave")
        sys.exit(1)
    print(f"{len(pags)} páginas · {n_limpias} transcritas con visión · {n_ocr} con OCR")
    if n_limpias < len(pags):
        print(f"[AVISO] {len(pags) - n_limpias} páginas usan OCR (menos fiable). Para mejorar la guía: "
              'python backend/transcribir_paginas.py "Eberron" 1 50')

    notas = extraer(pags, rehacer)
    todas = "\n\n=====\n\n".join(notas)

    print("Fusionando la guía…")
    guia = con_respaldo(FUSIONAR, todas, 16000)
    SALIDA.write_text(guia, encoding="utf-8")
    print("Guía guardada en", SALIDA)

    print("Revisando la guía…")
    try:
        rev = con_respaldo(REVISAR, f"GUÍA:\n{guia}\n\nNOTAS:\n{todas}", 8000)
        REVISION.write_text(rev, encoding="utf-8")
        print("Revisión guardada en", REVISION)
    except RuntimeError as ex:
        print("[AVISO] No se pudo generar la revisión (la guía sí está guardada):", ex)