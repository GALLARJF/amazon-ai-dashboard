"""AHT-PRO-013 · E2E en NAVEGADOR REAL (Chrome + Playwright): filtros División→Producto→Región→País→Periodo/rango, cabecera sin selector técnico, contexto de cuenta en Administración,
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
tmp = tempfile.mkdtemp(prefix="aht_e2e013_"); port = e2e_util.puerto(); p = None; px = None
PWR = "Recup-Sintetica-5hT!x"
def shot(pg, n):
    if SHOT and not os.environ.get("CI") and n in SHOT_OK: pg.screenshot(path=os.path.join(SHOT, n + ".png"))
def codigo(secret_b32, desde=0):
    return AUTH.totp(base64.b32decode(secret_b32), int(time.time()) // 30 + desde)
try:
    env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW,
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
        ctx = br.new_context(viewport={"width": 1280, "height": 900}); pg = ctx.new_page(); errores = []; pg.on("pageerror", lambda e: errores.append(str(e)))
        pg.goto(B + "/"); pg.fill("#u", "admin"); pg.fill("#p", CF.ADMIN_PW); pg.fill("#o", F.code("admin")); pg.click("#go"); pg.wait_for_selector("#sess .sessu", timeout=15000); pg.wait_for_selector("#kg7 .v7", timeout=15000)
        kp = lambda m: pg.locator("#kg7 [data-k='%s'] .v7" % m).inner_text()
        num = lambda t: float(re.sub(r"[^\d,\-]", "", t).replace(",", ".")) if re.search(r"\d", t) else None
        # ===== A. CABECERA =====
        check("A cabecera: SIN selector técnico de cuenta en el dashboard", pg.locator("header #acSel, #sess #acSel").count() == 0 and pg.locator("#acSel:visible").count() == 0)
        check("A cabecera: contexto activo inequívoco («Cuenta: …») y acceso a Benchmarking, Director IA, admin y Salir", pg.locator("#acCtx").inner_text().startswith("Cuenta:") and pg.locator("#sessAdmin").count() == 1 and pg.locator("#lgOut").count() == 1 and "Benchmarking" in pg.locator("body").inner_text() and "Director IA" in pg.locator("body").inner_text())
        # ===== B. FILTROS =====
        base_net = num(kp("neto")); base_uds = num(kp("uds"))
        check("B consolidado por defecto: producto «Todos», KPIs con datos", pg.locator("#f7Prod").input_value() == "all" and base_net and base_net > 0 and base_uds > 0, (base_net, base_uds))
        check("B etiquetas: División, Producto, Región, País, Periodo y Restablecer visibles", all(t in pg.locator("#f7bar, body").first.inner_text() for t in ("División", "Producto", "Región", "País", "Restablecer")))
        pg.select_option("#f7Line", "cosm"); pg.wait_for_timeout(200)
        opts = pg.locator("#f7Prod option").all_inner_texts()
        check("B división → el selector de producto solo ofrece productos de esa división (Todos + 3)", len(opts) == 4 and all(o == "Todos" or o.startswith("Cosmética") for o in opts), opts)
        neto_div = num(kp("neto")); check("B la división reduce el total (ponderado) respecto al consolidado", 0 < neto_div < base_net, (neto_div, base_net))
        check("B reparto exacto: ventas de Cosmética = 26 % del consolidado", abs(neto_div / base_net - 0.26) < 0.002, neto_div / base_net)
        pg.select_option("#f7Prod", "demo-cosm-1"); pg.wait_for_timeout(200); n1 = num(kp("neto"))
        check("B producto concreto: total menor que su división (peso 50 %)", abs(n1 / neto_div - 0.5) < 0.01, n1 / neto_div)
        suma = 0
        for i in (1, 2, 3):
            pg.select_option("#f7Prod", "demo-cosm-%d" % i); pg.wait_for_timeout(150); suma += num(kp("neto"))
        check("B los 3 productos suman la división (reparto sin pérdidas)", abs(suma - neto_div) < 0.05 * 3, (suma, neto_div))
        pg.select_option("#f7Line", "agri"); pg.wait_for_timeout(200)
        check("B cambiar de división REINICIA el producto (no queda un producto de otra división)", pg.locator("#f7Prod").input_value() == "all" and num(kp("neto")) > 0)
        pg.select_option("#f7Reg", "am"); pg.wait_for_timeout(200); cts = pg.locator("#f7Cty option").all_inner_texts()
        check("B región → países de la región (América: EE. UU. activo; Canadá y México marcados como futuros) y país reiniciado", "Estados Unidos" in cts and "España" not in cts and pg.locator("#f7Cty").input_value() == "all", cts)
        pg.select_option("#f7Cty", "US"); pg.wait_for_timeout(150); pg.select_option("#f7Reg", "eu"); pg.wait_for_timeout(150)
        check("B cambiar la región reinicia el país (filtro incompatible nunca queda aplicado)", pg.locator("#f7Cty").input_value() == "all")
        ctxt = pg.locator("#c7Ctx").inner_text()
        check("B el contexto mostrado nombra el ámbito (DEMO consolidado ficticio) y los filtros", "DEMO" in ctxt and "consolidado" in ctxt.lower() and "Agricultura" in ctxt, ctxt)
        # periodo y rango
        pg.select_option("#f7Per", "custom"); pg.wait_for_selector("#f7From", timeout=5000); pg.wait_for_timeout(200)
        check("B rango de fechas: desde/hasta/granularidad visibles con valores por defecto", pg.locator("#f7From").input_value() != "" and pg.locator("#f7To").input_value() != "" and pg.locator("#f7Gran").count() == 1)
        f1 = pg.locator("#f7From").input_value(); t1 = pg.locator("#f7To").input_value(); r30 = num(kp("neto"))
        pg.select_option("#f7Per", "mes"); pg.wait_for_timeout(200); rmes = num(kp("neto"))
        check("B rango de 30 días ≡ periodo «mes»", abs(r30 - rmes) < 0.5, (r30, rmes))
        pg.select_option("#f7Per", "custom"); pg.wait_for_timeout(200); pg.fill("#f7From", t1); pg.fill("#f7To", f1); pg.dispatch_event("#f7To", "change"); pg.wait_for_timeout(250)
        vac = pg.locator("#dn7w").inner_text(); check("B rango invertido → ESTADO VACÍO explícito (sin cifras inventadas)", "Sin datos" in vac and "Sin datos" in pg.locator("#kg7").inner_text(), vac)
        pg.click("#f7Reset"); pg.wait_for_timeout(300)
        check("B «Restablecer» devuelve consolidado, producto Todos, periodo mes y los KPIs base", pg.locator("#f7Line").input_value() == "all" and pg.locator("#f7Prod").input_value() == "all" and pg.locator("#f7Per").input_value() == "mes" and abs(num(kp("neto")) - base_net) < 0.01)
        # coherencia monetaria: bruto/neto = 1,21 en todo filtro
        pg.select_option("#f7Line", "phivital"); pg.select_option("#f7Reg", "eu"); pg.select_option("#f7Cty", "DE"); pg.wait_for_timeout(250)
        br_, ne_ = num(kp("bruto")), num(kp("neto")); check("B IVA: bruto/neto = 1,21 también con división+región+país", abs(br_ / ne_ - 1.21) < 0.002, (br_, ne_))
        check("B todo en EUR (sin otra divisa mezclada) y sin errores de JavaScript", "€" in kp("neto") and not errores, errores[:2])
        pg.click("#f7Reset")
        # ===== C. ADMINISTRACIÓN: selector de contexto =====
        pg.click("#sessAdmin"); pg.wait_for_selector("#usuariosRoot #acSel", timeout=15000)
        check("C el selector de contexto de cuenta vive en Administración (con etiqueta)", pg.locator("#usuariosRoot #acSel").is_visible() and pg.locator("#usuariosRoot").inner_text().count("Contexto de cuenta") >= 1)
        # ===== D. MÓVIL =====
        mc = br.new_context(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True); mp = mc.new_page(); mp.goto(B + "/"); mp.fill("#u", "admin"); mp.fill("#p", CF.ADMIN_PW); mp.fill("#o", F.code("admin")); mp.click("#go"); mp.wait_for_selector("#kg7 .v7", timeout=15000)
        ov = mp.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check("D móvil 390 px: sin desbordamiento horizontal con los filtros", ov <= 2, ov)
        check("D móvil: filtros y botón Restablecer accesibles", mp.locator("#f7Line").is_visible() and mp.locator("#f7Prod").is_visible() and mp.locator("#f7Reset").is_visible())
        mp.select_option("#f7Line", "tech"); mp.wait_for_timeout(200); check("D móvil: el filtro de división funciona", num(mp.locator("#kg7 [data-k='neto'] .v7").inner_text()) < base_net)
        mc.close()
        # ===== E. ALTA INTERRUMPIDA Y RECUPERACIÓN =====
        pg.fill("#rPw", CF.ADMIN_PW); pg.fill("#rOtp", F.code("admin")); pg.click("[data-a='reauth']"); pg.wait_for_selector("#aMsg:has-text('Reautenticado')", timeout=15000)
        pg.fill("#iUser", "rec_demo"); pg.select_option("#iRole", "viewer"); pg.click("[data-a='inv']"); pg.wait_for_selector("#lnk", timeout=15000)
        enlace = pg.locator("#lnk").inner_text().strip(); path = enlace.replace("https://demo.example.com", "")
        pg.click("[data-a='hide']"); pg.wait_for_selector("#lnk", state="detached", timeout=15000); pg.wait_for_timeout(1200)
        c2 = br.new_context(viewport={"width": 1280, "height": 900}); q = c2.new_page(); q.goto(B + path); q.wait_for_selector("#s1:not([hidden])", timeout=15000)
        check("E abre el enlace: paso 1, sin aviso de reanudación", q.locator("#resume").is_hidden())
        q.fill("#pw", PWR); q.fill("#pw2", PWR); q.click("#b1"); q.wait_for_selector("#s2:not([hidden])", timeout=15000)
        pg.wait_for_timeout(500); pg.click("#sessAdmin") if False else None
        q.close()   # abandono: se cierra la pestaña
        c3 = br.new_context(viewport={"width": 390, "height": 800}, is_mobile=True); qx = c3.new_page(); qx.goto(B + path); qx.wait_for_selector("#msg:not(:empty)", timeout=15000)
        check("E014 OTRO dispositivo con el mismo enlace NO retoma el alta: mensaje claro (reemisión) y sin paso 1", qx.locator("#s1").is_hidden() and "reemita" in qx.locator("#msg").inner_text(), qx.locator("#msg").inner_text()); c3.close()
        q2 = c2.new_page(); q2.set_viewport_size({"width": 390, "height": 800}); q2.goto(B + path); q2.wait_for_selector("#s1:not([hidden])", timeout=15000)   # MISMO dispositivo (misma credencial privada), viewport móvil
        check("E MISMO enlace + MISMO dispositivo tras abandonar/recargar: reanuda en el paso 1 con aviso de alta retomada", q2.locator("#resume").is_visible() and "rec_demo" in q2.locator("#who").inner_text())
        q2.fill("#pw", PWR); q2.fill("#pw2", PWR); q2.click("#b1"); q2.wait_for_selector("#s2:not([hidden])", timeout=15000); q2.locator("details summary").click(); sec = q2.locator("#man").inner_text().strip().replace(" ", "")
        ok = False
        for d in (0, 1, -1):
            q2.fill("#code", codigo(sec, d)); q2.click("#b2")
            try: q2.wait_for_selector("#s3:not([hidden])", timeout=4000); ok = True; break
            except Exception: pass
        check("E el alta retomada se completa con la semilla NUEVA y activa la cuenta", ok)
        q3 = br.new_context().new_page(); q3.goto(B + path); q3.wait_for_selector("#msg:not(:empty)", timeout=15000)
        check("E enlace ya activado: no se reutiliza y el mensaje lo explica; la credencial se borra del navegador", q2.evaluate("localStorage.getItem('aht_alta_res')") is None and "activada" in q3.locator("#msg").inner_text() and q3.locator("#s1").is_hidden(), q3.locator("#msg").inner_text())
        pg.reload(); pg.wait_for_selector("#sessAdmin", timeout=15000); pg.click("#sessAdmin"); pg.wait_for_selector("#usuariosRoot table", timeout=15000)
        check("E el panel muestra el estado «activada» de la invitación", "activada" in pg.locator("#usuariosRoot").inner_text())
        # ===== F. ROLES EN LA INTERFAZ (viewer con 2 cuentas, approver con 1) =====
        pg.fill("#iUser", "x") if False else None
        csrf = pg.evaluate("window.V03.V.csrf"); apiad = ctx.request
        def invitar(u, rol, cuentas):
            r = apiad.post(B + "/api/admin/invitar", data={"username": u, "role": rol, "accounts": cuentas}, headers={"X-CSRF-Token": csrf}); return r.json()["enlace"].split("#", 1)[1]
        def alta_http(tok, pw):
            rq_ = br.new_context().request; en = rq_.post(B + "/api/alta/canjear", data={"token": tok}).json()["enroll"]; sc = rq_.post(B + "/api/alta/contrasena", data={"enroll": en, "password": pw}).json()["clave_manual"]
            ok_ = False
            for d in (0, 1, -1, 2):
                if rq_.post(B + "/api/alta/confirmar", data={"enroll": en, "code": codigo(sc, d)}).ok: ok_ = True; break
            return ok_, sc
        usuarios = {"viewer_f": ("viewer", ["activcore-eu", "phivital-pendiente"], "Visor-Sintetica-4kL!x"), "approver_f": ("approver", ["activcore-eu"], "Aprob-Sintetica-9wE!x")}; secs = {}
        for u, (rol, cuentas, pw_) in usuarios.items():
            ok_, secs[u] = alta_http(invitar(u, rol, cuentas), pw_); check("F alta sintética de %s (%s)" % (u, rol), ok_)
        def entrar(u, vp):
            c = br.new_context(viewport=vp); q = c.new_page(); q.goto(B + "/"); q.fill("#u", u); q.fill("#p", usuarios[u][2])
            for ronda in range(2):  # el TOTP no se reutiliza en la misma ventana: si falla, se espera la siguiente
                for d in (1, 2, 3, 0, -1):
                    q.fill("#o", codigo(secs[u], d)); q.click("#go")
                    try: q.wait_for_selector("#kg7 .v7", timeout=6000); q.wait_for_selector("#acCtx, #acSel, #sessAdmin", timeout=8000); return c, q   # el dashboard puede pintarse antes que la cabecera de sesión
                    except Exception: q.wait_for_timeout(300)
                q.wait_for_timeout(31000)
            return c, q
        cv, qv = entrar("viewer_f", {"width": 1280, "height": 900})
        check("F viewer: ve el dashboard con filtros operativos y SIN botón de administración", qv.locator("#kg7 .v7").count() >= 4 and qv.locator("#sessAdmin").count() == 0 and qv.locator("#f7Line").is_enabled())
        qv.select_option("#f7Line", "home"); qv.wait_for_timeout(200); check("F viewer: el filtro cambia las cifras (solo lectura no impide filtrar)", num(qv.locator("#kg7 [data-k='neto'] .v7").inner_text()) < base_net)
        opts_acc = qv.locator("#acSel option").all_inner_texts() if qv.locator("#acSel").count() else []
        check("F viewer con 2 cuentas: selector ACOTADO y etiquetado («Cuenta autorizada») con solo sus cuentas", qv.locator("#acSel").count() == 1 and "Cuenta autorizada" in qv.locator("#sess").inner_text() and len(opts_acc) == 2, opts_acc)
        rr_ = qv.request.get(B + "/api/v13/catalogo?account=catalogo-aht"); check("F viewer: el catálogo de una cuenta que NO tiene → 403", rr_.status == 403)
        rr_ = qv.request.get(B + "/api/admin/usuarios"); check("F viewer: administración → 403 en el servidor", rr_.status in (401, 403))
        # 014: cambio rápido de cuenta (la respuesta lenta de una cuenta abandonada no pisa a la actual)
        opciones = qv.eval_on_selector_all("#acSel option", "o=>o.map(x=>x.value)"); actual = qv.evaluate("V03.V.account"); otra = next(o for o in opciones if o != actual)
        def lento(route):
            if "account=" + otra in route.request.url: qv.wait_for_timeout(1500)
            route.continue_()
        qv.route("**/api/v13/catalogo*", lento)
        qv.select_option("#acSel", otra); qv.select_option("#acSel", actual); qv.wait_for_timeout(2500)
        check("F014 cambio rápido de cuenta A→B→A: el catálogo y la cuenta activa son los de A (la respuesta tardía de B se descarta)", qv.evaluate("V03.V.account") == actual and qv.evaluate("(window.CAT13||{}).acct") == actual, (actual, otra, qv.evaluate("(window.CAT13||{}).acct")))
        qv.unroute("**/api/v13/catalogo*")
        cv.close()
        ca, qa = entrar("approver_f", {"width": 390, "height": 800})
        check("F approver (1 cuenta, móvil): chip de contexto sin selector y sin botón admin", qa.locator("#acSel").count() == 0 and qa.locator("#acCtx").count() == 1 and qa.locator("#sessAdmin").count() == 0)
        # ===== G. BLOQUEO VISUAL LOCAL ante pérdida persistente de validación (sin afirmar cierre remoto) =====
        st0 = qa.evaluate("window.SESSION13.estado()"); check("G estado inicial: sin fallos ni bloqueo", st0["fallos"] == 0 and not st0["bloqueado"])
        ca.set_offline(True)
        for i in range(2): qa.evaluate("window.SESSION13.comprobar()")
        st1 = qa.evaluate("window.SESSION13.estado()"); check("G 2 fallos de red NO bloquean (no se concluye nada por un fallo puntual)", st1["fallos"] == 2 and not st1["bloqueado"] and qa.locator("#kg7 .v7").first.is_visible())
        qa.evaluate("window.SESSION13.comprobar()"); qa.wait_for_selector("#lockLocal", timeout=5000)
        txt = qa.locator("#lockLocal").inner_text()
        check("G tras 3 fallos consecutivos: bloqueo VISUAL local que cubre la pantalla", qa.locator("#lockLocal").is_visible() and qa.evaluate("(()=>{const r=document.getElementById('lockLocal').getBoundingClientRect();return r.width>=innerWidth-1&&r.height>=innerHeight-1})()"))
        check("G el aviso NO afirma que la sesión se haya cerrado en el servidor (lo desmiente) y ofrece reintentar", "no cierra tu sesión en el servidor" in txt.lower() and "reintentar" in txt.lower() and "sesión cerrada" not in txt.lower(), txt)
        ca.set_offline(False); qa.click("#lockRetry"); qa.wait_for_selector("#lockLocal", state="detached", timeout=8000)
        check("G al volver la conexión con sesión válida el bloqueo se retira y la sesión sigue activa", qa.locator("#kg7 .v7").first.is_visible() and qa.evaluate("window.SESSION13.estado()")["fallos"] == 0)
        # sesión realmente caducada en el servidor + bloqueo: al recuperar → acceso
        ca.set_offline(True)
        for i in range(3): qa.evaluate("window.SESSION13.comprobar()")
        qa.wait_for_selector("#lockLocal", timeout=5000); ca.set_offline(False)
        ca.clear_cookies(); qa.click("#lockRetry"); qa.wait_for_selector("#lg", timeout=10000)
        check("G con la sesión caducada/ausente al recuperar la red: pantalla de acceso (no datos)", qa.locator("#lg").is_visible() and qa.locator("#kg7").count() == 0)
        ca.close()
        check("E sin errores de JavaScript en toda la sesión", not errores, errores[:2])
        br.close()
finally:
    if px: px.shutdown()
    if p:
        p.terminate()
        try: p.wait(timeout=10)
        except Exception: p.kill()
    import shutil; shutil.rmtree(tmp, ignore_errors=True)
n = sum(R); print("%d/%d comprobaciones OK" % (n, len(R))); sys.exit(0 if n == len(R) else 1)
