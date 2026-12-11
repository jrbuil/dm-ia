import re, sys, json, threading, hashlib
from pathlib import Path
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent))
import dm      # noqa: E402
import images  # noqa: E402

app = FastAPI()
FRONT = Path("frontend")
cerrojo = threading.Lock()          # una sola llamada al DM a la vez
lock_img = threading.Lock()         # una sola generación de imagen a la vez
G = {"estado": None}
TAM_GRUPO = 4

app.mount("/imagenes", StaticFiles(directory=str(images.CARPETA)), name="imagenes")


class Accion(BaseModel):
    texto: str


class NuevaPartida(BaseModel):
    detalle: str = "normal"
    ids: list[str] | None = None


class Detalle(BaseModel):
    detalle: str


class Ir(BaseModel):
    id: str


def _req():
    if not G["estado"]:
        raise HTTPException(400, "No hay partida activa")
    return G["estado"]


def _seguro(fn, *args):
    try:
        return fn(*args)
    except HTTPException:
        raise
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    except Exception as ex:
        raise HTTPException(500, f"{type(ex).__name__}: {ex}")


def _registrar(r):
    e = G["estado"]
    log = e.setdefault("log_ui", [])
    for linea in r["registro"]:
        log.append({"tipo": "dado", "texto": linea})
    if r["narracion"]:
        log.append({"tipo": "dm", "texto": r["narracion"]})
    for a in r["avisos"]:
        log.append({"tipo": "aviso", "texto": a})
    if r["escena_terminada"]:
        fin = e["avance"].get("fin")
        log.append({"tipo": "sistema",
                    "texto": "La aventura ha concluido." if fin else "Paso completado. Pulsa «Siguiente escena» para continuar."})
    e["tiradas_ui"] = r["tiradas_jugador"]
    del log[:-200]
    dm.guardar(e)


def _ultima_narracion(e):
    for m in reversed(e.get("log_ui", [])):
        if m["tipo"] == "dm":
            return m["texto"]
    return ""


def _clave(t):
    return hashlib.sha1(t.encode("utf-8")).hexdigest()[:12]


def _vista():
    e = G["estado"]
    if not e:
        return {"activa": False}
    narr = _ultima_narracion(e)
    img = e.get("imagen") or {}
    paso, pasos = dm.progreso(e)
    return {
        "activa": True, "escena": e["escena"], "detalle": e["detalle"],
        "combate": e["combate"], "memoria": dm.memoria_publica(e["memoria"]),
        "paso": paso, "pasos": pasos,
        "personajes": [{"id": p["id"], "nombre": p["nombre"], "raza": p["raza"], "clase": p["clase"],
                        "nivel": p["nivel"], "pg": p["pg"], "ca": p["ca"]["total"],
                        "estados": p["estados"], "ataques": p["ataques"],
                        "equipo": p.get("equipo", []),
                        "dinero": p.get("dinero", {})} for p in e["personajes"].values()],
        "log": e.get("log_ui", [])[-80:], "tiradas": e.get("tiradas_ui", []),
        "imagen": img.get("url"),
        "imagen_pendiente": bool(narr) and img.get("clave") != _clave(narr),
    }


@app.get("/")
def inicio():
    return FileResponse(FRONT / "index.html")


@app.get("/api/estado")
def estado():
    return _vista()


@app.get("/api/personajes")
def personajes():
    return [{"id": p["id"], "nombre": p["nombre"], "raza": p["raza"], "clase": p["clase"],
             "nivel": p["nivel"]} for p in dm.cargar_personajes()]


@app.get("/api/personaje/{pid}")
def ficha(pid: str):
    """Ficha completa de un personaje de la partida en curso."""
    e = _req()
    p = e["personajes"].get(pid)
    if not p:
        raise HTTPException(404, "Personaje no encontrado")
    return p


@app.get("/api/retrato/{pid}")
def retrato(pid: str):
    """Retrato PNG del personaje: <id>.png en data/ o en saves/personajes/."""
    if not re.fullmatch(r"[a-z0-9_]{3,40}", pid):
        raise HTTPException(404, "Sin retrato")
    for carpeta in (Path("data"), dm.SAVES / "personajes"):
        f = carpeta / f"{pid}.png"
        if f.is_file():
            return FileResponse(f, media_type="image/png",
                                headers={"Cache-Control": "max-age=3600"})
    raise HTTPException(404, "Sin retrato")


