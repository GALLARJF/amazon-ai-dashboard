"""AHT-PRO-020 · E2E de la tarjeta con inventario PERSISTENTE (frescura/estado de fuente, alertas, filtros, ingesta posterior visible). Base: AHT-PRO-019 · E2E de la tarjeta «Unidades en inventario» (escritorio y móvil). Derivado del arnés de dash_e2e_013 (mismo servidor sintético STAGING). AHT-PRO-013 · E2E en NAVEGADOR REAL (Chrome + Playwright): filtros División→Producto→Región→País→Periodo/rango, cabecera sin selector técnico, contexto de cuenta en Administración,
estado vacío, reinicio coherente, móvil y recuperación de un alta interrumpida (recarga, reanudación con el mismo enlace, reemisión). Servidor real (STAGING+ONBOARDING, BD temporal) tras proxy local.
Todo sintético; sin red externa; sin invitaciones reales."""
import base64, os, re, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF, e2e_util
from backend import auth_policy as AUTH
from backend import persist020 as P, ingesta020 as G, escenario020 as S
from playwright.sync_api import sync_playwright
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass
R = []; SHOT = os.environ.get("E2E_SHOTS")
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra)[:300] if extra and not c else ""), flush=True)
KEY = "v1:" + base64.b64encode(bytes(range(32))).decode(); F = CF.Factors("admin")
CHROME = next((c for c in (os.environ.get("CHROME_BIN"), "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium") if c and os.path.exists(c)), None)
tmp = tempfile.mkdtemp(prefix="aht_e2e020_"); port = e2e_util.puerto(); p = None; px = None
PWR = "Recup-Sintetica-5hT!x"
def shot(pg, n):
    if SHOT and not os.environ.get("CI") and n in SHOT_OK: pg.screenshot(path=os.path.join(SHOT, n + ".png"))
def codigo(secret_b32, desde=0):
    return AUTH.totp(base64.b32decode(secret_b32), int(time.time()) // 30 + desde)
try:
    CTA = "phivital-pendiente"; dbp = os.path.join(tmp, "inv.db"); P.migrar(dbp); ldb = P.LedgerDB(dbp)
    for it, (k, pr) in S.params_catalogo().items(): ldb.alta_item(CTA, it, k, pr, "admin")
    ing = G.Ingestor(ldb, permitida=True); S.cargar(ldb, ing, cuenta=CTA)
    env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_CANALES_MOCK="1", AMAZON_PRO_INVENTARIO_PERSISTENTE="1", AMAZON_PRO_INVENTARIO_DB=dbp,
               AMAZON_PRO_INVENTARIO_CORTE="2026-12-28T23:59", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW, AMAZON_PRO_NO_WORKER="1",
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
    n_extra = [0]
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        for nombre, vp in (("escritorio", {"width": 1280, "height": 900}), ("móvil", {"width": 390, "height": 800})):
            ctx = br.new_context(viewport=vp); pg = ctx.new_page(); errores = []; pg.on("pageerror", lambda e: errores.append(str(e)))
            pg.goto(B + "/"); pg.fill("#u", "admin"); pg.fill("#p", CF.ADMIN_PW); pg.fill("#o", F.code("admin")); pg.click("#go"); pg.wait_for_selector("#sess .sessu", timeout=15000); pg.wait_for_selector("#kg7 .v7", timeout=15000)
            pg.wait_for_function("window.CANAL18 && window.CANAL18.ok", timeout=15000)
            pg.wait_for_selector("#inv7f", timeout=20000); V = lambda: pg.locator("#inv7v").inner_text().strip(); t = pg.locator("#inv7").inner_text()
            base = int(V().replace(".", "")) if V() != "Sin datos" else None
            check("%s · tarjeta única leída del ledger PERSISTENTE (268 disponibles) con corte y SIMULACIÓN" % nombre, pg.locator("#inv7").count() == 1 and base in (268, 278) and "Corte: 2026-12-28 23:59" in t and "SIMULACIÓN" in t and "En tránsito 50" in t, t)
            check("%s · frescura y estado de fuente visibles (al día, último movimiento, conflictos) y fuentes NO conectadas explícitas" % nombre, "estado al día" in t and "actualizada hace" in t and "conflictos abiertos 0" in t and "no conectadas: crm-real, spapi-inventario-fba" in t, t)
            check("%s · los 6 KPI aprobados intactos, sin bloque «Distribución del inventario»" % nombre, pg.locator("#kg7 > article.k7").count() == 6 and "Distribución del inventario" not in pg.inner_text("body"))
            pg.wait_for_selector("#n7 .inv-al", timeout=15000); al = pg.locator("#n7 .inv-al")
            check("%s · alerta dentro de «Notificaciones del Director IA» (sin panel duplicado), sin acciones automáticas" % nombre, al.count() >= 1 and pg.get_by_text("Notificaciones del Director IA").count() == 1 and al.first.get_attribute("data-sku") == "SKU-ACT" and "sin pedidos automáticos" in al.first.inner_text(), al.first.inner_text())
            pg.select_option("#f7Per", "anio"); pg.select_option("#f7Chan", "farmacias"); pg.wait_for_selector("#ch7:has-text('CRM'):has-text('1000,00'):has-text('unidades 40')", timeout=15000); pg.wait_for_selector("#inv7v:not(:has-text('Sin datos'))", timeout=15000); pg.wait_for_timeout(600); pg.wait_for_selector("#ch7:not(:has-text('consultando')):has-text('1000,00'):has-text('unidades 40')", timeout=15000)
            check("%s · filtros sobre el CRM persistido: farmacias ⇒ ventas 1000,00 · 40 uds, stock compartido sin cambios" % nombre, "1000,00" in pg.locator("#ch7").inner_text() and "unidades 40" in pg.locator("#ch7").inner_text() and V() == str(base), (pg.locator("#ch7").inner_text()[:200], V(), base))
            if nombre == "escritorio":   # NUEVA ingesta (proceso aparte, autorizado) ⇒ el servidor la ve al recargar: +10 uds recibidas
                ldb2 = P.LedgerDB(dbp); r = ldb2.append({"schema_version": "1", "event_id": "E-NUEVO-1", "kind": "receipt", "item": "SKU-ACT", "lot": "L2", "location": "ALM-GU", "qty": 10, "ts": "2026-12-28", "account": CTA, "origin_ref": "OF-002"}, source="almacen-mock", origen="OF-002")
                pg.reload(); pg.wait_for_selector("#inv7f", timeout=20000); pg.wait_for_function("document.querySelector('#inv7v').innerText.trim() === '278'", timeout=15000)
                check("escritorio · una ingesta posterior (OF-002, +10) aparece al recargar sin reiniciar el servidor: 278", r == "nuevo" and V() == "278")
            check("%s · sin errores de JavaScript" % nombre, not errores, errores)
            ctx.close()
        br.close()
    s_, _ = (lambda c: (c.request("GET", "/api/v20/fuentes?account=" + CTA, headers={"Host": "demo.example.com", "X-Forwarded-Proto": "https"}), c.getresponse().status))(http.client.HTTPConnection("127.0.0.1", port, timeout=5))
    check("endpoint de fuentes sin sesión ⇒ 401/403", _ in (401, 403))
finally:
    if px: px.shutdown()
    if p:
        p.terminate()
        try: p.wait(timeout=10)
        except Exception: p.kill()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
