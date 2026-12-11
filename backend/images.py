import os, hashlib, sys, time, threading
from pathlib import Path
from urllib.parse import quote
import requests
import anthropic
from dotenv import load_dotenv
import config

load_dotenv(override=True)
client = anthropic.Anthropic()

CARPETA = Path("data/imagenes")
CARPETA.mkdir(parents=True, exist_ok=True)
BASE_ANONIMA = "https://image.pollinations.ai/prompt/"
BASE_CLAVE = "https://gen.pollinations.ai/image/"
ANCHO, ALTO = 640, 360
ESPERA_MIN = 16           # separación mínima entre peticiones propias
ESPERA_MAX = 45           # máximo que esperamos por un Retry-After antes de rendirnos
_ultimo = 0.0
_cerrojo = threading.Lock()

SISTEMA = (
    "You write prompts for an AI image generator. Given a Dungeon Master's narration, write ONE prompt in "
    "English (max 60 words) describing the single most visual moment: setting, lighting, mood and a wide "
    "cinematic composition. Style: painterly high-fantasy concept art in a pulp-adventure Eberron-like world "
    "(magic-powered technology, noir cities, ancient ruins). Show the adventurers only if relevant, as a small "
    "group seen from behind or at a distance. No text, letters, logos or watermarks. No gore. No real people "
    "or existing characters. Output only the prompt."
)


def _texto(resp):
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def generar_prompt(narracion, estado=None):
    grupo = "a group of four adventurers"
    if estado:
        grupo = ", ".join(f"{p['raza']} {p['clase']}" for p in estado["personajes"].values())
    modelo = config.MODELO_IMAGEN_PROMPT
    t = config.thinking_off(modelo)
    resp = client.messages.create(
        model=modelo, max_tokens=1500, system=SISTEMA,
        messages=[{"role": "user", "content": f"Adventurers: {grupo}\n\nNarration:\n{narracion[:2500]}"}],
        **({"extra_body": {"thinking": t}} if t else {}))
    return _texto(resp)


def _segundos(valor):
    try:
        return int(float(valor))
    except (TypeError, ValueError):
        return None


def descargar(prompt):
    """Descarga la imagen (con caché por prompt) y devuelve la ruta."""
    global _ultimo
    clave = hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:16]
    for ext in ("jpg", "png"):
        f = CARPETA / f"{clave}.{ext}"
        if f.exists():
            return f

    api_key = os.getenv("POLLINATIONS_API_KEY", "").strip()
    texto = quote(prompt[:700])
    semilla = int(clave, 16) % 100000
    if api_key:
        url = f"{BASE_CLAVE}{texto}?model=flux&width={ANCHO}&height={ALTO}&seed={semilla}"
        cabeceras = {"Authorization": f"Bearer {api_key}"}
    else:
        url = f"{BASE_ANONIMA}{texto}?width={ANCHO}&height={ALTO}&model=flux&nologo=true&seed={semilla}"
        cabeceras = {}

    err = "sin respuesta"
    with _cerrojo:
        for intento in range(3):
            falta = ESPERA_MIN - (time.time() - _ultimo)
            if falta > 0:
                time.sleep(falta)
            _ultimo = time.time()
            try:
                r = requests.get(url, headers=cabeceras, timeout=120)
            except requests.RequestException as ex:
                err = str(ex)
                continue
            tipo = r.headers.get("content-type", "")
            if r.status_code == 200 and tipo.startswith("image/"):
                f = CARPETA / f"{clave}.{'png' if 'png' in tipo else 'jpg'}"
                f.write_bytes(r.content)
                return f
            if r.status_code in (402, 429):
                seg = _segundos(r.headers.get("Retry-After"))
                err = (f"HTTP {r.status_code}: límite de uso del servicio de imágenes"
                       + (f" (reintenta en {seg} s)" if seg is not None else "")
                       + (". Con clave: sin saldo (pollen)." if api_key else ". Modo anónimo."))
                if seg is not None and seg <= ESPERA_MAX and intento < 2:
                    time.sleep(seg + 1)
                    continue
                break
            err = f"HTTP {r.status_code} ({tipo or 'sin tipo'}): {r.text[:150]}"
            if r.status_code not in (500, 502, 503, 504):
                break
    raise RuntimeError(err)


def imagen_para_escena(narracion, estado=None):
    prompt = generar_prompt(narracion, estado)
    f = descargar(prompt)
    return f"/imagenes/{f.name}", prompt


if __name__ == "__main__":
    texto = " ".join(sys.argv[1:]) or "Una carreta cruza al amanecer las puertas de una ciudad amurallada de Eberron."
    url, prompt = imagen_para_escena(texto)
    print("Prompt:", prompt)
    print("Guardada:", url)