@app.post("/api/personajes")
def nuevo_personaje(p: dict):
    try:
        dm.validar_personaje(p)
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    if not re.fullmatch(r"[a-z0-9_]{3,40}", str(p["id"])):
        raise HTTPException(400, "id no válido (a-z, 0-9 y _; de 3 a 40 caracteres)")
    carpeta = dm.SAVES / "personajes"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"{p['id']}.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ok": True}


@app.post("/api/nueva")
def nueva(d: NuevaPartida):
    if d.detalle not in dm.config.DETALLE:
        raise HTTPException(400, "Detalle no válido")
    ids = list(dict.fromkeys(d.ids or []))
    if len(ids) != TAM_GRUPO:
        raise HTTPException(400, f"El grupo debe tener exactamente {TAM_GRUPO} personajes")
    with cerrojo:
        e = _seguro(dm.nueva_partida, d.detalle, ids)
        if len(e["personajes"]) != TAM_GRUPO:
            raise HTTPException(400, "Alguno de los personajes elegidos no existe")
        G["estado"] = e
        _registrar(_seguro(dm.abrir_escena, e))
    return _vista()


@app.post("/api/cargar")
def cargar():
    with cerrojo:
        try:
            G["estado"] = dm.cargar()
        except FileNotFoundError:
            raise HTTPException(404, "No hay partida guardada")
    return _vista()


@app.post("/api/accion")
def accion(a: Accion):
    e = _req()
    with cerrojo:
        e.setdefault("log_ui", []).append({"tipo": "jugador", "texto": a.texto})
        _registrar(_seguro(dm.turno, e, a.texto))
    return _vista()


@app.post("/api/detalle")
def detalle(d: Detalle):
    e = _req()
    if d.detalle not in dm.config.DETALLE:
        raise HTTPException(400, "Detalle no válido")
    with cerrojo:
        e["detalle"] = d.detalle
        dm.guardar(e)
    return _vista()


@app.post("/api/escena/cerrar")
def cerrar():
    """Completa el paso actual (botón «Completar paso»)."""
    e = _req()
    with cerrojo:
        _seguro(dm.completar_manual, e)
        e["tiradas_ui"] = []
        fin = e["avance"].get("fin")
        e.setdefault("log_ui", []).append(
            {"tipo": "sistema",
             "texto": "La aventura ha concluido." if fin else "Paso completado. Pulsa «Siguiente escena» para continuar."})
        dm.guardar(e)
    return _vista()


@app.post("/api/paso/ir")
def ir(d: Ir):
    """Salta a un paso (modo pruebas o movimiento manual en partes de orden libre)."""
    e = _req()
    with cerrojo:
        _seguro(dm.saltar_a, e, d.id)
        e["tiradas_ui"] = []
        e.setdefault("log_ui", []).append(
            {"tipo": "sistema", "texto": "Cambio de paso. Pulsa «Siguiente escena» para abrirlo."})
        dm.guardar(e)
    return _vista()


@app.post("/api/escena/siguiente")
def siguiente():
    e = _req()
    with cerrojo:
        _registrar(_seguro(dm.abrir_escena, e))
    return _vista()


@app.post("/api/imagen")
def imagen():
    e = _req()
    narr = _ultima_narracion(e)
    if not narr:
        raise HTTPException(400, "Aún no hay narración que ilustrar")
    with lock_img:
        try:
            url, prompt = images.imagen_para_escena(narr, e)
        except Exception as ex:
            raise HTTPException(502, f"No se pudo generar la imagen: {ex}")
        e["imagen"] = {"url": url, "clave": _clave(narr), "prompt": prompt}
    return _vista()


@app.post("/api/reiniciar")
def reiniciar():
    with cerrojo:
        G["estado"] = None
    return _vista()


if __name__ == "__main__":
    print("Abre http://127.0.0.1:8000 en el navegador")
    uvicorn.run(app, host="127.0.0.1", port=8000)