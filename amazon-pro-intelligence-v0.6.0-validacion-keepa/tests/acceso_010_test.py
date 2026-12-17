"""AHT-PRO-ONBOARDING-010 · pantalla de acceso exclusiva + alta individual por invitación. Servidor REAL (server.py) en subproceso, STAGING+ONBOARDING, BD temporal, todo sintético.
Prueba EN EL SERVIDOR (no solo en la interfaz): sin sesión (o con cookie inválida, cerrada o caducada) solo se sirve la pantalla de acceso; ni dashboard, ni navegación, ni scripts con datos de demostración, ni API.
Assets públicos legítimos: iconos, manifest, styles, acceso.js, alta.js. Con sesión: la aplicación. Alta: invitación de un solo uso, caducidad, reutilización, MFA obligatorio, roles VIEWER y APPROVER."""
import base64, http.client, json, os, shutil, socket, sqlite3, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
from backend import auth_policy as AUTH
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8")
    except Exception: pass
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra)[:300] if extra and not c else ""), flush=True)
KEY = "v1:" + base64.b64encode(bytes(range(32))).decode(); FACT = CF.Factors("admin")
def libre_puerto():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def rq(port, m, path, body=None, ck=None, cs=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15); h = {"Host": "demo.example.com", "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if cs: h["X-CSRF-Token"] = cs
    try: c.request(m, path, None if m in ("GET", "HEAD") else json.dumps(body or {}), h); r = c.getresponse(); return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally: c.close()
def login(port, u, pw, otp):
    s, h, b = rq(port, "POST", "/api/login", {"username": u, "password": pw, "otp": otp}); j = json.loads(b or b"{}")
    return s, (h.get("set-cookie", "").split(";", 1)[0] if s == 200 else None), j.get("csrf")
def code(sec, t=None): return AUTH.totp(base64.b32decode(sec), int(t or time.time()) // 30)
tmp = tempfile.mkdtemp(prefix="aht_acc010_"); p = None; tok = {}; sec = {}
try:
    port = libre_puerto(); env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW,
               AMAZON_PRO_DB=tmp + "/d/amazon_pro.db", AMAZON_PRO_BACKUP_DIR=tmp + "/d/backups", AMAZON_PRO_PORT=str(port), PORT=str(port), **FACT.env())
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    up = False
    for _ in range(60):
        if p.poll() is not None: break
        try:
            if rq(port, "GET", "/healthz")[0] == 200: up = True; break
        except OSError: pass
        time.sleep(0.5)
    check("servidor real arranca (STAGING+ONBOARDING)", up, "" if up else (p.poll(), (p.communicate(timeout=5)[0] or "")[-300:]))
    if not up: raise SystemExit(1)
    # ===== 1. SIN SESIÓN: solo pantalla de acceso =====
    APP_MARCAS = (b"dash7", b"chSales", b'data-tab=', b"Coworkers Amazon", b"DEMO", b"kpis", b"Director Amazon", b"js/data.js", b"js/app.js")
    for etiqueta, ck in (("sin cookie", None), ("cookie inválida", "amazon_pro_session=" + "a" * 43), ("cookie basura", "amazon_pro_session=%00;;x")):
        for ruta in ("/", "/index.html"):
            s, h, b = rq(port, "GET", ruta, ck=ck)
            check("1 %s GET %s → 200 con SOLO la pantalla de acceso" % (etiqueta, ruta), s == 200 and b"AHT PRO" in b and b'id="lg"' in b and not any(m in b for m in APP_MARCAS), (s, [m for m in APP_MARCAS if m in b]))
            check("1 %s GET %s → sin caché (no-store)" % (etiqueta, ruta), "no-store" in h.get("cache-control", ""))
    s, h, b = rq(port, "GET", "/"); check("1 la pantalla de acceso lleva la etiqueta STAGING sintético", b"envBanner" in b and "STAGING" in b.decode())
    s, h, b = rq(port, "HEAD", "/"); check("1 HEAD / sin sesión no filtra la aplicación", s == 200 and len(b) == 0)
    js_app = sorted(f for f in os.listdir(os.path.join(ROOT, "js")) if f.endswith(".js") and f not in ("acceso.js", "alta.js"))
    malos = [f for f in js_app if rq(port, "GET", "/js/" + f)[0] != 401]
    check("1 los %d scripts de la aplicación (datos de demostración) → 401 sin sesión" % len(js_app), not malos, malos)
    for f in ("acceso.js", "alta.js"):
        s, h, b = rq(port, "GET", "/js/" + f); check("1 asset público legítimo /js/%s → 200 (formulario, sin datos)" % f, s == 200 and b"DEMO" not in b and b"chSales" not in b)
    for ruta in ("/styles.css", "/icons/icon-192.png", "/icons/favicon-32.png", "/manifest.webmanifest", "/favicon.ico", "/alta", "/healthz"):
        s, h, b = rq(port, "GET", ruta); check("1 público legítimo %s → 200" % ruta, s == 200, s)
    s, h, b = rq(port, "GET", "/styles7.css"); check("1 styles7.css (maquetación, sin datos) → 200 o 404, nunca datos", s in (200, 404) and b"chSales" not in b)
    rutas_api = ["/api/me", "/api/status", "/api/accounts", "/api/ai/status", "/api/catalog", "/api/news", "/api/records?account=activcore-eu&kind=dossier", "/api/coworkers/status?account=activcore-eu", "/api/audit",
                 "/api/v07/respaldo", "/api/admin/usuarios", "/api/admin/invitaciones", "/api/admin/auditoria", "/api/v06/ai/calls", "/api/keepa/status", "/api/bench7/x", "/api/k4/x", "/api/v08/x", "/api/amazon/ops", "/api/nada"]
    fugas = []
    for r_ in rutas_api:
        s, h, b = rq(port, "GET", r_)
        if r_ == "/api/me":
            if s == 200 and json.loads(b).get("user") is None: continue
        if s not in (401, 403, 404) or b"cuenta-anterior" in b or b"activcore-eu" in b: fugas.append((r_, s))
    check("1 %d rutas API sin sesión → 401/403/404 sin datos (/api/me: usuario nulo)" % len(rutas_api), not fugas, fugas)
    fugas = [(r_, rq(port, "POST", r_, {})[0]) for r_ in ("/api/records", "/api/ai/director", "/api/logout", "/api/admin/invitar", "/api/admin/reauth", "/api/me/password", "/api/coworkers/run", "/api/restore")]
    check("1 POST sin sesión → 401/403/404", all(s in (401, 403, 404) for _, s in fugas), fugas)
    # ===== 2. CON SESIÓN: la aplicación =====
    s, ck, cs = login(port, "admin", CF.ADMIN_PW, FACT.code("admin")); check("2 login admin (contraseña + TOTP)", s == 200 and ck, s)
    s, h, b = rq(port, "GET", "/", ck=ck); check("2 con sesión: / sirve la aplicación (dashboard + navegación)", s == 200 and b'data-tab=' in b and b"dash7" in b and b'id="lg"' not in b)
    s, h, b = rq(port, "GET", "/js/app.js", ck=ck); check("2 con sesión: scripts de la aplicación → 200", s == 200 and len(b) > 500)
    s, h, b = rq(port, "GET", "/api/me", ck=ck); check("2 /api/me con sesión", s == 200 and json.loads(b).get("user") == "admin")
    # ===== 3. LOGOUT y SESIÓN CADUCADA: la cookie antigua deja de valer en el servidor =====
    s, h, b = rq(port, "POST", "/api/logout", {}, ck, cs); check("3 logout", s == 200)
    s, h, b = rq(port, "GET", "/", ck=ck); check("3 tras logout, la cookie antigua → pantalla de acceso", s == 200 and b'id="lg"' in b and b"dash7" not in b)
    check("3 tras logout: script y API con la cookie antigua → 401", rq(port, "GET", "/js/data.js", ck=ck)[0] == 401 and rq(port, "GET", "/api/accounts", ck=ck)[0] == 401)
    s, ck2, cs2 = login(port, "admin", CF.ADMIN_PW, FACT.code("admin"))
    db = sqlite3.connect(tmp + "/d/amazon_pro.db"); db.execute("UPDATE sessions SET expires=?", (time.time() - 10,)); db.commit(); db.close()
    s, h, b = rq(port, "GET", "/", ck=ck2); check("3 sesión CADUCADA (expires en el pasado) → pantalla de acceso", s == 200 and b'id="lg"' in b and b"dash7" not in b)
    check("3 sesión caducada: scripts y API → 401", rq(port, "GET", "/js/v03.js", ck=ck2)[0] == 401 and rq(port, "GET", "/api/records?account=activcore-eu&kind=dossier", ck=ck2)[0] == 401)
    # ===== 4. Alta individual por invitación; roles VIEWER y APPROVER =====
    s, ck, cs = login(port, "admin", CF.ADMIN_PW, FACT.code("admin"))
    s, h, b = rq(port, "POST", "/api/admin/invitar", {"username": "visor_demo", "role": "viewer"}, ck, cs); check("4 invitar sin reautenticación reciente → 403 (reauth)", s == 403 and json.loads(b).get("reauth"))
    s, h, b = rq(port, "POST", "/api/admin/reauth", {"password": CF.ADMIN_PW, "otp": FACT.code("admin")}, ck, cs); check("4 reautenticación del administrador", s == 200, (s, b[:100]))
    tok = {}; sec = {}; PW = {"visor_demo": "Visor-Sintetica-3mN!x", "aprobador_demo": "Aprob-Sintetica-6pQ!x"}
    for u, rol in (("visor_demo", "viewer"), ("aprobador_demo", "approver")):
        s, h, b = rq(port, "POST", "/api/admin/invitar", {"username": u, "role": rol}, ck, cs); j = json.loads(b)
        check("4 el administrador crea la invitación %s (%s) en STAGING; el enlace se entrega a mano (SMTP simulado)" % (u, rol), s == 200 and "/alta#" in j.get("enlace", ""), (s, b[:150]))
        tok[u] = j["enlace"].split("#", 1)[1]
    check("4 el enlace de invitación NO queda en el log del servidor ni en la lista de invitaciones", all(t not in json.dumps(json.loads(rq(port, "GET", "/api/admin/invitaciones", ck=ck)[2])) for t in tok.values()))
    for u in PW:
        s, h, b = rq(port, "POST", "/api/alta/canjear", {"token": tok[u]}); en = json.loads(b).get("enroll"); resu = json.loads(b).get("resume"); check("4 %s canjea su invitación (un solo uso)" % u, s == 200 and en and resu, (s, b[:100]))
        sx, _, bx = rq(port, "POST", "/api/alta/canjear", {"token": tok[u]}); check("4 %s: el enlace SOLO (otro dispositivo) no obtiene sesión (014)" % u, sx == 400 and "enroll" not in json.loads(bx), sx)
        s2, _, b2 = rq(port, "POST", "/api/alta/canjear", {"token": tok[u], "resume": resu}); en2 = json.loads(b2).get("enroll")
        check("4 %s: el mismo dispositivo (credencial privada) reanuda con sesión nueva; la anterior queda invalidada" % u, s2 == 200 and en2 and en2 != en and json.loads(b2).get("resumed") is True, s2)
        en = en2
        s, h, b = rq(port, "POST", "/api/alta/contrasena", {"enroll": en, "password": "corta"}); check("4 %s: contraseña débil rechazada" % u, s == 400, s)
        s, h, b = rq(port, "POST", "/api/alta/contrasena", {"enroll": en, "password": PW[u]}); j = json.loads(b)
        check("4 %s: recibe QR local (SVG), clave manual y URI otpauth para el mismo móvil" % u, s == 200 and j.get("qr_svg", "").startswith("<svg") and j.get("clave_manual") and j.get("otpauth_uri", "").startswith("otpauth://totp/"), (s, list(j)))
        sec[u] = j["clave_manual"]
        s, h, b = rq(port, "POST", "/api/alta/confirmar", {"enroll": en, "code": "000000"}); check("4 %s: código TOTP incorrecto → no se activa" % u, s in (400, 401, 403), s)
        s, _, _ = login(port, u, PW[u], None); check("4 %s: sin cuenta activada no puede entrar" % u, s == 401, s)
        s, h, b = rq(port, "POST", "/api/alta/confirmar", {"enroll": en, "code": code(sec[u])}); check("4 %s: código correcto → cuenta activada" % u, s == 200, (s, b[:100]))
        s, _, _ = login(port, u, PW[u], None); check("4 %s: MFA OBLIGATORIO (sin código no entra)" % u, s == 401, s)
        s, _, _ = login(port, u, PW[u], "123456"); check("4 %s: código erróneo no entra" % u, s == 401, s)
    time.sleep(0.2)
    for u, rol in (("visor_demo", "viewer"), ("aprobador_demo", "approver")):
        t = int(time.time()) // 30 + 1   # paso nuevo (el anterior ya consumido)
        s, cku, csu = None, None, None
        for intento in range(4):
            s, cku, csu = login(port, u, PW[u], code(sec[u], (int(time.time()) // 30 + intento) * 30))
            if s == 200: break
        check("4 %s entra con contraseña + TOTP" % u, s == 200 and cku, s)
        s, h, b = rq(port, "GET", "/", ck=cku); check("4 %s ve la aplicación autenticada" % u, s == 200 and b'data-tab=' in b)
        s, h, b = rq(port, "GET", "/api/me", ck=cku); jm = json.loads(b); check("4 %s: rol efectivo = %s" % (u, rol), jm.get("role") == rol, jm)
        denegado = [rq(port, "GET", r_, ck=cku)[0] for r_ in ("/api/admin/usuarios", "/api/admin/invitaciones", "/api/admin/auditoria", "/api/v07/respaldo")]
        check("4 %s: administración y respaldo → 403" % u, all(x in (401, 403, 404) for x in denegado), denegado)
        post = [rq(port, "POST", r_, {}, cku, csu)[0] for r_ in ("/api/admin/invitar", "/api/records", "/api/ai/director", "/api/coworkers/run")]
        check("4 %s: escritura/administración (POST) → denegado en STAGING" % u, all(x in (400, 401, 403, 404) for x in post), post)
    # caducidad de invitación: TTL mínimo y reloj de BD
    s, h, b = rq(port, "POST", "/api/admin/invitar", {"username": "caduca_demo", "role": "viewer", "ttl_hours": 1}, ck, cs); tk = json.loads(b)["enlace"].split("#", 1)[1]
    db = sqlite3.connect(tmp + "/d/amazon_pro.db"); cols = [r[1] for r in db.execute("PRAGMA table_info(invitations)")]; col = "expires_at" if "expires_at" in cols else None
    if col: db.execute("UPDATE invitations SET %s=?" % col, (time.time() - 5,)); db.commit()
    db.close(); s, h, b = rq(port, "POST", "/api/alta/canjear", {"token": tk}); check("4 invitación CADUCADA → rechazada", col and s in (400, 401, 403, 404, 410), (col, s))
    # alta.html: instrucciones y enlaces oficiales
    s, h, b = rq(port, "GET", "/alta"); t = b.decode()
    check("4 /alta: instrucciones en español, QR, opción móvil, clave manual y enlaces oficiales Android/iOS", all(x in t for x in ("Paso 1 de 2", "Paso 2 de 2", "play.google.com/store/apps/details?id=com.google.android.apps.authenticator2", "apps.apple.com/app/google-authenticator", "Abrir en mi app de autenticación", "Clave manual", "Nadie te pedirá")))
    check("4 /alta no contiene secretos ni correo de nadie", b"@" not in b.replace(b"@media", b""))
    csp = h.get("content-security-policy", ""); check("4 CSP sin 'unsafe-eval' y script-src 'self'", "script-src 'self'" in csp and "unsafe-eval" not in csp)
finally:
    if p and p.poll() is None:
        p.terminate()
        try: out = p.communicate(timeout=15)[0]
        except subprocess.TimeoutExpired: p.kill(); out = p.communicate()[0]
        check("el log del servidor no contiene contraseñas, claves TOTP ni tokens de invitación", all(x not in (out or "") for x in (CF.ADMIN_PW, "Visor-Sintetica", "Aprob-Sintetica", KEY)) and (not tok or all(t not in (out or "") for t in tok.values())) and (not sec or all(v not in (out or "") for v in sec.values())))
    shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
