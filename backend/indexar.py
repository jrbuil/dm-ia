import re, sqlite3
from pathlib import Path

TEXTO = Path("data/texto")
REGLAS = Path("data/reglas_clave")
FICHAS = Path("data/monstruos")
DB = Path("data/indice.db")
TAM, TAM_MONSTRUOS, SOLAPE = 1800, 3200, 300


def paginas(fichero):
    txt = fichero.read_text(encoding="utf-8")
    for m in re.finditer(r"\[\[PAGINA (\d+)\]\]\n(.*?)(?=\n\n\[\[PAGINA |\Z)", txt, re.S):
        yield int(m.group(1)), m.group(2).strip()


def limpias(libro):
    """Páginas transcritas con visión: {num_pagina: texto}."""
    d = REGLAS / libro
    if not d.exists():
        return {}
    return {int(f.stem.split("_")[1]): f.read_text(encoding="utf-8").strip()
            for f in d.glob("pagina_*.md") if f.stat().st_size > 0}


def trozos(texto, tam=TAM):
    i = 0
    while i < len(texto):
        fin = min(i + tam, len(texto))
        if fin < len(texto):
            corte = texto.rfind("\n", i + tam // 2, fin)
            fin = corte if corte != -1 else fin
        yield texto[i:fin].strip()
        if fin >= len(texto):
            break
        i = max(fin - SOLAPE, i + 1)


def main():
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.execute("""CREATE VIRTUAL TABLE fragmentos USING fts5(
        texto, libro UNINDEXED, pagina UNINDEXED,
        tokenize='unicode61 remove_diacritics 2')""")
    total = 0
    for f in sorted(TEXTO.glob("*.txt")):
        libro = f.stem
        tam = TAM_MONSTRUOS if "monstruos" in libro.lower() else TAM
        buenas = limpias(libro)
        usadas = 0
        n = 0
        for num, txt in paginas(f):
            if num in buenas:
                txt = buenas[num]            # la versión limpia manda
                usadas += 1
            if len(txt) < 80:
                continue
            for t in trozos(txt, tam):
                if len(t) >= 80:
                    con.execute("INSERT INTO fragmentos VALUES (?,?,?)", (t, libro, num))
                    n += 1
        print(f"{libro}: {n} fragmentos · {usadas} páginas limpias usadas "
              f"({len(buenas)} disponibles)")
        total += n

    # Fichas limpias de monstruos (una por criatura)
    fichas = sorted(FICHAS.glob("*.md")) if FICHAS.exists() else []
    n = 0
    for f in fichas:
        txt = f.read_text(encoding="utf-8").strip()
        m = re.search(r"pág\. (\d+)", txt)
        pag = int(m.group(1)) if m else 0
        for t in trozos(txt, 4500):
            if len(t) >= 80:
                con.execute("INSERT INTO fragmentos VALUES (?,?,?)", (t, "Monstruos - Fichas", pag))
                n += 1
    print(f"Monstruos - Fichas: {n} fragmentos ({len(fichas)} fichas)")
    total += n

    con.commit()
    con.close()
    print("Total:", total)


if __name__ == "__main__":
    main()