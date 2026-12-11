import json, re, unicodedata
from pathlib import Path
from dotenv import load_dotenv
import anthropic
import config, dice, rag

load_dotenv(override=True)
client = anthropic.Anthropic()

SAVES = Path("saves")
SAVES.mkdir(exist_ok=True)
AVENTURA = Path("data/aventura")
REQUERIDOS = ["id", "nombre", "raza", "clase", "nivel", "caracteristicas", "pg", "ca",
              "iniciativa", "salvaciones", "bab", "velocidad", "ataques"]
MAX_VUELTAS = 10
MARCA_SECRETO = "---SECRETO---"
_CACHE = {}


# ---------- utilidades ----------
def extraer_texto(resp):
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def _extra(modelo):
    t = config.thinking_off(modelo)
    return {"extra_body": {"thinking": t}} if t else {}


def _norm(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _leer(ruta):
    return ruta.read_text(encoding="utf-8").strip() if ruta.exists() else ""


# ---------- personajes ----------
def validar_personaje(p):
    faltan = [k for k in REQUERIDOS if k not in p]
    if faltan:
        raise ValueError(f"Personaje {p.get('nombre', '?')}: faltan campos {faltan}")
    for c in ("FUE", "DES", "CON", "INT", "SAB", "CAR"):
        if c not in p["caracteristicas"]:
            raise ValueError(f"Personaje {p['nombre']}: falta la característica {c}")
    p.setdefault("estados", [])
    p.setdefault("aptitudes", [])
    p.setdefault("dinero", {"po": 0})
    return p


def cargar_personajes():
    pjs = json.loads(Path("data/personajes.json").read_text(encoding="utf-8"))["personajes"]
    extra = SAVES / "personajes"
    if extra.exists():
        for f in sorted(extra.glob("*.json")):
            pjs.append(json.loads(f.read_text(encoding="utf-8")))
    return [validar_personaje(p) for p in pjs]


# ---------- estructura de la aventura ----------
def estructura():
    if "e" not in _CACHE:
        f = AVENTURA / "estructura.json"
        if not f.exists():
            raise FileNotFoundError("Falta data/aventura/estructura.json")
        _CACHE["e"] = json.loads(f.read_text(encoding="utf-8"))
    return _CACHE["e"]


def _pasos():
    """Lista plana de pasos con los datos de su parte (y si cierran la parte)."""
    if "p" not in _CACHE:
        res = []
        for parte in estructura()["partes"]:
            modo = parte.get("modo", "lineal")
            pasos = [it for it in parte["items"] if it.get("tipo", "paso") == "paso"]
            for j, it in enumerate(pasos):
                final = bool(it.get("final")) if modo == "libre" else (j == len(pasos) - 1)
                res.append({**it, "parte": parte["id"], "titulo_parte": parte["titulo"],
                            "modo": modo, "final": final})
        _CACHE["p"] = res
    return _CACHE["p"]


def _paso(pid):
    return next((p for p in _pasos() if p["id"] == pid), None)

def _buscar_paso(ref, parte=None):
    ref = str(ref).strip()
    ps = [p for p in _pasos() if parte is None or p["parte"] == parte]
    for p in ps:
        if p["id"] == ref:
            return p
    n = _norm(ref)
    if not n:
        return None
    for p in ps:
        if p.get("codigo") and _norm(p["codigo"]) == n:
            return p
    exactos = [p for p in ps if _norm(p["titulo"]) == n]
    if exactos:
        return exactos[0]
    parciales = [p for p in ps if n in _norm(p["titulo"])]
    return parciales[0] if parciales else None


def _lista_parte(parte):
    return ", ".join(f"{p['id']}" + (f" ({p['codigo']})" if p.get("codigo") else "") + f" {p['titulo']}"
                     for p in _pasos() if p["parte"] == parte)


def _destino(estado, ref=None):
    """Paso al que se pasa al completar el actual. Devuelve (paso | None, error | None).
    (None, None) significa fin de la aventura."""
    ps = _pasos()
    act = _paso(estado["avance"]["paso"])
    i = ps.index(act)
    sig = ps[i + 1] if i + 1 < len(ps) else None
    if act["modo"] == "libre" and not act["final"]:
        if not ref:
            return None, ("En esta parte el orden de exploración es libre: indica en «siguiente» el id de la sala a la "
                          "que va el grupo. Salas: " + _lista_parte(act["parte"]))
        d = _buscar_paso(ref, act["parte"])
        if not d:
            return None, f"«{ref}» no es una sala de esta parte. Salas: " + _lista_parte(act["parte"])
        if d["id"] == act["id"]:
            return None, "El destino es el paso actual"
        return d, None
    if ref and sig:
        d = _buscar_paso(ref)
        if d and d["id"] != sig["id"]:
            return None, f"El orden es fijo: el siguiente paso es {sig['id']}. No indiques otro destino."
    return sig, None


def progreso(estado):
    av = estado.get("avance")
    act = _paso(av["paso"]) if av else None
    if not act:
        return None, []
    parte = [p for p in _pasos() if p["parte"] == act["parte"]]
    paso = {"id": act["id"], "titulo": act["titulo"], "parte": act["parte"],
            "titulo_parte": act["titulo_parte"], "modo": act["modo"],
            "n": parte.index(act) + 1, "total": len(parte), "fin": av.get("fin", False)}
    pasos = [{"id": p["id"], "titulo": p["titulo"], "parte": p["parte"],
              "hecho": p["id"] in av["hechos"]} for p in _pasos()]
    return paso, pasos


def _avance_inicial():
    return {"paso": _pasos()[0]["id"], "hechos": [], "fin": False}


# ---------- estado de la partida ----------
def nueva_partida(detalle="normal", ids=None):
    pjs = cargar_personajes()
    if ids:
        pjs = [p for p in pjs if p["id"] in ids]
    return {
        "detalle": detalle, "escena": 1, "memoria": "", "notas": "",
        "personajes": {p["id"]: p for p in pjs},
        "mensajes": [], "resultados_pendientes": [],
        "combate": {"activo": False, "orden": [], "turno": 0, "asalto": 1},
        "avance": _avance_inicial(),
    }


def guardar(estado, nombre="partida.json"):
    (SAVES / nombre).write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")


def cargar(nombre="partida.json"):
    e = json.loads((SAVES / nombre).read_text(encoding="utf-8"))
    if "avance" not in e or _paso(e["avance"].get("paso")) is None:
        e["avance"] = _avance_inicial()
    return e


def _pj(estado, ref):
    ref = str(ref).lower()
    for p in estado["personajes"].values():
        if ref == p["id"].lower() or ref in p["nombre"].lower():
            return p
    return None


def _situacion(pg):
    if pg <= -10:
        return "muerto"
    if pg < 0:
        return "moribundo"
    if pg == 0:
        return "incapacitado"
    return "en pie"


# ---------- estados por puntos de golpe (reglas 3.5) ----------
ESTADOS_PG = ("muerto", "moribundo", "incapacitado", "inconsciente")


def _sincronizar_estados(p):
    """0 PG: incapacitado; de -1 a -9: moribundo; -10 o menos: muerto."""
    pg = p["pg"]["actual"]
    est = p["estados"]
    estab = "estabilizado" in est
    for e in ESTADOS_PG + ("estabilizado",):
        while e in est:
            est.remove(e)
    if pg > 0:
        return
    if pg <= -10:
        est.append("muerto")
    elif pg < 0:
        est.append("estabilizado" if estab else "moribundo")
    else:
        est.append("incapacitado")


def _no_actua(p):
    return any(e in p["estados"] for e in ("muerto", "moribundo", "estabilizado", "inconsciente"))


def _grupo_caido(estado):
    return all(_no_actua(p) for p in estado["personajes"].values())


def _turno_moribundo(p, registro):
    """En su turno, un moribundo tiene un 10 % de estabilizarse; si no, pierde 1 PG."""
    if "moribundo" not in p["estados"]:
        return
    tirada = dice.tirar("1d100")["total"]
    if tirada <= 10:
        p["estados"].remove("moribundo")
        p["estados"].append("estabilizado")
        registro.append(f"❤ {p['nombre']} se estabiliza (tirada {tirada})")
    else:
        p["pg"]["actual"] -= 1
        _sincronizar_estados(p)
        fin = " · muere" if "muerto" in p["estados"] else ""
        registro.append(f"❤ {p['nombre']} sigue desangrándose: −1 PG → {p['pg']['actual']}/{p['pg']['max']}{fin}")


def _siguiente_turno(estado, registro):
    """Avanza el turno saltando a los personajes que no pueden actuar."""
    c = estado["combate"]
    for _ in range(len(c["orden"])):
        c["turno"] += 1
        if c["turno"] >= len(c["orden"]):
            c["turno"], c["asalto"] = 0, c["asalto"] + 1
        p = _pj(estado, c["orden"][c["turno"]])
        if p is None:
            return
        _turno_moribundo(p, registro)
        if not _no_actua(p):
            return
        if "muerto" not in p["estados"]:
            registro.append(f"⏭ {p['nombre']} no puede actuar ({', '.join(p['estados'])})")


def _reglas_pg():
    return ("- 0 PG: incapacitado. Está consciente, pero solo puede realizar una acción de movimiento o estándar por "
            "turno; si realiza una acción estándar o agotadora, sufre 1 punto de daño al terminarla (aplícalo con actualizar_pg).\n"
            "- De −1 a −9 PG: moribundo (inconsciente). En su turno el sistema tira un 10 % de estabilizarse y, si no, pierde "
            "1 PG. A −10 PG: muerto.\n"
            "- Los estados por PG los aplica el sistema; respeta los campos puede_actuar y acciones_limitadas de los "
            "resultados. Un personaje que no puede actuar no realiza acciones ni tiradas: si el jugador lo intenta, "
            "recuérdalo dentro de la narración. Recupera la consciencia cuando sus PG vuelven a ser positivos.\n"
            "- Un aliado puede estabilizar a un moribundo con una prueba de Sanar (CD 15): pídela con pedir_tirada_jugador y, "
            "si la supera, llama a actualizar_pg con cambio 0 y anadir_estados [\"estabilizado\"].\n"
            "- Si grupo_fuera_de_combate es true, narra las consecuencias según la aventura (captura, rescate, abandono) "
            "sin dar la partida por terminada.")


# ---------- contexto de la aventura para el prompt ----------
def _sustituciones():
    f = Path("data/sustituciones.txt")
    if not f.exists():
        return ""
    res = []
    for l in f.read_text(encoding="utf-8-sig").splitlines():
        l = l.strip()
        if not l or l.startswith("#"):
            continue
        for sep in ("=>", "->", "→"):
            if sep in l:
                a, b = (x.strip() for x in l.split(sep, 1))
                if a and b:
                    res.append(f"- {a} → usa las estadísticas de {b}")
                break
    return "\n".join(res)


def _contexto_aventura(estado):
    av = estado["avance"]
    if av.get("fin"):
        return "LA AVENTURA HA CONCLUIDO. Si procede, narra solo un breve epílogo."
    act = _paso(av["paso"])
    ps = _pasos()
    i = ps.index(act)
    sig = ps[i + 1] if i + 1 < len(ps) else None
    lineas = []
    for parte in estructura()["partes"]:
        pasos = [p for p in ps if p["parte"] == parte["id"]]
        libre = parte.get("modo") == "libre"
        if parte["id"] == act["parte"]:
            lineas.append(f"Parte {parte['id']} · {parte['titulo']}"
                          + (" (exploración en orden libre; termina al completar el paso FINAL)" if libre else ""))
            for p in pasos:
                m = "➜" if p["id"] == act["id"] else ("✔" if p["id"] in av["hechos"] else "·")
                lineas.append(f"  {m} {p['id']}" + (f" [{p['codigo']}]" if p.get("codigo") else "")
                              + f" {p.get('nombre_mostrado', p['titulo'])}"
                              + (" [FINAL]" if libre and p["final"] else ""))                
        else:
            hecha = all(p["id"] in av["hechos"] for p in pasos)
            lineas.append(f"Parte {parte['id']} · {parte['titulo']}{' ✔' if hecha else ''}: "
                          + "; ".join(p["titulo"] for p in pasos))
    bloques = [
        "ESQUEMA DE LA AVENTURA (orden fijo; ✔ hecho, ➜ actual):\n" + "\n".join(lineas),
        "RESUMEN DE LA AVENTURA (secreto):\n" + (_leer(AVENTURA / "premisa.md") or "(sin resumen)"),
        f"AMBIENTACIÓN DE LA PARTE {act['parte']} · {act['titulo_parte']}:\n"
        + (_leer(AVENTURA / f"ambientacion_p{act['parte']}.md") or "(sin datos)"),
    ]
    reglas = _leer(AVENTURA / f"reglas_p{act['parte']}.md")
    if reglas:
        bloques.append("REGLAS DE LA PARTE:\n" + reglas)
    if act.get("zona"):
        z = _leer(AVENTURA / "zonas" / f"{act['zona']}.md")
        if z:
            bloques.append("ZONA ACTUAL:\n" + z)
    ficha = _leer(AVENTURA / "pasos" / f"{act['id']}.md") or \
        "(No hay ficha de este paso: consulta buscar_reglas con libro «Eberron» y sigue estrictamente el libro.)"
    bloques.append(f"PASO ACTUAL {act['id']} «{act['titulo']}» (parte {act['parte']}):\n{ficha}")
    if sig:
        bloques.append("SIGUIENTE PASO (solo para preparar el gancho; no adelantes su contenido): " + sig["titulo"])
    return "\n\n".join(bloques)


# ---------- prompt de sistema ----------
def sistema(estado):
    d = config.DETALLE[estado["detalle"]]
    fichas = "\n".join(
        json.dumps({k: v for k, v in p.items() if k not in ("trasfondo", "equipo")},
                   ensure_ascii=False, separators=(",", ":"))
        for p in estado["personajes"].values())
    c = estado["combate"]
    combate = (f"EN COMBATE · asalto {c['asalto']} · orden {c['orden']} · turno de "
               f"{c['orden'][c['turno']]}") if c["activo"] and c["orden"] else "Sin combate activo."
    subs = _sustituciones() or "(ninguna)"
    return f"""Eres el Dungeon Master de una partida de Dungeons & Dragons 3.5 ambientada en Eberron (aventura «Sombras de la Última Guerra»). Hablas siempre en español.

PRINCIPIOS
- Narras la escena y el mundo; nunca decides lo que hacen, dicen o piensan los personajes jugadores.
- Aplicas las reglas de D&D 3.5. Ante cualquier duda de regla, criatura o dato de la aventura, usa buscar_reglas (libro "Eberron" para la aventura; "Jugador" y "Guia" para reglas; "Monstruos - Fichas" para las criaturas de la campaña (fichas limpias; búscalas primero ahí) y "Monstruos" para el resto). No inventes estadísticas de monstruos: consúltalas.
- Los jugadores tiran dados reales. Cuando un personaje deba tirar, usa pedir_tirada_jugador con el dado y el bonificador exactos de su ficha, y espera. Nunca inventes ni supongas su resultado.
- Las tiradas de monstruos y PNJ, y todas las tiradas secretas, las haces tú con tirar_dados. Los jugadores nunca ven esos resultados.
- Guarda con actualizar_notas lo que solo sabes tú del paso en curso (PG y CA de enemigos, trampas, planes). Reescribe las notas completas cuando cambien. Al completar el paso se archivan en la memoria.
- Aplica daño y curación a los personajes jugadores con actualizar_pg, y pagos y botín con actualizar_dinero (no permitas gastar más de lo que se tiene).
- Combate: pide la iniciativa a cada jugador, tira la de los enemigos y fija el orden con gestionar_combate incluyendo solo a los combatientes que los jugadores ya han visto. Gestionas los turnos: al terminar cada uno pasa al siguiente y di a quién le toca. Los enemigos actúan en su turno sin pedir permiso.
- Cuando se cumpla la CONDICIÓN DE CIERRE del paso actual (o, en partes de orden libre, cuando el grupo abandone la sala para entrar en otra), llama a completar_paso. Después escribe solo una conclusión breve, sin iniciar el siguiente paso: la siguiente escena se abre aparte.
- Tu respuesta es solo narración y diálogo en prosa, sin listas ni metacomentarios, y termina preguntando qué hace el personaje activo.

INFORMACIÓN OCULTA (regla máxima: protege la inmersión)
- Los jugadores solo conocen lo que sus personajes perciben. Nunca reveles cifras ni mecánica: tiradas del DM, CA, PG, salvaciones, bonificadores o daño de los enemigos, ni dificultades (CD).
- Ataques de un jugador a un enemigo: compara en secreto el total con la CA del enemigo. Narra solo si el golpe acierta o falla y, si acierta, si llega a hacer daño. Describe el efecto de forma cualitativa («la hoja se hunde en su costado», «el golpe rebota en la coraza») sin números ni pistas sobre su armadura o sus PG restantes.
- Ataques de enemigos a personajes: tira en secreto y narra acierto o fallo. El daño que sufren los personajes se refleja en su panel; en la narración descríbelo sin cifras.
- Búsquedas y percepción: pide la tirada con un motivo neutro («Buscar en el cofre») y haz la tirada aunque no haya nada, para no delatarlo. Nunca insinúes en la descripción, en el motivo de la tirada ni en el fallo que existe algo oculto. Si la tirada fracasa, el personaje simplemente no nota nada especial. Describe solo lo evidente y revela lo oculto únicamente cuando se supere la tirada.
- No reveles identidades, motivaciones ni planes de PNJ, el nombre o tipo de una criatura antes de que el personaje pueda identificarla, trampas, puertas secretas, objetos escondidos ni el contenido de tus notas.

FIDELIDAD A LA AVENTURA
- La partida sigue la estructura fija de la aventura (esquema y ficha del paso actual). Tu margen creativo se limita a detalles menores y color local.
- Empieza cada paso con la SITUACIÓN INICIAL de su ficha: mismo lugar, momento, personajes presentes y hechos. Solo puedes variar el estilo de la narración, nunca los hechos de partida. No inventes otra situación de arranque.
- Trabaja dentro del paso actual. No adelantes información ni escenas de pasos posteriores ni repitas las de pasos anteriores. No inventes hechos que alteren la trama, a los antagonistas, sus objetivos o el final.
- Si los jugadores se desvían, improvisa consecuencias plausibles y reconduce hacia la ficha con ganchos dentro del mundo, sin avisarles de que se desvían ni cortar su libertad.
- Los pasos son secuenciales, salvo en las partes marcadas como de exploración en orden libre: allí el grupo decide a qué sala va (respeta las conexiones y reglas de la parte).

CRIATURAS SIN FICHA
Estas criaturas de la campaña no tienen ficha en los manuales. Si aparecen, busca en «Monstruos - Fichas» las estadísticas de la criatura indicada, úsalas en secreto y narra la criatura con el nombre y el aspecto que da la campaña. Nunca menciones la sustitución a los jugadores.
{subs}

ESTADO DE LOS PERSONAJES (reglas 3.5)
{_reglas_pg()}

LONGITUD DE LAS DESCRIPCIONES: {d['palabras']} palabras. Estilo: {d['estilo']}

ESCENA ACTUAL: {estado['escena']}
{combate}

{_contexto_aventura(estado)}

MEMORIA DE LA CAMPAÑA (pasos anteriores):
{estado['memoria'] or '(inicio de la campaña)'}

NOTAS PRIVADAS DEL DM:
{estado['notas'] or '(vacías)'}

FICHAS DEL GRUPO:
{fichas}"""


# ---------- herramientas ----------
def _herr(nombre, desc, props, req):
    return {"name": nombre, "description": desc,
            "input_schema": {"type": "object", "properties": props, "required": req}}


TOOLS = [
    _herr("buscar_reglas", "Busca en los manuales (reglas, monstruos, aventura).",
          {"consulta": {"type": "string"},
           "libro": {"type": "string", "description": "Opcional: Jugador, Guia, Aventurero, Eberron, «Monstruos - Fichas» (criaturas de la campaña) o Monstruos"}},
          ["consulta"]),
    _herr("tirar_dados", "Tirada del DM (monstruos, PNJ, azar). Ej: 1d20+4, 2d6+1. Los jugadores no ven el resultado.",
          {"expresion": {"type": "string"}, "motivo": {"type": "string"}}, ["expresion", "motivo"]),
    _herr("pedir_tirada_jugador", "Pide una tirada con dados reales a un personaje. Detiene el turno hasta recibir el resultado.",
          {"personaje": {"type": "string"},
           "motivo": {"type": "string", "description": "Texto VISIBLE para el jugador: solo la acción o habilidad "
                      "(«Buscar en el cofre», «Ataque con espada larga»). Nunca menciones lo que podría hallarse ni la dificultad."},
           "dado": {"type": "string", "description": "Ej: 1d20"},
           "bonus": {"type": "integer"}},
          ["personaje", "motivo", "dado", "bonus"]),
    _herr("actualizar_pg", "Aplica daño (negativo) o curación (positivo) y gestiona condiciones.",
          {"personaje": {"type": "string"}, "cambio": {"type": "integer"},
           "anadir_estados": {"type": "array", "items": {"type": "string"}},
           "quitar_estados": {"type": "array", "items": {"type": "string"}}},
          ["personaje", "cambio"]),
    _herr("actualizar_dinero", "Suma (positivo) o resta (negativo) piezas de oro. Con personaje «todos», la cantidad se aplica a CADA personaje.",
          {"personaje": {"type": "string", "description": "Nombre, o «todos»"},
           "cambio_po": {"type": "integer"}, "motivo": {"type": "string"}},
          ["personaje", "cambio_po", "motivo"]),
    _herr("gestionar_combate", "Controla el orden de iniciativa y los turnos.",
          {"accion": {"type": "string", "enum": ["iniciar", "siguiente", "retirar", "terminar"]},
           "orden": {"type": "array", "items": {"type": "string"}, "description": "Para iniciar: nombres de mayor a menor iniciativa"},
           "nombre": {"type": "string", "description": "Para retirar a un combatiente"}},
          ["accion"]),
    _herr("actualizar_notas", "Reescribe tus notas privadas del paso (máx. 1500 caracteres).",
          {"texto": {"type": "string"}}, ["texto"]),
    _herr("completar_paso", "Da por completado el paso actual de la aventura (se cumple su CONDICIÓN DE CIERRE) y pasa al siguiente. "
          "En partes de orden libre, indica en «siguiente» el id de la sala a la que va el grupo.",
          {"motivo": {"type": "string"},
           "siguiente": {"type": "string", "description": "Solo en partes de orden libre: id del paso (p. ej. 5.4) o su código del libro (p. ej. W5) al que se desplaza el grupo"}},           
          ["motivo"]),
]


def ejecutar(estado, nombre, a, registro):
    try:
        if nombre == "buscar_reglas":
            r = rag.buscar(a["consulta"], libro=a.get("libro"), n=4)
            lim = 3000 if "monstruo" in str(a.get("libro") or "").lower() else 900
            return {"fragmentos": rag.formatear(r, lim) or "Sin resultados"}
        if nombre == "tirar_dados":
            r = dice.tirar(a["expresion"])
            dados = [d["resultados"] for d in r["desglose"]]
            out = {"total": r["total"], "dados": dados, "modificador": r["mod"]}
            if r["desglose"] and r["desglose"][0]["dados"] == "1d20":
                out["natural"] = dice.natural(r)
            estado.setdefault("log_secreto", []).append(
                f"{a['motivo']}: {a['expresion']} → {r['total']} {dados}")
            del estado["log_secreto"][:-100]
            return out
        if nombre == "actualizar_pg":
            p = _pj(estado, a["personaje"])
            if not p:
                return {"error": "personaje no encontrado"}
            pg = p["pg"]
            pg["actual"] = min(pg["max"], pg["actual"] + int(a["cambio"]))
            for e in a.get("anadir_estados", []):
                if e not in p["estados"]:
                    p["estados"].append(e)
            for e in a.get("quitar_estados", []):
                if e in p["estados"]:
                    p["estados"].remove(e)
            _sincronizar_estados(p)
            sit = _situacion(pg["actual"])
            registro.append(f"❤ {p['nombre']}: {a['cambio']:+d} PG → {pg['actual']}/{pg['max']}"
                            + ("" if sit == "en pie" else f" ({sit})"))
            return {"personaje": p["nombre"], "pg_actual": pg["actual"], "pg_max": pg["max"],
                    "situacion": sit, "estados": p["estados"],
                    "puede_actuar": not _no_actua(p),
                    "acciones_limitadas": "incapacitado" in p["estados"],
                    "grupo_fuera_de_combate": _grupo_caido(estado)}
        if nombre == "actualizar_dinero":
            cambio = int(a["cambio_po"])
            if str(a["personaje"]).lower() in ("todos", "grupo"):
                objetivo = list(estado["personajes"].values())
            else:
                objetivo = [_pj(estado, a["personaje"])]
            if None in objetivo:
                return {"error": "personaje no encontrado"}
            for p in objetivo:
                p.setdefault("dinero", {"po": 0})
                if p["dinero"].get("po", 0) + cambio < 0:
                    return {"error": f"{p['nombre']} solo tiene {p['dinero'].get('po', 0)} po. No se aplica nada.",
                            "aplicado": False}
            saldos = {}
            for p in objetivo:
                p["dinero"]["po"] = p["dinero"].get("po", 0) + cambio
                saldos[p["nombre"]] = p["dinero"]["po"]
            quien = "cada uno" if len(objetivo) > 1 else objetivo[0]["nombre"]
            registro.append(f"💰 {a['motivo']}: {cambio:+d} po ({quien}) → {saldos}")
            return {"aplicado": True, "saldos_po": saldos}
        if nombre == "gestionar_combate":
            c, acc = estado["combate"], a["accion"]
            if acc == "iniciar":
                c.update(activo=True, orden=list(a.get("orden", [])), turno=0, asalto=1)
                p0 = _pj(estado, c["orden"][0]) if c["orden"] else None
                if p0 and _no_actua(p0):
                    _siguiente_turno(estado, registro)
            elif acc == "siguiente" and c["orden"]:
                _siguiente_turno(estado, registro)
            elif acc == "retirar" and a.get("nombre") in c["orden"]:
                i = c["orden"].index(a["nombre"])
                c["orden"].pop(i)
                if i < c["turno"]:
                    c["turno"] -= 1
                if c["turno"] >= len(c["orden"]):
                    c["turno"] = 0
            elif acc == "terminar":
                c.update(activo=False, orden=[], turno=0, asalto=1)
            actor = c["orden"][c["turno"]] if c["orden"] else None
            ap = _pj(estado, actor) if actor else None
            registro.append(f"⚔ Asalto {c['asalto']} · turno de {actor}" if c["activo"] else "⚔ Fin del combate")
            return {**c, "actor_actual": actor, "actor_es_jugador": bool(ap),
                    "actor_puede_actuar": (not _no_actua(ap)) if ap else True,
                    "actor_acciones_limitadas": bool(ap and "incapacitado" in ap["estados"]),
                    "grupo_fuera_de_combate": _grupo_caido(estado)}
        if nombre == "actualizar_notas":
            estado["notas"] = a["texto"][:1500]
            return {"ok": True}
        if nombre == "completar_paso":
            dest, err = _destino(estado, a.get("siguiente"))
            if err:
                return {"error": err}
            estado["cerrar"] = {"destino": dest["id"] if dest else None}
            return {"ok": True, "siguiente_paso": dest["titulo"] if dest else "(fin de la aventura)",
                    "instruccion": "Escribe solo una conclusión breve de este paso. No inicies el siguiente: se abrirá aparte."}
        return {"error": f"herramienta desconocida: {nombre}"}
    except Exception as e:
        return {"error": str(e)}


# ---------- bucle del DM ----------
def _bucle(estado):
    d = config.DETALLE[estado["detalle"]]
    textos, registro, tiradas, avisos = [], [], [], []
    for _ in range(MAX_VUELTAS):
        resp = client.messages.create(
            model=config.MODELO_NARRACION, max_tokens=max(d["max_tokens"], 1500),
            system=sistema(estado), tools=TOOLS, messages=estado["mensajes"],
            **_extra(config.MODELO_NARRACION))
        estado["mensajes"].append(
            {"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
        t = extraer_texto(resp)
        if t:
            textos.append(t)
        if resp.stop_reason == "max_tokens":
            avisos.append("Respuesta cortada por límite de tokens")
        usos = [b for b in resp.content if b.type == "tool_use"]
        if not usos:
            break
        resultados, pendiente = [], False
        for u in usos:
            if u.name == "pedir_tirada_jugador":
                pendiente = True
                tiradas.append(u.input)
                resultados.append({"type": "tool_result", "tool_use_id": u.id,
                                   "content": "Tirada pedida al jugador; su resultado llega en el siguiente mensaje."})
            else:
                res = ejecutar(estado, u.name, u.input, registro)
                resultados.append({"type": "tool_result", "tool_use_id": u.id,
                                   "content": json.dumps(res, ensure_ascii=False)})
        if pendiente:
            estado["resultados_pendientes"] = resultados
            break
        estado["mensajes"].append({"role": "user", "content": resultados})
    else:
        avisos.append("Se alcanzó el máximo de vueltas de herramientas")

    cerrada = estado.pop("cerrar", None)
    if cerrada:
        finalizar_paso(estado, cerrada.get("destino"))
    guardar(estado)
    return {"narracion": "\n\n".join(textos), "tiradas_jugador": tiradas, "registro": registro,
            "escena_terminada": bool(cerrada), "avisos": avisos, "combate": estado["combate"]}


def turno(estado, texto_jugador):
    contenido = estado.pop("resultados_pendientes", []) or []
    contenido.append({"type": "text", "text": texto_jugador})
    estado["mensajes"].append({"role": "user", "content": contenido})
    return _bucle(estado)


def abrir_escena(estado):
    av = estado["avance"]
    if av.get("fin"):
        return {"narracion": "La aventura ha concluido.", "tiradas_jugador": [], "registro": [],
                "escena_terminada": False, "avisos": [], "combate": estado["combate"]}
    act = _paso(av["paso"])
    if not estado["memoria"] and not av["hechos"] and act["id"] == _pasos()[0]["id"]:
        msg = (f"[SISTEMA] Comienza la campaña. Abre el paso {act['id']} «{act['titulo']}» siguiendo exactamente "
               "la SITUACIÓN INICIAL de su ficha, sin inventar otra.")
    else:
        msg = (f"[SISTEMA] Abre el paso {act['id']} «{act['titulo']}» partiendo de la SITUACIÓN INICIAL de su ficha, "
               "adaptada a lo ocurrido según la memoria de la campaña. No repitas hechos de pasos anteriores.")
    return turno(estado, msg)


# ---------- avance de la aventura ----------
def finalizar_paso(estado, destino_id):
    """Resume la escena, marca el paso como hecho y fija el siguiente."""
    resumir_escena(estado)
    av = estado["avance"]
    if av["paso"] not in av["hechos"]:
        av["hechos"].append(av["paso"])
    if destino_id:
        av["paso"] = destino_id
    else:
        av["fin"] = True


def completar_manual(estado, ref=None):
    if estado["avance"].get("fin"):
        raise ValueError("La aventura ya ha concluido")
    act = _paso(estado["avance"]["paso"])
    if act["modo"] == "libre" and not act["final"] and not ref:
        raise ValueError("En esta parte el orden es libre: activa «Pruebas» y elige la sala en «Ir».")
    dest, err = _destino(estado, ref)
    if err:
        raise ValueError(err)
    finalizar_paso(estado, dest["id"] if dest else None)


def saltar_a(estado, ref):
    """Cambia de paso (pruebas o movimiento manual). No marca el actual como hecho."""
    d = _buscar_paso(ref)
    if not d:
        raise ValueError("Paso no encontrado")
    if estado["mensajes"]:
        resumir_escena(estado)
    estado["avance"]["paso"] = d["id"]
    estado["avance"]["fin"] = False


# ---------- resumen de escena ----------
def memoria_publica(texto):
    """Parte de la memoria que conocen los jugadores (sin los secretos del DM)."""
    return texto.split(MARCA_SECRETO)[0].strip()


def _transcribir(mensajes):
    nombres, lineas = {}, []
    for m in mensajes:
        rol = "DM" if m["role"] == "assistant" else "JUGADORES"
        cont = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        for b in cont:
            if b["type"] == "text" and b["text"].strip():
                lineas.append(f"{rol}: {b['text'].strip()}")
            elif b["type"] == "tool_use":
                nombres[b["id"]] = b["name"]
                if b["name"] != "buscar_reglas":
                    lineas.append(f"[{b['name']}] {json.dumps(b['input'], ensure_ascii=False)}")
            elif b["type"] == "tool_result" and nombres.get(b["tool_use_id"]) != "buscar_reglas":
                lineas.append(f"[resultado] {str(b['content'])[:200]}")
    return "\n".join(lineas)


def resumir_escena(estado):
    act = _paso(estado["avance"]["paso"])
    prompt = f"""PASO DE LA AVENTURA QUE SE CIERRA: {act['id']} «{act['titulo']}»

MEMORIA PREVIA:
{estado['memoria'] or '(ninguna)'}

NOTAS PRIVADAS DEL DM:
{estado['notas'] or '(vacías)'}

ESTADO DEL GRUPO:
{json.dumps({p['nombre']: {'pg': p['pg'], 'estados': p['estados'], 'dinero': p.get('dinero')} for p in estado['personajes'].values()}, ensure_ascii=False)}

TRANSCRIPCIÓN DE LA ESCENA {estado['escena']}:
{_transcribir(estado['mensajes'])}"""
    resp = client.messages.create(
        model=config.MODELO_RESUMEN, max_tokens=1800,
        system=("Eres el escribano de un Dungeon Master. Fusiona la memoria previa con la escena y devuelve la "
                "MEMORIA ACTUALIZADA en Markdown, con un máximo de 300 palabras en total y EXACTAMENTE esta "
                "estructura:\n\n"
                "## Hechos clave\n- ...\n"
                "## Personajes no jugadores\n- **Nombre**: actitud y lo que los jugadores saben de él\n"
                "## Objetos y dinero\n- ...\n"
                "## Estado del grupo\n- Nombre: PG, condiciones, recursos gastados\n"
                "## Pistas y misiones\n- ...\n"
                "## Ubicación y momento\n- ...\n"
                "## Gancho\n- ...\n"
                "---SECRETO---\n"
                "## Secretos del DM\n- estadísticas de enemigos, trampas, planes e identidades ocultas "
                "que los jugadores todavía NO conocen\n\n"
                "Todo lo que va antes de ---SECRETO--- debe contener solo lo que los jugadores han visto, oído "
                "o deducido durante la partida. Conserva exactamente nombres y cifras. Sin adornos narrativos."),
        messages=[{"role": "user", "content": prompt}], **_extra(config.MODELO_RESUMEN))
    estado["memoria"] = extraer_texto(resp)
    estado["notas"] = ""
    estado["mensajes"], estado["resultados_pendientes"] = [], []
    estado["combate"] = {"activo": False, "orden": [], "turno": 0, "asalto": 1}
    estado["escena"] += 1


# ---------- prueba por consola ----------
AYUDA = """Comandos (empiezan por /):
  /salir      guarda y termina el programa
  /guardar    guarda la partida
  /escena     completa el paso actual y genera el resumen (sin pasar por el DM)
  /siguiente  abre la escena siguiente
  /ir <id>    salta a un paso (pruebas), p. ej. /ir 5.4
  /estado     muestra PG, oro y el paso actual
  /memoria    muestra el resumen acumulado de la campaña
  /ayuda      esta lista
Cualquier otro texto se envía al DM como acción de los jugadores."""


def _mostrar(r):
    for linea in r["registro"]:
        print(linea)
    print("\n" + r["narracion"])
    for t in r["tiradas_jugador"]:
        print(f"\n🎲 TIRA {t['personaje']}: {t['dado']} {t['bonus']:+d} ({t['motivo']})")
    for a in r["avisos"]:
        print("[AVISO]", a)


def _comando(estado, cmd):
    """Devuelve True si hay que salir del programa."""
    c = cmd.split(maxsplit=1)
    if c[0] == "/salir":
        guardar(estado)
        print("Partida guardada en saves/partida.json")
        return True
    if c[0] == "/guardar":
        guardar(estado)
        print("Guardada.")
    elif c[0] == "/escena":
        try:
            completar_manual(estado)
            guardar(estado)
            print("\n--- PASO COMPLETADO · MEMORIA ---\n" + estado["memoria"])
            print("\nEscribe /siguiente para abrir el siguiente paso o /salir.")
        except ValueError as ex:
            print("No se puede:", ex)
    elif c[0] == "/ir" and len(c) > 1:
        try:
            saltar_a(estado, c[1])
            guardar(estado)
            print("Paso cambiado. Escribe /siguiente para abrirlo.")
        except ValueError as ex:
            print("No se puede:", ex)
    elif c[0] == "/estado":
        pr, _ = progreso(estado)
        print(f"Paso actual: {pr['id']} {pr['titulo']} (parte {pr['parte']})")
        for p in estado["personajes"].values():
            print(f"{p['nombre']}: {p['pg']['actual']}/{p['pg']['max']} PG · "
                  f"{p.get('dinero', {}).get('po', 0)} po · {p['estados'] or '-'}")
    elif c[0] == "/memoria":
        print(estado["memoria"] or "(vacía)")
    else:
        print(AYUDA)
    return False


if __name__ == "__main__":
    detalle = input("Detalle (breve/normal/detallada) [normal]: ").strip() or "normal"
    reanudar = (SAVES / "partida.json").exists() and \
        input("¿Cargar la partida guardada? (s/n) [n]: ").strip().lower() == "s"
    estado = cargar() if reanudar else nueva_partida(detalle)
    estado["detalle"] = detalle
    print(AYUDA)
    try:
        r = None if reanudar else abrir_escena(estado)
        while True:
            if r:
                _mostrar(r)
                if r["escena_terminada"]:
                    print("\n--- PASO COMPLETADO · MEMORIA ---\n" + estado["memoria"])
                    print("\nEscribe /siguiente para abrir el siguiente paso o /salir.")
                r = None
            t = input("\n> ").strip()
            if not t:
                continue
            if t == "/siguiente":
                r = abrir_escena(estado)
            elif t.startswith("/"):
                if _comando(estado, t):
                    break
            else:
                r = turno(estado, t)
    except KeyboardInterrupt:
        guardar(estado)
        print("\nInterrumpido. Partida guardada.")