"""AHT-PRO-ONBOARDING-011 · E2E en NAVEGADOR REAL (Chrome + Playwright, clics y escritura reales): bloqueo prelogin, botón de administrador, panel de usuarios con reautenticación,
alta de viewer y approver sintéticos, QR y activación con TOTP, entrada de los invitados, logout y atrás. Servidor real de la app (STAGING+ONBOARDING, BD temporal) tras un proxy local
que solo añade X-Forwarded-Proto/Host (lo que haría Render). Todo sintético; sin red externa; sin invitaciones reales; los enlaces solo se manejan en memoria."""
import base64, os, re, shutil, sqlite3, subprocess, sys, tempfile, time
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
tmp = tempfile.mkdtemp(prefix="aht_e2e011_"); port = e2e_util.puerto(); p = None; px = None
PW = {"visor_demo": "Visor-Sintetica-3mN!x", "aprobador_demo": "Aprob-Sintetica-6pQ!x"}; sec = {}; enlaces = {}
SHOT_OK = {"01_prelogin", "02_dashboard", "03_panel_usuarios"}   # lista cerrada: nada con QR, claves, enlaces ni tokens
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
        # ===== A. PRELOGIN en navegador real =====
        ctx = br.new_context(viewport={"width": 1280, "height": 900}); pg = ctx.new_page(); errores = []; pg.on("pageerror", lambda e: errores.append(str(e)))
        pg.goto(B + "/"); shot(pg, "01_prelogin")
        check("A prelogin: solo la pantalla de acceso (formulario visible)", pg.locator("#lg").is_visible() and pg.title().startswith("AHT PRO"))
        check("A prelogin: NO hay navegación, dashboard, gráficos ni botón de administrador en el DOM", pg.locator("#nav6, #tabs, #sess, #sessAdmin, canvas, [data-tab]").count() == 0)
        txt = pg.locator("body").inner_text(); check("A prelogin: la página visible no contiene cifras ni secciones de la aplicación", not re.search(r"Dashboard|Benchmarking|Lanzamientos|Director IA|Administración", txt))
        r = pg.request.get(B + "/js/data.js"); check("A prelogin: /js/data.js (datos de demostración) → 401 en el navegador", r.status == 401)
        r = pg.request.get(B + "/api/accounts"); check("A prelogin: API → 401", r.status == 401)
        pg.fill("#u", "admin"); pg.fill("#p", "contraseña-incorrecta-123"); pg.fill("#o", "000000"); pg.click("#go"); pg.wait_for_selector("#err:not(:empty)")
        check("A login erróneo: mensaje de error y sigue en acceso", pg.locator("#err").inner_text() != "" and pg.locator("#lg").is_visible())
        # ===== B. LOGIN y BOTÓN de administrador =====
        pg.fill("#u", "admin"); pg.fill("#p", CF.ADMIN_PW); pg.fill("#o", F.code("admin")); pg.click("#go"); pg.wait_for_selector("#sess .sessu", timeout=15000)
        shot(pg, "02_dashboard")
        check("B tras entrar: la aplicación (cabecera con sesión) está disponible", pg.locator("#sess .sessu").is_visible() and pg.locator("#nav6").count() == 1)
        btn = pg.locator("#sessAdmin"); check("B el distintivo «admin · admin» ahora es un BOTÓN accesible (role button, nombre accesible)", btn.count() == 1 and btn.evaluate("e=>e.tagName") == "BUTTON" and "Administración" in (btn.get_attribute("aria-label") or ""))
        check("B el panel de usuarios NO está visible antes de pulsar", not pg.locator("#usuariosRoot").is_visible())
        btn.click(); pg.wait_for_selector("#usuariosRoot [data-a='reauth']", timeout=15000); shot(pg, "03_panel_usuarios")
        check("B CLIC REAL sobre el botón abre Administración → Usuarios (panel visible)", pg.locator("#usuariosRoot").is_visible() and "Invitar a un usuario" in pg.locator("#usuariosRoot").inner_text())
        check("B el panel lista al administrador y los perfiles viewer/analyst/approver", "admin" in pg.locator("#usuariosRoot table").first.inner_text() and {o for o in pg.locator("#iRole option").all_inner_texts()} >= {"viewer", "approver"}, pg.locator("#iRole option").all_inner_texts())
        # ===== C. REAUTENTICACIÓN exigida para invitar =====
        pg.fill("#iUser", "visor_demo"); pg.select_option("#iRole", "viewer"); pg.click("[data-a='inv']"); pg.wait_for_selector("#aMsg:has-text('Reautent')", timeout=15000)
        check("C invitar SIN reautenticación → bloqueado, sin enlace", "Reautentícate" in pg.locator("#aMsg").inner_text() and pg.locator("#lnk").count() == 0, pg.locator("#aMsg").inner_text())
        pg.fill("#rPw", CF.ADMIN_PW); pg.fill("#rOtp", F.code("admin")); pg.click("[data-a='reauth']"); pg.wait_for_selector("#aMsg:has-text('Reautenticado')", timeout=15000)
        check("C reautenticación con contraseña + TOTP nuevo", True)
        for u, rol in (("visor_demo", "viewer"), ("aprobador_demo", "approver")):
            pg.fill("#iUser", u); pg.select_option("#iRole", rol); pg.click("[data-a='inv']"); pg.wait_for_selector("#lnk", timeout=15000)
            enlaces[u] = pg.locator("#lnk").inner_text().strip()
            check("C invitación %s (%s): enlace de un solo uso mostrado UNA vez en pantalla" % (u, rol), re.search(r"/alta#.{20,}", enlaces[u]) is not None)
            pg.click("[data-a='hide']"); pg.wait_for_selector("#lnk", state="detached", timeout=15000); pg.wait_for_timeout(1200)
        tbl = pg.locator("#usuariosRoot").inner_text(); check("C el panel lista las invitaciones pendientes de ambos perfiles", "visor_demo" in tbl and "aprobador_demo" in tbl and "pendiente" in tbl)
        check("C el enlace ya no queda visible tras ocultarlo ni en el almacenamiento del navegador", pg.locator("#lnk").count() == 0 and pg.evaluate("JSON.stringify([localStorage, sessionStorage])").find(enlaces["visor_demo"].split("#")[-1][:12]) < 0 and pg.evaluate("localStorage.length") == 0)
        # ===== D. ALTA individual de cada invitado en contexto aislado: QR, TOTP, activación =====
        for u, rol in (("visor_demo", "viewer"), ("aprobador_demo", "approver")):
            c2 = br.new_context(viewport={"width": 1280, "height": 900}, is_mobile=False); q = c2.new_page()
            q.goto(B + enlaces[u].replace("https://demo.example.com", "").replace(B, "")); q.wait_for_selector("#s1:not([hidden])", timeout=15000)
            check("D %s: /alta muestra el paso 1 (contraseña) para su invitación" % u, u in q.locator("#who").inner_text())
            q.fill("#pw", "corta"); q.fill("#pw2", "corta"); q.click("#b1"); q.wait_for_selector("#msg:not(:empty)", timeout=15000); check("D %s: contraseña débil rechazada en pantalla" % u, q.locator("#s1").is_visible())
            q.fill("#pw", PW[u]); q.fill("#pw2", PW[u]); q.click("#b1"); q.wait_for_selector("#s2:not([hidden])", timeout=15000)
            check("D %s: QR visible (SVG local), clave manual, botón «Abrir en mi app» y enlaces oficiales" % u, q.locator("#qr svg").count() == 1 and q.locator("#qr svg").is_visible() and q.locator("#openapp").get_attribute("href").startswith("otpauth://totp/") and "play.google.com" in q.content() and "apps.apple.com" in q.content())
            q.locator("details summary").click(); sec[u] = q.locator("#man").inner_text().strip().replace(" ", ""); check("D %s: clave manual disponible" % u, len(sec[u]) >= 16)
            q.fill("#code", "000000"); q.click("#b2"); q.wait_for_selector("#msg:not(:empty)", timeout=15000); check("D %s: código TOTP incorrecto no activa" % u, q.locator("#s3").is_hidden())
            ok = False
            for d in (0, 1, -1):
                q.fill("#code", codigo(sec[u], d)); q.click("#b2"); 
                try: q.wait_for_selector("#s3:not([hidden])", timeout=4000); ok = True; break
                except Exception: pass
            check("D %s: código correcto → cuenta activada" % u, ok)
            q.goto(B + enlaces[u].replace("https://demo.example.com", "").replace(B, "")); q.wait_for_timeout(1500)
            check("D %s: reabrir el mismo enlace NO permite repetir el alta" % u, q.locator("#s1").is_hidden() and q.locator("#s2").is_hidden())
            # entrar como invitado
            q.goto(B + "/"); q.fill("#u", u); q.fill("#p", PW[u]); q.fill("#o", "000000"); q.click("#go"); q.wait_for_selector("#err:not(:empty)"); check("D %s: sin TOTP válido no entra (MFA obligatorio)" % u, q.locator("#lg").is_visible())
            entro = False
            for d in (1, 2, 0, -1):
                q.fill("#u", u); q.fill("#p", PW[u]); q.fill("#o", codigo(sec[u], d)); q.click("#go")
                try: q.wait_for_selector("#sess .sessu", timeout=5000); entro = True; break
                except Exception: pass
            check("D %s entra con contraseña + TOTP" % u, entro)
            if entro:
                check("D %s: sin botón de administrador (solo etiqueta de perfil %s)" % (u, rol), q.locator("#sessAdmin").count() == 0 and rol in q.locator("#sess .sessu").inner_text())
                st = q.evaluate("fetch('/api/admin/usuarios',{credentials:'same-origin'}).then(r=>r.status)"); check("D %s: /api/admin/usuarios → 403 aunque se llame a mano" % u, st in (401, 403), st)
                q.evaluate("window.NAV6 && window.NAV6.go('adm',1)"); q.wait_for_timeout(1500); check("D %s: forzar la vista de usuarios no muestra el panel de administración" % u, "Invitar a un usuario" not in q.locator("#usuariosRoot").inner_text())
                q.locator("#lgOut").click(); q.wait_for_selector("#lg", timeout=15000); check("D %s: «Salir» vuelve a la pantalla de acceso" % u, q.locator("#nav6").count() == 0)
                q.go_back(); q.wait_for_timeout(1500); check("D %s: botón ATRÁS tras salir no muestra la aplicación" % u, q.locator("#nav6").count() == 0 and q.locator("#sess").count() == 0)
                q.go_forward(); q.wait_for_timeout(1500); check("D %s: ADELANTE vuelve a la pantalla de acceso (nunca a la app en caché)" % u, q.locator("#lg").count() == 1 and q.locator("#nav6").count() == 0)
            c2.close()
        # ===== E. admin: el panel refleja los nuevos usuarios y salir bloquea =====
        pg.reload(); pg.wait_for_selector("#sessAdmin"); pg.locator("#sessAdmin").click(); pg.wait_for_selector("#usuariosRoot table"); t = pg.locator("#usuariosRoot").inner_text()
        check("E el panel muestra los usuarios activados con MFA (viewer y approver)", "visor_demo" in t and "aprobador_demo" in t and "viewer" in t and "approver" in t)
        pg.locator("#lgOut").click(); pg.wait_for_selector("#lg", timeout=15000); check("E administrador: Salir → pantalla de acceso", pg.locator("#sessAdmin").count() == 0)
        pg.go_back(); pg.wait_for_timeout(1500); check("E administrador: ATRÁS tras salir no muestra la aplicación", pg.locator("#nav6").count() == 0 and pg.locator("#sess").count() == 0)
        pg.go_forward(); pg.wait_for_timeout(1500); check("E administrador: ADELANTE → pantalla de acceso, nunca la app en caché", pg.locator("#lg").count() == 1 and pg.locator("#nav6").count() == 0)
        # ===== F. CASOS LÍMITE (ONBOARDING-012): logout con fallo y sesión caducada con la pantalla abierta =====
        def entrar_admin(page):
            page.goto(B + "/"); page.fill("#u", "admin"); page.fill("#p", CF.ADMIN_PW); page.fill("#o", F.code("admin")); page.click("#go"); page.wait_for_selector("#sess .sessu", timeout=15000)
        for etiqueta, accion in (("red caída (abort)", lambda r: r.abort()), ("HTTP 500", lambda r: r.fulfill(status=500, body="{}", content_type="application/json")), ("HTTP 403", lambda r: r.fulfill(status=403, body="{}", content_type="application/json"))):
            cf = br.new_context(viewport={"width": 1280, "height": 900}); pf = cf.new_page(); entrar_admin(pf)
            pf.route("**/api/logout", lambda route, request, a=accion: a(route)); pf.locator("#lgOut").click(); pf.wait_for_selector("#lgErr", timeout=15000)
            check("F logout con fallo (%s): se AVISA y NO se redirige; la aplicación sigue visible" % etiqueta, pf.locator("#lgErr").inner_text().startswith("No se pudo cerrar") and pf.locator("#nav6").count() == 1 and pf.locator("#lg").count() == 0)
            estado = pf.evaluate("fetch('/api/me',{credentials:'same-origin'}).then(r=>r.json()).then(j=>j.user)")
            check("F logout con fallo (%s): la sesión del servidor SIGUE válida (el aviso es veraz)" % etiqueta, estado == "admin", estado)
            pf.unroute("**/api/logout"); pf.locator("#lgOut").click(); pf.wait_for_selector("#lg", timeout=15000)
            check("F logout con fallo (%s): reintentar con éxito → pantalla de acceso y sesión cerrada" % etiqueta, pf.evaluate("fetch('/api/me',{credentials:'same-origin'}).then(r=>r.json()).then(j=>j.user)") is None)
            cf.close()
        def caducar():
            db = sqlite3.connect(tmp + "/d/a.db"); db.execute("UPDATE sessions SET expires=?", (time.time() - 10,)); db.commit(); db.close()
        for etiqueta, disparo in (("al volver a la pestaña (visibilitychange)", lambda pg_: pg_.evaluate("document.dispatchEvent(new Event('visibilitychange'))")), ("por el temporizador (60 s, reloj simulado)", None)):
            ci = br.new_context(viewport={"width": 1280, "height": 900}); pi = ci.new_page()
            if disparo is None: pi.clock.install()
            entrar_admin(pi); pi.locator("#sessAdmin").click(); pi.wait_for_selector("#usuariosRoot table", timeout=15000)
            llamadas = []; pi.on("request", lambda rq_: llamadas.append(rq_.url) if "/api/" in rq_.url else None)
            caducar()
            if disparo: disparo(pi)
            else: pi.clock.run_for(61000)
            pi.wait_for_selector("#lg", timeout=15000)
            check("F sesión caducada con la pantalla abierta y SIN acciones del usuario (%s) → pantalla de acceso" % etiqueta, pi.locator("#nav6").count() == 0 and pi.locator("#sess").count() == 0 and pi.locator("#usuariosRoot").count() == 0)
            check("F tras caducar: scripts y API con esa cookie → 401", pi.request.get(B + "/js/data.js").status == 401 and pi.request.get(B + "/api/admin/usuarios").status == 401)
            ci.close()
        # sin red NO se expulsa (no concluyente): el vigilante no cierra la pantalla por un fallo de conexión
        cn = br.new_context(viewport={"width": 1280, "height": 900}); pn = cn.new_page(); entrar_admin(pn); pn.route("**/api/me", lambda r: r.abort())
        pn.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); pn.wait_for_timeout(1500); check("F fallo de red en la comprobación: no expulsa ni rompe la sesión visible", pn.locator("#nav6").count() == 1 and pn.locator("#lg").count() == 0); cn.close()
        check("sin excepciones JavaScript en la pantalla de acceso/administrador", not errores, errores[:3])
        br.close()
finally:
    if p and p.poll() is None:
        p.terminate()
        try: out = p.communicate(timeout=15)[0]
        except subprocess.TimeoutExpired: p.kill(); out = p.communicate()[0]
        check("el log del servidor no contiene contraseñas, claves TOTP ni enlaces de invitación", all(x not in (out or "") for x in (CF.ADMIN_PW, KEY, *PW.values(), *sec.values())) and all(e.split("#")[-1] not in (out or "") for e in enlaces.values()))
    shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if R and all(R) else 1)
