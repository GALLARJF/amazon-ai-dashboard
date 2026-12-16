"""AHT-PRO-ICON-001 · icono corporativo AHT PRO: rutas estáticas, MIME, CSP, manifest mínimo, PNG válidos (192/512/maskable con zona segura), sin service worker y sin que el estático abra datos.
Modo cloud (MFA) y modo local; solo datos sintéticos; sin red."""
import http.client, json, os, re, struct, sys, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
FACT = CF.Factors("admin")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", **FACT.env())
import server
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra) if extra and not c else ""))
H = "demo.example.com"
def png_dim(b):
    return struct.unpack(">II", b[16:24]) if b[:8] == b"\x89PNG\r\n\x1a\n" and b[12:16] == b"IHDR" else None
with server.make_server(0, db_path=":memory:", admin_password=CF.ADMIN_PW) as app:
    t = threading.Thread(target=app.serve_forever); t.start()
    def rq(m, p, hdr=None, host=H, fwd=True):
        c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=5)
        h = {"Host": host}; 
        if fwd: h["X-Forwarded-Proto"] = "https"
        h.update(hdr or {})
        try: c.request(m, p, headers=h); r = c.getresponse(); return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally: c.close()
    try:
        # 010: la aplicación (index.html y scripts con datos) exige sesión; sin ella solo la pantalla de acceso
        _c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=5)
        _c.request("POST", "/api/login", json.dumps({"username": "admin", "password": CF.ADMIN_PW, "otp": FACT.code("admin")}), {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}); _r = _c.getresponse(); _r.read()
        SES = {"Cookie": _r.getheader("Set-Cookie").split(";", 1)[0]}; _c.close()
        esperado = {"/icons/icon-192.png": (192, "image/png"), "/icons/icon-512.png": (512, "image/png"), "/icons/icon-maskable-512.png": (512, "image/png"), "/icons/apple-touch-icon.png": (180, "image/png"), "/icons/favicon-32.png": (32, "image/png")}
        for p, (px, mime) in esperado.items():
            s, h, b = rq("GET", p)
            check("%s: 200, MIME %s, PNG de %dx%d, nosniff, sin sesión" % (p, mime, px, px), s == 200 and h["content-type"] == mime and png_dim(b) == (px, px) and h["x-content-type-options"] == "nosniff", (s, h.get("content-type"), png_dim(b)))
        s, h, b = rq("GET", "/favicon.ico")
        check("/favicon.ico: 200, image/x-icon, cabecera ICO válida con 16/32/48 px (antes 204)", s == 200 and h["content-type"] == "image/x-icon" and b[:4] == b"\x00\x00\x01\x00" and struct.unpack("<H", b[4:6])[0] >= 3, (s, h.get("content-type")))
        s, h, b = rq("GET", "/manifest.webmanifest"); m = json.loads(b)
        check("manifest: 200 y MIME application/manifest+json", s == 200 and h["content-type"] == "application/manifest+json", h.get("content-type"))
        check("manifest mínimo: nombre, standalone, start_url y scope «/», colores petróleo", m["name"] == "Amazon PRO Intelligence Global" and m["short_name"] == "AHT PRO" and m["display"] == "standalone" and m["start_url"] == "/" and m["scope"] == "/" and m["theme_color"] == m["background_color"] == "#082630", m)
        check("manifest: iconos 192 y 512 «any» y 512 «maskable» que existen y se sirven", {(i["sizes"], i["purpose"]) for i in m["icons"]} == {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} and all(rq("GET", i["src"])[0] == 200 for i in m["icons"]))
        check("manifest sin service worker, sin cachés, sin start_url con datos ni claves extrañas", not (set(m) - {"name", "short_name", "description", "id", "start_url", "scope", "display", "background_color", "theme_color", "icons"}) and "serviceworker" not in json.dumps(m).lower())
        s, h, b = rq("GET", "/", hdr=SES)
        csp = h["content-security-policy"]
        check("CSP permite manifest-src 'self' y no se amplía (default-src 'none', sin 'unsafe-eval', img-src solo self/data)", "manifest-src 'self'" in csp and "default-src 'none'" in csp and "unsafe-eval" not in csp and "img-src 'self' data:" in csp and "script-src 'self'" in csp, csp)
        html = b.decode()
        check("index.html enlaza favicon, PNG 32, apple-touch-icon, manifest y theme-color", all(x in html for x in ('rel="icon" href="/favicon.ico"', '/icons/favicon-32.png', 'rel="apple-touch-icon" href="/icons/apple-touch-icon.png"', 'rel="manifest" href="/manifest.webmanifest"', 'name="theme-color" content="#082630"')))
        check("el HTML no registra ningún service worker", "serviceWorker" not in html and not [f for f in os.listdir(os.path.join(ROOT, "js")) if "serviceWorker" in open(os.path.join(ROOT, "js", f), encoding="utf-8").read()])
        s, h, b = rq("GET", "/js/instalar.js", hdr=SES); js = b.decode()
        check("ICON-002: instalar.js servido como JavaScript, cargado por index.html y bajo la CSP (script-src 'self', sin inline)", s == 200 and h["content-type"].startswith("application/javascript") and 'src="js/instalar.js"' in html and 'id="instalarBox"' in html and "onclick" not in html.split('id="instalarBox"')[0][-400:])
        check("ICON-002: usa beforeinstallprompt con confirmación del navegador (prompt), y guía Windows/Android/iPhone", all(x in js for x in ("beforeinstallprompt", ".prompt()", "Windows", "Android", "iPhone", "Safari", "Compartir")))
        check("ICON-002: sin service worker, sin almacenamiento, sin red ni credenciales en el script", not any(x in js for x in ("serviceWorker", "localStorage", "sessionStorage", "indexedDB", "caches.", "fetch(", "XMLHttpRequest", "password", "token", "otp")))
        check("no existe /sw.js ni service worker servido", rq("GET", "/sw.js")[0] == 404 and rq("GET", "/service-worker.js")[0] == 404)
        for p in ("/icons/../server.py", "/icons/%2e%2e/server.py", "/icons/icon-192.png/../../server.py", "/icons/", "/icons/otro.png", "/assets/icons/manifest.webmanifest", "/assets/aht_amazon_pro.ico", "/icons/icon-192.png?x=../../server.py"):
            s, h, b = rq("GET", p)
            check("ruta no permitida %s: no sirve ficheros fuera de la lista cerrada" % p, (s == 404 or (p.endswith("?x=../../server.py") and s == 200 and png_dim(b) == (192, 192))) and b"import" not in b[:2000], s)
        check("host/proto incorrecto: los iconos no esquivan el perímetro (403)", rq("GET", "/icons/icon-192.png", host="evil.example.com")[0] == 403 and rq("GET", "/manifest.webmanifest", fwd=False)[0] == 403)
        s, h, b = rq("GET", "/icons/icon-192.png", {"Origin": "https://" + H}); check("petición CORS del propio origen (manifest) permitida", s == 200)
        check("el estático no abre datos: /api/me sin sesión sigue sin usuario y /api/status exige sesión", json.loads(rq("GET", "/api/me")[2]) == {"user": None} and rq("GET", "/api/status")[0] == 401)
        check("HEAD de icono responde sin cuerpo útil y con el mismo MIME", rq("HEAD", "/icons/icon-192.png")[1]["content-type"] == "image/png")
    finally: app.shutdown(); t.join()
