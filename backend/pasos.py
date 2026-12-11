import sys, re, json, unicodedata, difflib
from pathlib import Path
import anthropic
from dotenv import load_dotenv
import config

load_dotenv(override=True)
client = anthropic.Anthropic()

BASE = Path("data/aventura")
ESTRUCTURA = BASE / "estructura.json"
INDICE = BASE / "indice.json"
TITULOS = BASE / "titulos_libro.txt"
PASOS = BASE / "pasos"
ZONAS = BASE / "zonas"
PASOS.mkdir(parents=True, exist_ok=True)
ZONAS.mkdir(parents=True, exist_ok=True)
MODELO = getattr(config, "MODELO_GUIA", config.MODELO_RESUMEN)
MAX_CHARS = 30000
ETIQUETA = {4: "título", 3: "texto", 2: "aproximado"}


def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def paginas():
    """Une transcripciones con visión y OCR de Eberron; la transcripción manda."""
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
    return sorted({**ocr, **limpias}.items()), len(limpias)


def lineas_libro():
    pags, n_limpias = paginas()
    if not pags:
        print("No hay páginas de Eberron en data/reglas_clave ni data/texto")
        sys.exit(1)
    print(f"{len(pags)} páginas de Eberron ({n_limpias} transcritas con visión)")
    return [(l, n) for n, t in pags for l in t.splitlines()]


def items():
    est = json.loads(ESTRUCTURA.read_text(encoding="utf-8-sig"))
    res = []
    for parte in est["partes"]:
        for it in parte["items"]:
            res.append({**it, "tipo": it.get("tipo", "paso"), "parte": parte["id"],
                        "titulo_parte": parte["titulo"], "modo": parte.get("modo", "lineal")})
    return res


# ---------- localización de títulos ----------
def candidatos(normas, tn):
    """Líneas candidatas a ser el título tn. Devuelve {indice_de_linea: puntuación}."""
    res = {}
    n = len(normas)
    for i, ln in enumerate(normas):
        if not ln:
            continue
        sc = 0
        if ln == tn or (ln.startswith(tn + " ") and len(ln) <= len(tn) + 14):
            sc = 4
        elif tn in ln and len(ln) <= len(tn) + 18:
            sc = 3
        elif abs(len(ln) - len(tn)) <= 12 and difflib.SequenceMatcher(None, ln, tn).ratio() >= 0.84:
            sc = 2
        elif i + 1 < n and normas[i + 1] and len(ln) >= 6 and (ln + " " + normas[i + 1]).startswith(tn):
            sc = 2          # título partido en dos líneas
        if sc:
            res[i] = sc
    return res


def asignar(cands):
    """Asigna a cada título una línea, en orden creciente, maximizando la puntuación total."""
    capas, actual = [], {-1: (0, None, None)}
    for cd in cands:
        nuevo = {}
        for L, (pts, _, _) in actual.items():
            if L not in nuevo or pts > nuevo[L][0]:
                nuevo[L] = (pts, L, None)                 # no asignar este título
            for c, sc in cd.items():
                if c > L and (c not in nuevo or pts + sc > nuevo[c][0]):
                    nuevo[c] = (pts + sc, L, c)
        capas.append(nuevo)
        actual = nuevo
    L = max(actual, key=lambda k: actual[k][0])
    res = [None] * len(cands)
    for k in range(len(cands) - 1, -1, -1):
        _, padre, eleccion = capas[k][L]
        res[k] = eleccion
        L = padre
    return res


def mas_parecida(normas, tn):
    """Línea del libro más parecida a un título no localizado: (índice, similitud)."""
    toks = [w for w in tn.split() if len(w) > 3] or tn.split()
    mejor, idx = 0.0, None
    for i, ln in enumerate(normas):
        if not ln or abs(len(ln) - len(tn)) > 30:
            continue
        r = difflib.SequenceMatcher(None, ln, tn).ratio()
        if toks:
            r = max(r, 0.9 * sum(w in ln for w in toks) / len(toks))
        if r > mejor:
            mejor, idx = r, i
    return idx, mejor


