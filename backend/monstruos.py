import sys, re, json, base64, unicodedata
from pathlib import Path
import pymupdf
import anthropic
from dotenv import load_dotenv
import config, rag

load_dotenv(override=True)
client = anthropic.Anthropic()

PDFS = Path("data/pdfs")
GUIA = Path("data/campana.md")
LISTA = Path("data/monstruos_lista.txt")
SALIDA = Path("data/monstruos")
SALIDA.mkdir(parents=True, exist_ok=True)
MODELO = config.MODELO_RESUMEN       # Haiku
DPI = 150
MAX_CANDIDATAS = 5
_docs = {}

PROMPT_LISTA = (
    "De esta guía de campaña, lista las criaturas (monstruos, animales, muertos vivientes, constructos, "
    "aberraciones, etc.) que aparecen y que tendrían ficha en un Manual de Monstruos de D&D 3.5. Nombres en "
    "español, en singular, tal como aparecen en el texto. No incluyas PNJ con nombre propio. "
    "Responde SOLO con un array JSON de cadenas."
)


def prompt_ficha(nombre):
    return (
        f"Esta es una página de un Manual de Monstruos de D&D 3.5 en español (dos columnas). Busca la ficha de "
        f"estadísticas de la criatura «{nombre}» (cabecera con tipo y tamaño, dados de golpe, CA, ataque, "
        f"salvaciones, etc.). Si la ficha de «{nombre}» NO está en esta página (aunque se la mencione), responde "
        f"exactamente: NO_ENCONTRADA\n\n"
        f"Si está, transcribe SOLO esa criatura, en Markdown y en el orden de lectura correcto: nombre, tipo y "
        f"tamaño, todas las líneas de estadísticas (dados de golpe, iniciativa, velocidad, CA, ataque base/presa, "
        f"ataque, ataque completo, espacio/alcance, ataques y cualidades especiales, salvaciones, características, "
        f"habilidades, dotes, entorno, organización, valor de desafío, tesoro, alineamiento, avance, ajuste de "
        f"nivel) y el texto de la sección Combate. Conserva exactamente cifras, signos (+/-) y nombres. No "
        f"incluyas otras criaturas ni ilustraciones. Sin comentarios. Si la ficha queda cortada al final de la "
        f"página, termina con la línea [CONTINÚA]."
    )


def prompt_continuacion(nombre):
    return (
        f"La ficha de la criatura «{nombre}» continúa en esta página. Transcribe SOLO la continuación (desde el "
        f"principio de la página hasta donde termina «{nombre}», sin incluir la siguiente criatura), en Markdown "
        f"y conservando cifras y signos. Si en esta página no hay continuación, responde exactamente: "
        f"NO_ENCONTRADA. Sin comentarios."
    )


def prompt_eberron(nombre):
    return (
        f"Del texto de estas páginas de una aventura de D&D 3.5 en español, extrae el bloque de estadísticas de "
        f"la criatura «{nombre}» (o de sus variantes con ese nombre): PG, iniciativa, velocidad, CA, ataques, "
        f"salvaciones, cualidades especiales, habilidades, dotes y cualquier nota de combate o plantilla "
        f"aplicada. Transcribe fielmente, en Markdown, conservando cifras y signos. No inventes ni completes con "
        f"datos de otros libros. Si las páginas solo mencionan la criatura sin darle estadísticas, responde "
        f"exactamente: NO_ENCONTRADA. Sin comentarios."
    )


def _crear(contenido, max_tokens):
    t = config.thinking_off(MODELO)
    r = client.messages.create(
        model=MODELO, max_tokens=max_tokens,
        messages=[{"role": "user", "content": contenido}],
        **({"extra_body": {"thinking": t}} if t else {}))
    if r.stop_reason == "max_tokens":
        raise RuntimeError("respuesta cortada por límite de tokens")
    return "".join(b.text for b in r.content if b.type == "text").strip()


def norm(texto):
    s = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def slug(texto):
    return re.sub(r"[^a-z0-9]+", "_", norm(texto)).strip("_") or "criatura"


def pagina_png(libro, pag):
    if libro not in _docs:
        _docs[libro] = pymupdf.open(PDFS / f"{libro}.pdf")
    return _docs[libro][pag - 1].get_pixmap(dpi=DPI).tobytes("png")


def vision(png, prompt):
    return _crear([
        {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                     "data": base64.b64encode(png).decode()}},
        {"type": "text", "text": prompt}], 6000)


def candidatas(nombre):
    vistos, res = set(), []
    for r in rag.buscar(nombre, libro="Monstruos", n=10):
        if "Fichas" in r["libro"]:
            continue
        clave = (r["libro"], r["pagina"])
        if clave not in vistos:
            vistos.add(clave)
            res.append(clave)
    return res[:MAX_CANDIDATAS]


