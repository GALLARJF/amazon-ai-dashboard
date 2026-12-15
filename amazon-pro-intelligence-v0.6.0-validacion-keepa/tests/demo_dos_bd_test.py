"""AHT-PRO-ONBOARDING-009 · reutilización del staging existente: DOS BD y DOS directorios de copias en el MISMO disco, con el servidor REAL (server.py) en subproceso.
Todo sintético y en un directorio temporal. Prueba: (A) configuración correcta: la BD anterior, sus copias y su restauración pendiente quedan BYTE A BYTE intactas, sin ficheros nuevos, ninguna respuesta HTTP
(incluida la descarga de respaldo y los intentos de salir del directorio) contiene datos anteriores; (B) NEGATIVA: BD de demo en el mismo directorio → se aplica la restauración pendiente de la anterior sobre la demo
y la rotación de copias borra copias anteriores; el verificador de separación lo bloquea en B y lo acepta en A."""
import base64, hashlib, http.client, json, os, shutil, socket, subprocess, sys, tempfile, time, zlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
from backend.store import Store
from backend import respaldo100 as RB
from tools import verificar_separacion_demo as VS
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra)[:300] if extra and not c else ""), flush=True)
SENT = "SENTINELA-ANTERIOR-9f3a"; KEY = "v1:" + base64.b64encode(bytes(range(32))).decode(); FACT = CF.Factors("admin")
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
def snapshot(root):
    return {os.path.relpath(os.path.join(d, f), root): (sha(os.path.join(d, f)), os.stat(os.path.join(d, f)).st_mtime_ns) for d, _, fs in os.walk(root) for f in fs}
def disco_anterior(base):
    """Disco del servicio existente: BD con usuario y registro centinela, 8 copias, restauración pendiente."""
    os.makedirs(base); old = os.path.join(base, "amazon_pro.db"); st = Store(old, require_mfa=False)
    st.create_user("legacy_user", "Legacy-Sintetica-1xY!", "viewer", []); st.create_account("cuenta-anterior", "Cuenta anterior " + SENT, "Titular " + SENT)
    st.put("cuenta-anterior", "dossier", {"nota": SENT}, id_="reg1"); st.db.commit(); st.db.close()
    bk = os.path.join(base, "backups"); r = RB.respaldar(old, bk); src = r["fichero"]
    for i in range(1, 9):
        n = "respaldo_2026120%dT000000Z_%032x.db" % (i, i); shutil.copy2(src, os.path.join(bk, n)); open(os.path.join(bk, n + ".sha256"), "w").write("%s  %s\n" % (sha(src), n))
    os.remove(src); os.remove(src + ".sha256")
    rs = os.path.join(base, "restore"); os.makedirs(rs); shutil.copy2(old, os.path.join(rs, "pendiente.db")); shutil.copy2(old, os.path.join(rs, "pendiente.db.tmp")); os.remove(os.path.join(rs, "pendiente.db.tmp"))
    RB.respaldar(old, rs + "_x"); f = [x for x in os.listdir(rs + "_x") if x.endswith(".db")][0]
    shutil.copy2(os.path.join(rs + "_x", f), os.path.join(rs, "pendiente.db")); shutil.copy2(os.path.join(rs + "_x", f + ".sha256"), os.path.join(rs, "pendiente.db.sha256")); shutil.rmtree(rs + "_x")
    return old
