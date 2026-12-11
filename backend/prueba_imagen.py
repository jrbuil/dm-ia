import time, requests

url = ("https://image.pollinations.ai/prompt/dragon%20over%20sharn%20" + str(int(time.time()))
       + "?width=512&height=512&model=flux&nologo=true")
t0 = time.time()
try:
    r = requests.get(url, timeout=120)
except requests.RequestException as ex:
    print("Error de red:", ex)
    raise SystemExit

tipo = r.headers.get("content-type", "")
print(f"Estado: {r.status_code} · tardó {time.time() - t0:.1f} s · tipo: {tipo}")
for h in ("X-Cache", "Retry-After", "Payment-Required"):
    print(f"{h}: {r.headers.get(h)}")
if not tipo.startswith("image/"):
    print("Cuerpo:", r.text[:300])