def cmd_indice():
    lineas = lineas_libro()
    normas = [norm(l) for l, _ in lineas]
    its = items()
    tn = [norm(it.get("buscar", it["titulo"])) for it in its]
    cands = [candidatos(normas, t) for t in tn]
    res = asignar(cands)
    metodo = {k: ETIQUETA[cands[k][c]] for k, c in enumerate(res) if c is not None}

    # Partes de orden libre: se aceptan fuera del orden de la lista, dentro del rango de la parte
    usadas = {c for c in res if c is not None}
    for k, it in enumerate(its):
        if res[k] is not None or it["modo"] != "libre":
            continue
        previas = [res[j] for j in range(len(its)) if its[j]["parte"] < it["parte"] and res[j] is not None]
        siguientes = [res[j] for j in range(len(its)) if its[j]["parte"] > it["parte"] and res[j] is not None]
        lo = max(previas) if previas else -1
        hi = min(siguientes) if siguientes else len(lineas)
        libres = [(sc, -c, c) for c, sc in cands[k].items() if lo < c < hi and c not in usadas]
        if libres:
            c = max(libres)[2]
            res[k] = c
            usadas.add(c)
            metodo[k] = ETIQUETA[cands[k][c]] + ", fuera de orden"

    print(f"\n{'id':7} {'pág':>4}  {'método':26} título")
    faltan = []
    for k, it in enumerate(its):
        if res[k] is None:
            faltan.append(it)
            print(f"{it['id']:7} {'-':>4}  {'NO ENCONTRADO':26} {it['titulo']}")
            i, r = mas_parecida(normas, tn[k])
            if i is not None and r >= 0.5:
                print(f"{'':7}       más parecido ({r:.2f}) pág. {lineas[i][1]}: «{lineas[i][0].strip()[:70]}»")
        else:
            print(f"{it['id']:7} {lineas[res[k]][1]:>4}  {metodo[k]:26} {it['titulo']}")

    out = [{"id": its[k]["id"], "linea": res[k], "pagina": lineas[res[k]][1], "metodo": metodo[k]}
           for k in range(len(its)) if res[k] is not None]
    INDICE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(out)} de {len(its)} títulos localizados. Índice guardado en {INDICE}")
    if faltan:
        print(f"[AVISO] Faltan {len(faltan)}. Revisa «titulo» (o añade «buscar») en {ESTRUCTURA}, "
              "o usa: python backend/pasos.py titulos")
    dudosos = [m for m in metodo.values() if m != "título"]
    if dudosos:
        print(f"[AVISO] {len(dudosos)} títulos no son coincidencia exacta: comprueba su página en el libro.")


def cmd_titulos(desde=None, hasta=None):
    pags, _ = paginas()
    sal = []
    for n, t in pags:
        if (desde and n < desde) or (hasta and n > hasta):
            continue
        for l in t.splitlines():
            s = l.strip()
            letras = [c for c in s if c.isalpha()]
            if not s or len(s) > 90:
                continue
            if s.startswith("#") or (s.startswith("**") and s.rstrip(":").endswith("**")) \
                    or (len(letras) >= 4 and all(c.isupper() for c in letras)):
                sal.append(f"{n:>3} | {s}")
    TITULOS.write_text("\n".join(sal), encoding="utf-8")
    print("\n".join(sal))
    print(f"\n{len(sal)} líneas guardadas en {TITULOS}")

