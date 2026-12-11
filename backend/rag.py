import re, sqlite3
from pathlib import Path

DB = Path("data/indice.db")

VACIAS = {
    "de", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "o", "a", "en",
    "que", "se", "por", "con", "del", "al", "para", "es", "su", "sus", "lo", "como",
    "si", "no", "mas", "más", "este", "esta", "esto", "ese", "esa", "cuando", "donde",
    "cual", "cuál", "sobre", "entre", "hay", "son", "ser", "puede", "pueden",
}


def _palabras(consulta):
    """Extrae términos útiles de la consulta (sin palabras vacías)."""
    palabras = re.findall(r"\w+", consulta.lower())
    vistos, resultado = set(), []
    for p in palabras:
        if p in VACIAS or len(p) <= 2 or p in vistos:
            continue
        vistos.add(p)
        resultado.append(p)
    return resultado


def _consultar(q, libro, n):
    """Ejecuta una consulta FTS5 y devuelve filas (libro, pagina, texto)."""
    con = sqlite3.connect(DB)
    try:
        sql = """SELECT libro, pagina, texto
                 FROM fragmentos WHERE fragmentos MATCH ?"""
        args = [q]
        if libro:
            sql += " AND libro LIKE ?"
            args.append(f"%{libro}%")
        sql += " ORDER BY bm25(fragmentos) LIMIT ?"
        args.append(n)
        return con.execute(sql, args).fetchall()
    except sqlite3.OperationalError:
        return []
    finally:
        con.close()


def buscar(consulta, libro=None, n=5):
    """Busca fragmentos relevantes.
    1) Intenta con todos los términos (AND).
    2) Si hay pocos resultados, relaja a OR.
    3) Si sigue habiendo pocos, completa con los resultados OR.
    Devuelve una lista de dicts con libro, pagina y texto."""
    palabras = _palabras(consulta)
    if not palabras:
        return []

    candidatos = n * 3
    filas = []
    minimo = min(n, 3)

    q_and = " AND ".join(f'"{p}"' for p in palabras)
    filas = _consultar(q_and, libro, candidatos)

    if len(filas) < minimo:
        q_or = " OR ".join(f'"{p}"' for p in palabras)
        extra = _consultar(q_or, libro, candidatos)
        filas = filas + [f for f in extra if f not in filas]

    # Deduplicar por (libro, página): como mucho 2 fragmentos por página
    por_pagina, final = {}, []
    for l, p, t in filas:
        clave = (l, p)
        por_pagina[clave] = por_pagina.get(clave, 0) + 1
        if por_pagina[clave] <= 2:
            final.append({"libro": l, "pagina": p, "texto": t})
        if len(final) >= n:
            break
    return final


def formatear(resultados, max_chars=1200):
    """Texto listo para insertar en el prompt del DM."""
    bloques = []
    for r in resultados:
        bloques.append(f"[{r['libro']}, pág. {r['pagina']}]\n{r['texto'][:max_chars]}")
    return "\n\n".join(bloques)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Uso: python backend/rag.py <consulta> [--libro=Jugador]")
        sys.exit(1)
    libro = None
    terminos = []
    for a in sys.argv[1:]:
        if a.startswith("--libro="):
            libro = a.split("=", 1)[1]
        else:
            terminos.append(a)
    for r in buscar(" ".join(terminos), libro=libro):
        print(f"--- {r['libro']} · pág {r['pagina']} ---\n{r['texto'][:500]}\n")