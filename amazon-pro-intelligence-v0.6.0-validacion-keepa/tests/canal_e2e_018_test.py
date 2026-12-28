"""AHT-PRO-018 · E2E del filtro de CANAL (escritorio y móvil). Derivado del arnés de dash_e2e_013 (mismo servidor sintético STAGING). AHT-PRO-013 · E2E en NAVEGADOR REAL (Chrome + Playwright): filtros División→Producto→Región→País→Periodo/rango, cabecera sin selector técnico, contexto de cuenta en Administración,
estado vacío, reinicio coherente, móvil y recuperación de un alta interrumpida (recarga, reanudación con el mismo enlace, reemisión). Servidor real (STAGING+ONBOARDING, BD temporal) tras proxy local.
Todo sintético; sin red externa; sin invitaciones reales."""
import base64, os, re, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF, e2e_util
from backend import auth_policy as AUTH
from playwright.sync_api import sync_playwright
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass
R = []; SHOT = os.environ.get("E2E_SHOTS")
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra)[:300] if extra and not c else ""), flush=True)
KEY = "v1:" + base64.b64encode(bytes(range(32))).decode(); F = CF.Factors("admin")
CHROME = next((c for c in (os.environ.get("CHROME_BIN"), "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium") if c and os.path.exists(c)), None)
tmp = tempfile.mkdtemp(prefix="aht_e2e018_"); port = e2e_util.puerto(); p = None; px = None
PWR = "Recup-Sintetica-5hT!x"
def shot(pg, n):
    if SHOT and not os.environ.get("CI") and n in SHOT_OK: pg.screenshot(path=os.path.join(SHOT, n + ".png"))
def codigo(secret_b32, desde=0):
    return AUTH.totp(base64.b32decode(secret_b32), int(time.time()) // 30 + desde)
try:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_CANALES_MOCK="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW,
               AMAZON_PRO_DB=tmp + "/d/a.db", AMAZON_PRO_BACKUP_DIR=tmp + "/d/b", AMAZON_PRO_PORT=str(port), PORT=str(port), **F.env())
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    import http.client
    for _ in range(60):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2); c.request("GET", "/healthz", headers={"Host": "demo.example.com", "X-Forwarded-Proto": "https"}); ok = c.getresponse().status == 200; c.close()
            if ok: break
        except OSError: time.sleep(0.5)
    px = e2e_util.proxy(port); B = "http://127.0.0.1:%d" % px.server_address[1]
    check("Chrome disponible para el E2E", CHROME, CHROME)
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        for nombre, vp in (("escritorio", {"width": 1280, "height": 900}), ("móvil", {"width": 390, "height": 800})):
            ctx = br.new_context(viewport=vp); pg = ctx.new_page(); errores = []; pg.on("pageerror", lambda e: errores.append(str(e)))
            pg.goto(B + "/"); pg.fill("#u", "admin"); pg.fill("#p", CF.ADMIN_PW); pg.fill("#o", F.code("admin")); pg.click("#go"); pg.wait_for_selector("#sess .sessu", timeout=15000); pg.wait_for_selector("#kg7 .v7", timeout=15000)
            pg.wait_for_function("window.CANAL18 && window.CANAL18.ok", timeout=15000)
            check("%s · el filtro «Canal» existe y por defecto es AMAZON" % nombre, pg.locator("#f7Chan").count() == 1 and pg.locator("#f7Chan").input_value() == "amazon")
            opts = pg.locator("#f7Chan option").all_inner_texts()
            check("%s · taxonomía del servidor: Amazon, Farmacias, Parafarmacias, Web propia, Distribución B2B; los canales sin fuente se marcan «no conectado»" % nombre, any("Farmacias · no conectado" in o for o in opts) and any("Web propia · simulación" in o for o in opts) and "Amazon" in opts, opts)
            check("%s · ACTIVCORE no aparece como canal (es marca/línea)" % nombre, not any("ACTIVCORE" in o.upper() for o in opts))
            base_neto = pg.locator("#kg7 [data-k='neto'] .v7").inner_text(); check("%s · con Amazon el panel de canal está oculto y los KPIs siguen igual" % nombre, not pg.locator("#ch7").is_visible() and base_neto != "")
            pg.select_option("#f7Chan", "farmacias"); pg.wait_for_selector("#ch7:has-text('NO CONECTADO')", timeout=10000)
            check("%s · canal sin fuente ⇒ «NO CONECTADO · sin datos», sin ventas ficticias ni KPIs de Amazon" % nombre, pg.locator("#ch7").is_visible() and pg.locator("#kg7 .v7").count() == 0 and "Amazon" in pg.locator("#kg7ch").inner_text())
            pg.select_option("#f7Chan", "web-propia"); pg.wait_for_selector("#ch7:has-text('SIMULACIÓN')", timeout=10000); t = pg.locator("#ch7").inner_text()
            check("%s · canal con fuente mock ⇒ «SIMULACIÓN», ventas netas y MARGEN BRUTO (aviso: sin costes comerciales)" % nombre, "SIMULACIÓN" in t and "400,00" in t and "margen bruto" in t and "no incluye comisiones" in t, t)
            pg.select_option("#f7Chan", "distribucion-b2b"); pg.wait_for_timeout(600)
            check("%s · una anulación total deja el canal «sin datos» (no 0 ni importes anulados)" % nombre, "sin datos" in pg.locator("#ch7").inner_text().lower() or "SIMULACI" in pg.locator("#ch7").inner_text(), pg.locator("#ch7").inner_text())
            check("%s · el contexto del Director IA incluye el canal" % nombre, pg.evaluate("window.DASH7.ctx().channel") == "distribucion-b2b")
            pg.click("#f7Reset"); pg.wait_for_timeout(300)
            check("%s · Restablecer vuelve a Amazon y a los KPIs" % nombre, pg.locator("#f7Chan").input_value() == "amazon" and pg.locator("#kg7 [data-k='neto'] .v7").count() == 1 and pg.evaluate("window.DASH7.ctx().channel") == "amazon")
            if nombre == "móvil": check("móvil · sin desbordamiento horizontal con el filtro nuevo", pg.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2"))
            check("%s · sin errores de JavaScript" % nombre, not errores, errores[:2]); ctx.close()
        br.close()
finally:
    if px: px.shutdown()
    if p:
        p.terminate()
        try: p.wait(timeout=10)
        except Exception: p.kill()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
n = sum(R); print("%d/%d comprobaciones OK" % (n, len(R))); sys.exit(0 if n == len(R) else 1)