def hacer_ficha(nombre):
    destino = SALIDA / f"{slug(nombre)}.md"
    if destino.exists():
        print(f"  {nombre}: ya existe, se omite")
        return True
    cands = candidatas(nombre)
    if not cands:
        print(f"  {nombre}: sin páginas candidatas en el índice")
        return False
    for libro, pag in cands:
        try:
            texto = vision(pagina_png(libro, pag), prompt_ficha(nombre))
        except Exception as ex:
            print(f"  {nombre}: error en {libro} pág. {pag}: {ex}")
            continue
        if texto.startswith("NO_ENCONTRADA"):
            continue
        if "[CONTINÚA]" in texto:
            texto = texto.replace("[CONTINÚA]", "").rstrip()
            try:
                extra = vision(pagina_png(libro, pag + 1), prompt_continuacion(nombre))
                if not extra.startswith("NO_ENCONTRADA"):
                    texto += "\n\n" + extra
            except Exception as ex:
                print(f"  {nombre}: no se pudo leer la página siguiente: {ex}")
        destino.write_text(f"# {nombre}\n*Fuente: {libro}, pág. {pag}*\n\n{texto}\n", encoding="utf-8")
        print(f"  {nombre}: OK ({libro}, pág. {pag})")
        return True
    print(f"  {nombre}: NO ENCONTRADA tras revisar {len(cands)} páginas candidatas")
    return False


# ---------- fichas desde el libro de Eberron (texto ya transcrito) ----------
def paginas_eberron():
    carpetas = [d for d in Path("data/reglas_clave").glob("*Eberron*") if d.is_dir()]
    patron = "pagina_*.md"
    if not carpetas:
        carpetas = [d for d in Path("data/texto").glob("*Eberron*") if d.is_dir()]
        patron = "pagina_*.txt"
    res = []
    for d in carpetas:
        for f in sorted(d.glob(patron)):
            res.append((int(f.stem.split("_")[1]), f.read_text(encoding="utf-8")))
    return sorted(res)


def buscar_en_eberron(nombre, pags):
    n = norm(nombre)
    exactas = [(p, t) for p, t in pags if n in norm(t)]
    if exactas:
        return exactas[:3]
    toks = [w for w in re.findall(r"\w+", n) if len(w) > 3]
    if not toks:
        return []
    return [(p, t) for p, t in pags if all(w in norm(t) for w in toks)][:3]


def ficha_eberron(nombre, pags):
    destino = SALIDA / f"{slug(nombre)}.md"
    if destino.exists():
        return True
    hallazgos = buscar_en_eberron(nombre, pags)
    if not hallazgos:
        print(f"  {nombre}: no aparece en el texto de Eberron")
        return False
    texto_pags = "\n\n".join(f"[PÁG. {p}]\n{t}" for p, t in hallazgos)
    try:
        texto = _crear(f"{prompt_eberron(nombre)}\n\nPÁGINAS:\n{texto_pags}", 3000)
    except Exception as ex:
        print(f"  {nombre}: error: {ex}")
        return False
    if texto.startswith("NO_ENCONTRADA"):
        print(f"  {nombre}: mencionada en págs. {[p for p, _ in hallazgos]} pero sin estadísticas")
        return False
    primera = hallazgos[0][0]
    destino.write_text(f"# {nombre}\n*Fuente: Eberron (campaña), pág. {primera}*\n\n{texto}\n", encoding="utf-8")
    print(f"  {nombre}: OK (Eberron, págs. {[p for p, _ in hallazgos]})")
    return True


def leer_lista():
    if not LISTA.exists():
        print("No hay lista. Ejecuta primero: python backend/monstruos.py lista")
        sys.exit(1)
    return [l.strip() for l in LISTA.read_text(encoding="utf-8").splitlines() if l.strip()]


def crear_lista():
    if not GUIA.exists():
        print("Falta data/campana.md")
        return
    texto = _crear(f"{PROMPT_LISTA}\n\nGUÍA:\n{GUIA.read_text(encoding='utf-8')}", 2000)
    m = re.search(r"\[.*\]", texto, re.S)
    if not m:
        print("La respuesta no contiene un array JSON:", texto[:300])
        return
    nombres = sorted({n.strip() for n in json.loads(m.group(0)) if n.strip()}, key=str.lower)
    LISTA.write_text("\n".join(nombres) + "\n", encoding="utf-8")
    print(f"{len(nombres)} criaturas guardadas en {LISTA}:")
    print("\n".join(" - " + n for n in nombres))
    print("\nRevisa y edita ese fichero (una criatura por línea) antes de generar las fichas.")


if __name__ == "__main__":
    comandos = ("lista", "fichas", "eberron")
    if len(sys.argv) < 2 or sys.argv[1] not in comandos:
        print('Uso:\n  python backend/monstruos.py lista\n  python backend/monstruos.py fichas ["Nombre"]\n'
              '  python backend/monstruos.py eberron ["Nombre"]   (criaturas sin ficha, desde el libro de Eberron)')
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "lista":
        crear_lista()
    else:
        nombres = [" ".join(sys.argv[2:])] if len(sys.argv) > 2 else leer_lista()
        if cmd == "fichas":
            print(f"Procesando {len(nombres)} criaturas en los manuales…")
            fallos = [n for n in nombres if not hacer_ficha(n)]
        else:
            pend = [n for n in nombres if not (SALIDA / f"{slug(n)}.md").exists()]
            print(f"{len(pend)} criaturas sin ficha; buscando en Eberron…")
            pags = paginas_eberron()
            if not pags:
                print("No se encuentran las páginas de Eberron")
                sys.exit(1)
            fallos = [n for n in pend if not ficha_eberron(n, pags)]
            nombres = pend
        print(f"\nHechas: {len(nombres) - len(fallos)} · Pendientes: {len(fallos)}")
        if fallos:
            print("No encontradas:", ", ".join(fallos))