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
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_CANALES_MOCK="1", AMAZON_PRO_INVENTARIO_MOCK="1", AMAZON_PRO_INVENTARIO_CUENTA="phivital-pendiente", AMAZON_PRO_INVENTARIO_ESCENARIO="alerta", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW,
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
            ctx = br.new_context(viewport=vp); pg = ctx.new_page(); errores = []; pg.on("pageerror", lambda e: errores.append(str(e))); pass
            pg.goto(B + "/"); pg.fill("#u", "admin"); pg.fill("#p", CF.ADMIN_PW); pg.fill("#o", F.code("admin")); pg.click("#go"); pg.wait_for_selector("#sess .sessu", timeout=15000); pg.wait_for_selector("#kg7 .v7", timeout=15000)
            pg.wait_for_function("window.CANAL18 && window.CANAL18.ok", timeout=15000)
            pg.wait_for_selector("#inv7c", timeout=15000); V = lambda: pg.locator("#inv7v").inner_text().strip()
            check("%s · una sola tarjeta permanente «Unidades en inventario» fuera de la rejilla de KPI (escenario de alerta: 68 disponibles)" % nombre, pg.locator("#inv7").count() == 1 and pg.locator("#inv7 h4").inner_text() == "Unidades en inventario" and V() == "68" and pg.locator("#kg7 #inv7").count() == 0, pg.locator("#inv7").inner_text())
            t = pg.locator("#inv7").inner_text(); check("%s · corte, SIMULACIÓN, desglose y señal breve de alerta (solo recomendación)" % nombre, "Corte: 2026-12-28 23:59" in t and "SIMULACIÓN" in t and "En tránsito 50" in t and "alerta anticipada de reposición" in t.lower() and "sin pedidos automáticos" in t, t)
            check("%s · los 6 KPI aprobados siguen intactos y NO hay bloque «Distribución del inventario»" % nombre, pg.locator("#kg7 > article.k7").count() == 6 and "Distribución del inventario" not in pg.inner_text("body"))
            pg.wait_for_selector("#n7 .inv-al", timeout=15000); al = pg.locator("#n7 .inv-al")
            check("%s · alerta de inventario DENTRO de «Notificaciones del Director IA» (sin panel duplicado): SKU, nivel, fecha de falta y fecha límite" % nombre, al.count() == 1 and pg.get_by_text("Notificaciones del Director IA").count() == 1 and al.first.get_attribute("data-sku") == "SKU-ACT" and al.first.get_attribute("data-nivel") == "anticipada" and "Falta estimada: 2027-01-15" in al.first.inner_text() and "Fecha límite de acción: 2026-12-28" in al.first.inner_text(), al.first.inner_text())
            check("%s · el detalle (lead times, fórmula, BOM, recomendación) está cerrado hasta pedirlo y es solo recomendación" % nombre, not pg.locator("#n7 .inv-det").first.evaluate("e => e.open") and "sin pedidos automáticos" in al.first.inner_text())
            pg.click("#n7 .inv-det summary"); dt = pg.locator("#n7 .inv-det").inner_text()
            check("%s · detalle bajo demanda: punto de pedido, plazos 30+10+5+3 = 48 d, materia prima y revisión humana" % nombre, "punto de pedido" in dt and "= 48 d" in dt and "MP-LUTEOLINA" in dt and "revisión humana" in dt, dt)
            pg.click("#inv7b"); pg.wait_for_selector("#inv7d table", timeout=10000); d = pg.locator("#inv7d").inner_text()
            check("%s · detalle de stock bajo demanda: lote L1 y ALM-GU/FBA-ES/TRANSITO, sin materias primas" % nombre, all(x in d for x in ("ALM-GU", "FBA-ES", "TRANSITO", "L1")) and "MP-LUTEOLINA" not in d, d); pg.click("#inv7b")
            # ---- filtros contextuales
            pg.select_option("#f7Per", "anio"); pg.select_option("#f7Chan", "distribucion-b2b"); pg.wait_for_selector("#adv7", timeout=15000)
            pg.wait_for_selector("#ch7:has-text('CRM')", timeout=15000)
            tp = lambda: pg.locator("#ch7").inner_text()
            check("%s · «Más filtros» contextual para canales CRM (cerrado por defecto) y el panel muestra ventas, unidades y margen bruto del canal" % nombre, not pg.locator("#adv7").evaluate("e => e.open") and "1080,00" in tp() and "unidades 60" in tp() and "margen bruto" in tp() and "SIMULACIÓN" in tp(), tp())
            pg.click("#adv7 summary"); pg.wait_for_selector("#f7Ccaa", timeout=5000)
            check("%s · selectores visibles: ubicación (CCAA con nombre), provincia, localidad, comercial, cliente y estado" % nombre, all(pg.locator(i).count() == 1 for i in ("#f7Ccaa", "#f7Prov", "#f7Loc", "#f7Ven", "#f7Cli", "#f7Est")) and "Madrid" in pg.locator("#f7Ccaa").inner_text() and "Cataluña" in pg.locator("#f7Ccaa").inner_text())
            pg.select_option("#f7Ccaa", "MD"); pg.wait_for_selector("#ch7:has-text('Ubicación (CCAA) = Madrid')", timeout=10000)
            check("%s · filtro MD (Madrid): ventas y unidades coherentes (1080,00 · 60) y el filtro se declara" % nombre, "1080,00" in tp() and "unidades 60" in tp(), tp())
            pg.select_option("#f7Ven", "VEN-02"); pg.wait_for_selector("#ch7:has-text('sin datos para el filtro')", timeout=10000)
            check("%s · MD + comercial VEN-02 ⇒ «sin datos para el filtro (no es cero)», no importes" % nombre, "no es cero" in tp() and "1.080" not in tp(), tp())
            pg.select_option("#f7Ven", "VEN-01"); pg.select_option("#f7Cli", "CLI-003"); pg.select_option("#f7Loc", "28079"); pg.select_option("#f7Est", "facturado"); pg.wait_for_selector("#ch7:has-text('Estado = facturado')", timeout=10000)
            check("%s · MD + comercial + cliente + localidad + estado combinados ⇒ 1080,00 y las 5 condiciones declaradas" % nombre, "1080,00" in tp() and all(x in tp() for x in ("Comercial = VEN-01", "Cliente = CLI-003", "Localidad = 28079", "Estado = facturado")), tp())
            check("%s · el stock compartido NO cambia con comercial/cliente/canal/ubicación (68)" % nombre, V() == "68")
            pg.select_option("#f7Per", "dia"); pg.wait_for_selector("#ch7:has-text('sin datos para el filtro')", timeout=10000)
            check("%s · periodo «Día» + mismos filtros ⇒ sin datos (periodo combinado con ubicación/cliente/comercial)" % nombre, "no es cero" in tp()); pg.select_option("#f7Per", "anio")
            pg.select_option("#f7Chan", "web-propia"); pg.wait_for_selector("#f7Ccaa", timeout=10000); pg.wait_for_selector("#ch7:has-text('725,00')", timeout=10000)
            check("%s · Web propia: filtros reiniciados al cambiar de canal; sin selector de comercial (no hay datos) y dato desconocido DECLARADO" % nombre, pg.locator("#f7Ven").count() == 0 and "sin vendedor" in pg.locator("#adv7n").inner_text() and "Filtros:" not in tp(), pg.locator("#adv7n").inner_text())
            pg.select_option("#f7Ccaa", "CM"); pg.wait_for_selector("#ch7:has-text('Castilla-La Mancha')", timeout=10000)
            check("%s · Web propia + Castilla-La Mancha ⇒ 725,00 · 25 uds" % nombre, "725,00" in tp() and "unidades 25" in tp(), tp())
            pg.select_option("#f7Chan", "farmacias"); pg.wait_for_selector("#ch7:has-text('1000,00')", timeout=10000)
            check("%s · Farmacias (anual) ⇒ 1000,00 · 40 uds; el stock sigue en 68" % nombre, "unidades 40" in tp() and V() == "68", tp())
            pg.select_option("#f7Chan", "amazon"); pg.wait_for_selector("#f7Mk", timeout=10000); pg.click("#adv7 summary") if not pg.locator("#adv7").evaluate("e => e.open") else None
            pg.select_option("#f7Mk", "ES"); pg.wait_for_selector("#ch7:has-text('Marketplace = ES'), #ch7:has-text('sin datos')", timeout=10000)
            check("%s · Amazon por marketplace (ES): el panel aparece con el filtro declarado o «sin datos» (nunca 0 ficticio)" % nombre, pg.locator("#ch7").is_visible() and ("Marketplace = ES" in tp() or "no es cero" in tp()), tp())
            opts = pg.locator("#f7Prod option").evaluate_all("els => els.map(e => e.value)")
            if len(opts) > 1:
                pg.select_option("#f7Prod", opts[1]); pg.wait_for_timeout(800)
                check("%s · producto del catálogo SIN datos de inventario ⇒ «Sin datos» (no 0)" % nombre, V() == "Sin datos" and "no es 0" in pg.locator("#inv7").inner_text(), pg.locator("#inv7").inner_text())
            pg.click("#f7Reset"); pg.wait_for_timeout(600)
            check("%s · Restablecer vuelve a Amazon, sin filtros contextuales y con el total (68)" % nombre, pg.locator("#f7Chan").input_value() == "amazon" and V() == "68" and not pg.locator("#ch7").is_visible())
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