def cmd_encabezados(aplicar=False):
    lineas = lineas_libro()
    if not INDICE.exists():
        print("Ejecuta primero: python backend/pasos.py indice")
        sys.exit(1)
    idx = {r["id"]: r for r in json.loads(INDICE.read_text(encoding="utf-8-sig"))}
    est = json.loads(ESTRUCTURA.read_text(encoding="utf-8-sig"))
    cambios = codigos = 0
    print(f"\n{'id':7} {'pág':>4}  {'método':10} línea del libro")
    for parte in est["partes"]:
        for it in parte["items"]:
            r = idx.get(it["id"])
            if not r:
                continue
            l = lineas[r["linea"]][0].strip()
            enc = re.sub(r"^[#*\s]+|[*\s]+$", "", l)
            print(f"{it['id']:7} {r['pagina']:>4}  {r['metodo']:10} {enc[:75]}")
            if not aplicar:
                continue
            if r["metodo"] != "título" and len(enc) <= 90:
                it["buscar"] = enc
                cambios += 1
            m = re.match(r"^([A-Za-z]{1,2}\d{1,2})\.\s", enc)
            if m:
                it["codigo"] = m.group(1).upper()
                codigos += 1
    if aplicar:
        ESTRUCTURA.write_text(json.dumps(est, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n{cambios} encabezados guardados como «buscar» y {codigos} códigos en {ESTRUCTURA}")
    else:
        print("\nRevisa que sean encabezados reales. Si lo son: python backend/pasos.py encabezados --aplicar")

# ---------- generación ----------
def _stream(args):
    with client.messages.stream(**args) as s:
        return s.get_final_message()


def llamar(sistema, usuario, max_tokens=8000):
    t = config.thinking_off(MODELO)
    args = dict(model=MODELO, max_tokens=max_tokens, system=sistema,
                messages=[{"role": "user", "content": usuario}])
    if t:
        args["extra_body"] = {"thinking": t}
    try:
        r = _stream(args)
    except anthropic.BadRequestError as ex:
        if not t:
            raise
        print(f"  [AVISO] {MODELO} rechazó thinking={t}: {ex}. Reintento sin ese parámetro.")
        args.pop("extra_body")
        r = _stream(args)
    texto = "".join(b.text for b in r.content if b.type == "text").strip()
    if r.stop_reason == "max_tokens" or not texto:
        raise RuntimeError(f"stop_reason={r.stop_reason}, salida={r.usage.output_tokens} tokens")
    return texto


def texto_rango(lineas, a, b, cola=False):
    partes, pag = [], None
    for l, n in lineas[a:b]:
        if n != pag:
            partes.append(f"[PÁG. {n}]")
            pag = n
        partes.append(l)
    t = "\n".join(partes)
    if len(t) > MAX_CHARS:
        print(f"  [AVISO] texto de {len(t)} caracteres recortado a {MAX_CHARS}")
        t = t[-MAX_CHARS:] if cola else t[:MAX_CHARS]
    return t


def seccion_extra(lineas, titulo, n=140):
    tn = norm(titulo)
    for i, (l, _) in enumerate(lineas):
        ln = norm(l)
        if ln and (ln == tn or (ln.startswith(tn + " ") and len(ln) <= len(tn) + 14)):
            return texto_rango(lineas, i, i + n)
    print(f"  [AVISO] no se encuentra la sección «{titulo}»")
    return ""


S_PREMISA = (
    "Eres el escribano de un Dungeon Master de D&D 3.5. Del texto que precede al primer encuentro de una aventura "
    "(introducción, trasfondo, resumen), escribe en Markdown, máximo 450 palabras y SIN inventar nada:\n"
    "## Resumen de la aventura\n(premisa, objetivo de los PJ, antagonistas y sus motivaciones, cómo se enlazan "
    "las seis partes)\n## Punto de partida y ganchos\n(cómo se involucran los PJ al empezar)\n"
    "Conserva exactamente nombres y cifras. Si algo no está claro, marca «(dudoso)».")

S_AMBIENTACION = (
    "Eres el escribano de un Dungeon Master de D&D 3.5. El texto contiene la presentación (ambientación) de la "
    "parte de la aventura que se indica: suele estar al final del texto, tras el cierre del paso anterior. "
    "Extrae SOLO esa ambientación (descripción general del lugar y del ambiente, tono e información general que "
    "el DM debe tener presente), en Markdown, máximo 180 palabras y sin inventar. No incluyas contenido del paso "
    "anterior. Si el texto no contiene la presentación de esa parte, responde exactamente: NO_ENCONTRADA")

S_REGLAS = (
    "Eres el escribano de un Dungeon Master de D&D 3.5. Resume en Markdown, máximo 400 palabras y sin inventar, "
    "las reglas de exploración y movimiento de esta parte de la aventura (cómo funcionan las salas rotatorias, "
    "cómo se desplazan los PJ, conexiones entre zonas y reglas especiales). Conserva exactamente CD, cifras y "
    "nombres de sala. Marca «(dudoso)» lo que no esté claro.")

S_ZONA = (
    "Eres el escribano de un Dungeon Master de D&D 3.5. Resume en Markdown, máximo 180 palabras y sin inventar, "
    "la introducción de esta zona de la mazmorra (ambiente general, quién ocupa la zona, peligros comunes y "
    "conexiones). Conserva nombres y cifras exactas.")

S_FICHA = (
    "Eres el escribano de un Dungeon Master de D&D 3.5. Con el texto de un PASO de una aventura (y, si existe, la "
    "introducción de su zona), escribe la FICHA del paso en Markdown, máximo 650 palabras, SIN inventar nada que "
    "no figure en el texto, con exactamente estos campos:\n"
    "- **Situación inicial:** cómo comienza el paso: lugar, momento, quién está presente y qué sucede al principio, "
    "de forma que pueda narrarse tal cual.\n"
    "- **Lugar y ambiente:**\n- **Nivel de encuentro (NE):** (el del encabezado, si lo hay)\n"
    "- **Qué ocurre:** (desarrollo en orden)\n"    
    "- **PNJ:** nombre, actitud, lo que saben y secretos\n"
    "- **Criaturas:** nombre y número (sin estadísticas)\n"
    "- **Pruebas y CD:** prueba → CD → resultado\n- **Secretos y trampas:**\n"
    "- **Pistas hacia lo siguiente:**\n- **Tesoro:**\n"
    "- **Salidas y conexiones:** a dónde se puede ir desde aquí (solo si el texto lo indica)\n"
    "- **Condición de cierre:** qué debe haber ocurrido para dar el paso por completado\n"
    "- **Desenlaces posibles:**\n"
    "Si un campo no aparece en el texto, escribe «—». Conserva exactamente nombres, lugares y cifras. Si el texto "
    "termina con la presentación de la siguiente parte de la aventura, ignórala. Marca «(dudoso)» lo que no esté "
    "claro.")


def cmd_generar(solo=None, rehacer=False):
    lineas = lineas_libro()
    its = items()
    if not INDICE.exists():
        print("Ejecuta primero: python backend/pasos.py indice")
        sys.exit(1)
    idx = {r["id"]: r for r in json.loads(INDICE.read_text(encoding="utf-8-sig"))}
    loc = [it for it in its if it["id"] in idx]
    if not loc:
        print("El índice está vacío. Revisa los títulos con: python backend/pasos.py indice")
        sys.exit(1)
    for it in loc:
        it["ini"] = idx[it["id"]]["linea"]
    orden = sorted(loc, key=lambda x: x["ini"])          # orden real del libro
    for k, it in enumerate(orden):
        it["fin"] = orden[k + 1]["ini"] if k + 1 < len(orden) else len(lineas)

    for it in orden:
        fp = it.get("fin_pagina")
        if fp:
            for j in range(it["ini"], len(lineas)):
                if lineas[j][1] > fp:
                    it["fin"] = min(it["fin"], j)
                    break

    sin = [it for it in its if it["id"] not in idx]
    if sin:
        print(f"[AVISO] {len(sin)} elementos sin localizar (se omiten): " + ", ".join(i["id"] for i in sin))
    fallos = []

    def tarea(ruta, etiqueta, sistema, usuario, tokens=8000, placeholder=None):
        if ruta.exists() and ruta.stat().st_size > 0 and not rehacer and not solo:
            print(f"- {etiqueta}: ya existe")
            return
        print(f"- {etiqueta}…")
        try:
            t = llamar(sistema, usuario, tokens)
        except Exception as ex:
            print(f"  ERROR: {ex}")
            fallos.append(etiqueta)
            return
        if t.startswith("NO_ENCONTRADA"):
            print("  [AVISO] el texto no contiene esa información" + (" (se guarda un marcador)" if placeholder else ""))
            fallos.append(etiqueta)
            if placeholder:
                ruta.write_text(placeholder, encoding="utf-8")
            return
        ruta.write_text(t, encoding="utf-8")

    if not solo:
        previo = texto_rango(lineas, 0, orden[0]["ini"], cola=True)
        tarea(BASE / "premisa.md", "Resumen de la aventura", S_PREMISA, previo)
        for parte in sorted({it["parte"] for it in its}):
            del_parte = [it for it in its if it["parte"] == parte]
            if parte == 1:
                fuente = previo
            else:
                prev = [it for it in orden if it["parte"] < parte]
                fuente = texto_rango(lineas, prev[-1]["ini"], prev[-1]["fin"], cola=True) if prev else ""
            if fuente:
                usuario = f"PARTE {parte}: «{del_parte[0]['titulo_parte']}»\n\n{fuente}"
                tarea(BASE / f"ambientacion_p{parte}.md", f"Ambientación parte {parte}", S_AMBIENTACION, usuario,
                      placeholder="(sin ambientación específica en el libro)")
            reglas = [it for it in del_parte if it["tipo"] == "reglas" and it["id"] in idx]
            if reglas:
                partes_txt = []
                for r in reglas:
                    partes_txt.append(texto_rango(lineas, r["ini"], r["fin"]))
                    for extra in r.get("extra", []):
                        partes_txt.append(f"[SECCIÓN: {extra}]\n" + seccion_extra(lineas, extra))
                tarea(BASE / f"reglas_p{parte}.md", f"Reglas parte {parte}", S_REGLAS, "\n\n".join(partes_txt))
        for it in orden:
            if it["tipo"] == "zona":
                tarea(ZONAS / f"{it['id']}.md", f"Zona {it['titulo']}", S_ZONA, texto_rango(lineas, it["ini"], it["fin"]))

    for it in orden:
        if it["tipo"] != "paso" or (solo and it["id"] != solo):
            continue
        contexto = ""
        if it.get("zona"):
            z = ZONAS / f"{it['zona']}.md"
            if z.exists():
                contexto = "[CONTEXTO DE LA ZONA]\n" + z.read_text(encoding="utf-8") + "\n\n"
        usuario = (f"PASO {it['id']}: «{it.get('nombre_mostrado', it['titulo'])}» "
                   f"(Parte {it['parte']}: {it['titulo_parte']})\n\n{contexto}[TEXTO DEL PASO]\n"
                   + texto_rango(lineas, it["ini"], it["fin"]))
        tarea(PASOS / f"{it['id']}.md", f"Paso {it['id']} {it['titulo']}", S_FICHA, usuario)

    print(f"\nTerminado. Incidencias: {len(fallos)}")
    for f in fallos:
        print(" -", f)


if __name__ == "__main__":
    comandos = ("indice", "generar", "ver", "titulos", "encabezados")
    if len(sys.argv) < 2 or sys.argv[1] not in comandos:
        print("Uso:\n  python backend/pasos.py indice\n  python backend/pasos.py titulos [desde] [hasta]\n"
              "  python backend/pasos.py encabezados [--aplicar]\n"
              "  python backend/pasos.py generar [id] [--rehacer]\n  python backend/pasos.py ver <id>")
        sys.exit(1)
    cmd, args = sys.argv[1], [a for a in sys.argv[2:] if not a.startswith("--")]
    if cmd == "indice":
        cmd_indice()
    elif cmd == "titulos":
        cmd_titulos(int(args[0]) if args else None, int(args[1]) if len(args) > 1 else None)
    elif cmd == "encabezados":
        cmd_encabezados("--aplicar" in sys.argv)
    elif cmd == "generar":
        cmd_generar(args[0] if args else None, "--rehacer" in sys.argv)
    else:
        f = PASOS / f"{args[0]}.md" if args else None
        print(f.read_text(encoding="utf-8") if f and f.exists() else "No existe esa ficha")