import sys
from pathlib import Path
sys.path.insert(0, "backend")
import dm

A = Path("data/aventura")
pasos = dm._pasos()
print(f"Pasos jugables: {len(pasos)} · con código del libro: {sum(1 for p in pasos if p.get('codigo'))}")

tam, sin_sit = {}, []
for p in pasos:
    f = A / "pasos" / f"{p['id']}.md"
    if not f.exists():
        continue
    t = f.read_text(encoding="utf-8")
    tam[p["id"]] = len(t)
    if "Situación inicial" not in t:
        sin_sit.append(p["id"])
print("Fichas que faltan:", [p["id"] for p in pasos if p["id"] not in tam] or "ninguna")
print("Fichas sin «Situación inicial»:", sin_sit or "ninguna")
if tam:
    print(f"Tamaño de fichas (caracteres): mín {min(tam.values())} · máx {max(tam.values())} · "
          f"6.2 = {tam.get('6.2', '—')}")

for n in range(1, 7):
    f = A / f"ambientacion_p{n}.md"
    t = f.read_text(encoding="utf-8").strip() if f.exists() else ""
    estado = "FALTA" if not t else ("marcador (sin ambientación)" if t.startswith("(sin ambientaci") else f"{len(t)} caracteres")
    print(f"Ambientación parte {n}: {estado}")
for nombre in ("premisa.md", "reglas_p5.md"):
    print(f"{nombre}:", "OK" if (A / nombre).exists() else "FALTA")
print("Zonas:", sorted(f.stem for f in (A / "zonas").glob("*.md")))

e = dm.nueva_partida("normal", ["pj_guerrero", "pj_picara", "pj_clerigo", "pj_maga"])
s = dm.sistema(e)
print(f"\nPrompt de sistema del paso {e['avance']['paso']}: {len(s)} caracteres (≈{len(s) // 4} tokens por llamada)")
t11 = (A / "pasos" / "1.1.md")
if t11.exists():
    txt = t11.read_text(encoding="utf-8")
    i = txt.find("Situación inicial")
    print("\n--- Situación inicial de 1.1 ---\n" + txt[i:i + 700])