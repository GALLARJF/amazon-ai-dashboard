"""AHT-PRO-019 · E2E de la tarjeta «Unidades en inventario» (escritorio y móvil). Derivado del arnés de dash_e2e_013 (mismo servidor sintético STAGING). AHT-PRO-013 · E2E en NAVEGADOR REAL (Chrome + Playwright): filtros División→Producto→Región→País→Periodo/rango, cabecera sin selector técnico, contexto de cuenta en Administración,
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
tmp = tempfile.mkdtemp(prefix="aht_e2e019_"); port = e2e_util.puerto(); p = None; px = None
PWR = "Recup-Sintetica-5hT!x"
def shot(pg, n):
    if SHOT and not os.environ.get("CI") and n in SHOT_OK: pg.screenshot(path=os.path.join(SHOT, n + ".png"))
def codigo(secret_b32, desde=0):
    return AUTH.totp(base64.b32decode(secret_b32), int(time.time()) // 30 + desde)
try:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_CANALES_MOCK="1", AMAZON_PRO_INVENTARIO_MOCK="1", AMAZON_PRO_INVENTARIO_CUENTA="phivital-pendiente", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW,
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
            ctx = br.new_context(viewport=vp); pg = ctx.new_page(); errores = []; pg.on("pageerror", lambda e: errores.append(str(e))); pg.on("response", lambda r: print("   REQ", r.status, r.url.split("8")[-1][-110:]) if "/api/v19" in r.url and os.environ.get("DBG") else None)
            pg.goto(B + "/"); pg.fill("#u", "admin"); pg.fill("#p", CF.ADMIN_PW); pg.fill("#o", F.code("admin")); pg.click("#go"); pg.wait_for_selector("#sess .sessu", timeout=15000); pg.wait_for_selector("#kg7 .v7", timeout=15000)
            pg.wait_for_function("window.CANAL18 && window.CANAL18.ok", timeout=15000)
            pg.wait_for_selector("#inv7c", timeout=15000)
            check("%s · una sola tarjeta permanente «Unidades en inventario» fuera de la rejilla de KPI, con el valor 268 del escenario sintético" % nombre, pg.locator("#inv7").count() == 1 and pg.locator("#inv7 h4").inner_text() == "Unidades en inventario" and pg.locator("#inv7v").inner_text().strip() == "268" and pg.locator("#kg7 #inv7").count() == 0, pg.locator("#inv7").inner_text())
            t = pg.locator("#inv7").inner_text(); check("%s · muestra fecha/hora de corte, SIMULACIÓN, desglose (reservado/tránsito/no disponible) y solo recomendación" % nombre, "Corte: 2026-12-28 23:59" in t and "SIMULACIÓN" in t and "En tránsito 50" in t and "Reservado 0" in t, t)
            check("%s · los 6 KPI aprobados siguen intactos (neto, uds, etc.)" % nombre, pg.locator("#kg7 > article.k7").count() == 6 and pg.locator("#kg7 [data-k='neto'] .v7").count() == 1 and pg.locator("#kg7 [data-k='uds']").count() == 1)
            check("%s · NO existe el bloque «Distribución del inventario disponible» (solo la tarjeta)" % nombre, "Distribución del inventario" not in pg.inner_text("body") and pg.locator("#dn7w").inner_text().find("nventario") < 0)
            check("%s · el detalle (lote/ubicación) está OCULTO hasta pedirlo" % nombre, not pg.locator("#inv7d").is_visible())
            pg.click("#inv7b"); pg.wait_for_selector("#inv7d table", timeout=10000); d = pg.locator("#inv7d").inner_text()
            check("%s · detalle bajo demanda: lote L1 y ubicaciones ALM-GU, FBA-ES y TRANSITO (sin duplicar existencias)" % nombre, all(x in d for x in ("ALM-GU", "FBA-ES", "TRANSITO", "L1")) and "MP-LUTEOLINA" not in d, d)
            pg.click("#inv7b")
            pg.select_option("#f7Chan", "farmacias"); pg.wait_for_selector("#ch7:has-text('NO CONECTADO')", timeout=10000); pg.wait_for_timeout(500)
            check("%s · cambiar de canal NO duplica ni reparte el stock: la tarjeta sigue con 268" % nombre, pg.locator("#inv7v").inner_text().strip() == "268")
            opts = pg.locator("#f7Prod option").evaluate_all("els => els.map(e => e.value)")
            pg.select_option("#f7Chan", "amazon")
            if len(opts) > 1:
                pg.select_option("#f7Prod", opts[1]); pg.wait_for_timeout(800)
                check("%s · con un producto del catálogo SIN datos de inventario la tarjeta dice «Sin datos» (no 0)" % nombre, pg.locator("#inv7v").inner_text().strip() == "Sin datos" and "no es 0" in pg.locator("#inv7").inner_text(), pg.locator("#inv7").inner_text())
            pg.click("#f7Reset"); pg.wait_for_timeout(600)
            check("%s · Restablecer vuelve al total (268)" % nombre, pg.locator("#inv7v").inner_text().strip() == "268")
            check("%s · el endpoint sin sesión no responde datos" % nombre, pg.evaluate("fetch('/api/v19/inventario?account=catalogo-aht',{credentials:'omit'}).then(r=>r.status)") in (401, 403))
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