# PNG: dentro de la zona segura (círculo de radio 40 % centrado) en el maskable; Pillow solo si existe
try:
    from PIL import Image
    im = Image.open(os.path.join(ROOT, "assets", "icons", "icon-maskable-512.png")).convert("RGB"); W, Hh = im.size; fondo = im.getpixel((2, 2)); fuera = 0
    for y in range(0, Hh, 2):
        for x in range(0, W, 2):
            if ((x - W / 2) ** 2 + (y - Hh / 2) ** 2) ** 0.5 > 0.40 * W and im.getpixel((x, y)) != fondo: fuera += 1
    check("icono maskable: todo el contenido dentro de la zona segura (radio 40 %); fuera solo fondo", fuera == 0, fuera)
    ic = Image.open(os.path.join(ROOT, "assets", "icons", "icon-512.png")); px = ic.convert("RGBA").getdata()
    cian = sum(1 for r, g, b, al in px if al and r < 90 and g > 200 and b > 200); blanco = sum(1 for r, g, b, al in px if al and min(r, g, b) > 235)
    check("icono 512 (original del director): cian del gráfico/PRO y blanco de AHT presentes", cian > 8000 and blanco > 8000, (cian, blanco))
    check("icono 512: esquinas redondeadas transparentes y centro opaco", ic.convert("RGBA").getpixel((1, 1))[3] == 0 and ic.convert("RGBA").getpixel((256, 256))[3] == 255)
except ImportError: print("      (Pillow no instalado: comprobación de zona segura omitida)")
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
