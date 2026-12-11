import random, re

_rng = random.SystemRandom()           # aleatoriedad del sistema operativo
_TERMINO = re.compile(r"([+-]?)\s*(?:(\d*)d(\d+)|(\d+))", re.I)


def tirar(expresion):
    """Tira una expresión como '1d20+5', '2d6+1d4-1' o '3d8'.
    Devuelve {'expr', 'desglose', 'mod', 'total'}."""
    expr = expresion.replace(" ", "")
    if not expr or not re.fullmatch(r"([+-]?(\d*d\d+|\d+))+", expr, re.I):
        raise ValueError(f"Expresión de dados no válida: {expresion!r}")
    desglose, mod, total = [], 0, 0
    for signo, n, caras, fijo in _TERMINO.findall(expr):
        s = -1 if signo == "-" else 1
        if caras:
            n, caras = int(n or 1), int(caras)
            if not (1 <= n <= 100 and 2 <= caras <= 1000):
                raise ValueError("Número de dados o caras fuera de rango")
            res = [_rng.randint(1, caras) for _ in range(n)]
            desglose.append({"dados": f"{n}d{caras}", "resultados": res, "signo": s})
            total += s * sum(res)
        else:
            mod += s * int(fijo)
            total += s * int(fijo)
    return {"expr": expresion, "desglose": desglose, "mod": mod, "total": total}


def d20(mod=0):
    return tirar(f"1d20{mod:+d}")


def natural(resultado):
    """Valor natural del primer d20 de una tirada (para críticos y pifias)."""
    return resultado["desglose"][0]["resultados"][0]


def iniciativa(combatientes):
    """combatientes: lista de dicts con 'nombre' e 'iniciativa' (modificador).
    Devuelve la lista ordenada de mayor a menor, desempatando por modificador y luego al azar."""
    tiradas = []
    for c in combatientes:
        r = d20(c["iniciativa"])
        tiradas.append({"nombre": c["nombre"], "total": r["total"],
                        "mod": c["iniciativa"], "azar": _rng.random()})
    tiradas.sort(key=lambda t: (t["total"], t["mod"], t["azar"]), reverse=True)
    return [{"nombre": t["nombre"], "total": t["total"]} for t in tiradas]


if __name__ == "__main__":
    print(tirar("1d20+5"))
    print(tirar("2d6+1d4-1"))
    print(iniciativa([{"nombre": "Guerrero", "iniciativa": 2},
                      {"nombre": "Pícaro", "iniciativa": 7},
                      {"nombre": "Goblin", "iniciativa": 1}]))