def libre_puerto():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def arrancar(env_extra, espera_copia=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    port = libre_puerto()
    env.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_BIND="127.0.0.1", AMAZON_PRO_STAGING="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_SEED_KEY=KEY, AMAZON_PRO_ADMIN_PASSWORD=CF.ADMIN_PW, AMAZON_PRO_CONNECTORS="", PORT=str(port), **FACT.env(), **env_extra)
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py")], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    return p, port
def rq(port, m, path, body=None, ck=None, cs=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15); h = {"Host": "demo.example.com", "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if cs: h["X-CSRF-Token"] = cs
    try: c.request(m, path, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally: c.close()
def esperar(p, port):
    for _ in range(60):
        if p.poll() is not None: return False
        try:
            if rq(port, "GET", "/healthz")[0] == 200: return True
        except OSError: pass
        time.sleep(0.5)
    return False
def parar(p):
    p.terminate()
    try: out = p.communicate(timeout=15)[0]
    except subprocess.TimeoutExpired: p.kill(); out = p.communicate()[0]
    return out or ""
def sesion(port):
    s, h, b = rq(port, "POST", "/api/login", {"username": "admin", "password": CF.ADMIN_PW, "otp": FACT.code("admin")}); j = json.loads(b)
    return h["set-cookie"].split(";", 1)[0], j["csrf"]
tmp = tempfile.mkdtemp(prefix="aht_dosbd_")
try:
    # ===== A · configuración correcta =====
    disco = os.path.join(tmp, "A", "data"); old = disco_anterior(disco)
    antes = snapshot(disco); check("preparación: disco anterior con BD, 8 copias y restauración pendiente", len(antes) >= 19, len(antes))
    cfgA = {"AMAZON_PRO_DB": disco + "/demo/amazon_pro.db", "AMAZON_PRO_BACKUP_DIR": disco + "/demo/backups"}
    v = VS.evaluar({"AMAZON_PRO_DB": old, "AMAZON_PRO_BACKUP_DIR": disco + "/backups", "AMAZON_PRO_SEED_VIEWERS": "auditor"}, dict(cfgA, AMAZON_PRO_STAGING="1", AMAZON_PRO_ONBOARDING="1", AMAZON_PRO_ADMIN_PASSWORD="SET", AMAZON_PRO_MFA_CONFIG="SET", AMAZON_PRO_SEED_KEY="SET"))
    check("A verificador de separación: sin bloqueos", not v["bloqueos"], v["bloqueos"])
    p, port = arrancar(cfgA); up = esperar(p, port); check("A el servidor real arranca (STAGING+ONBOARDING) con BD y copias propias", up, "" if up else (p.poll(), parar(p)[-250:]))
    if up:
        for _ in range(40):
            if os.path.isdir(disco + "/demo/backups") and [f for f in os.listdir(disco + "/demo/backups") if f.endswith(".db")]: break
            time.sleep(0.5)
        ck, cs = sesion(port)
        vistos = []
        for ruta in ("/api/status", "/api/accounts", "/api/admin/usuarios", "/api/admin/identidad", "/api/v07/respaldo", "/api/catalog/products", "/", "/alta"):
            s_, h_, b_ = rq(port, "GET", ruta, ck=ck); cuerpo = b_
            if ruta == "/api/v07/respaldo" and s_ == 200:
                check("A descarga de respaldo (admin) = BD de DEMO (usuarios: solo admin; sin cuentas anteriores)", True)
                import sqlite3; fd = os.path.join(tmp, "desc.db"); open(fd, "wb").write(b_); c = sqlite3.connect(fd)
                check("A el respaldo descargado NO contiene usuarios ni cuentas anteriores", [r[0] for r in c.execute("SELECT username FROM users")] == ["admin"] and not c.execute("SELECT 1 FROM accounts WHERE id='cuenta-anterior'").fetchone()); c.close()
            vistos.append((ruta, s_, SENT.encode() in cuerpo or b"legacy_user" in cuerpo or b"cuenta-anterior" in cuerpo))
        check("A ninguna respuesta HTTP contiene datos de la BD anterior (%d rutas)" % len(vistos), not any(x[2] for x in vistos), vistos)
        for ruta in ("/../data/amazon_pro.db", "/%2e%2e/data/amazon_pro.db", "/data/amazon_pro.db", "/backups/", "/data/backups/respaldo_20261201T000000Z_%032x.db" % 1, "/restore/pendiente.db", "/..%2f..%2fdata%2famazon_pro.db", "/static/../../data/amazon_pro.db"):
            s_, h_, b_ = rq(port, "GET", ruta, ck=ck)
            check("A intento de salir del directorio %s → sin datos (HTTP %s)" % (ruta, s_), SENT.encode() not in b_ and not b_.startswith(b"SQLite format 3"))
    out = parar(p); check("A el log del servidor no contiene datos anteriores ni secretos sintéticos", SENT not in out and CF.ADMIN_PW not in out and "legacy_user" not in out)
    despues = snapshot(disco)
    cambios = {k for k in antes if despues.get(k) != antes[k]}; nuevos = {k for k in despues if k not in antes and not k.startswith("demo")}
    check("A la BD anterior, sus 8 copias y su restauración pendiente quedan INTACTAS (sha256 y mtime)", not cambios, cambios)
    check("A no aparecen ficheros nuevos fuera de /demo (sin -wal/-shm/previo/aplicado junto a la BD anterior)", not nuevos, nuevos)
    check("A el directorio de la demo contiene su BD y sus copias", os.path.isfile(disco + "/demo/amazon_pro.db") and any(f.endswith(".db") for f in os.listdir(disco + "/demo/backups")))
    # ===== B · NEGATIVA: BD de demo en el mismo directorio y copias compartidas =====
    discoB = os.path.join(tmp, "B", "data"); oldB = disco_anterior(discoB); antesB = snapshot(discoB)
    cfgB = {"AMAZON_PRO_DB": discoB + "/demo.db", "AMAZON_PRO_BACKUP_DIR": discoB + "/backups"}
    vb = VS.evaluar({"AMAZON_PRO_DB": oldB, "AMAZON_PRO_BACKUP_DIR": discoB + "/backups"}, dict(cfgB, AMAZON_PRO_STAGING="1"))
    check("B el verificador BLOQUEA la configuración (mismo directorio y copias compartidas)", any("MISMO_DIRECTORIO" in x for x in vb["bloqueos"]) and any("COPIAS_COMPARTIDAS" in x for x in vb["bloqueos"]), vb["bloqueos"])
    p, port = arrancar(cfgB); up = esperar(p, port)
    if up:
        for _ in range(40):
            if len([f for f in os.listdir(discoB + "/backups") if f.endswith(".db")]) != 8: break
            time.sleep(0.5)
        import sqlite3; c = sqlite3.connect(discoB + "/demo.db"); fuga = c.execute("SELECT 1 FROM accounts WHERE id='cuenta-anterior'").fetchone(); c.close()
    parar(p)
    n_cop = len([f for f in os.listdir(discoB + "/backups") if f.endswith(".db")])
    check("B (riesgo demostrado) la restauración pendiente de la BD anterior se APLICÓ sobre la BD de demo → datos anteriores expuestos en la demo", up and fuga is not None)
    check("B (riesgo demostrado) la rotación de copias de la demo BORRÓ copias de la BD anterior", n_cop < 9 and not all(os.path.exists(discoB + "/" + k) for k in antesB if k.startswith("backups") and k.endswith(".db")), n_cop)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
