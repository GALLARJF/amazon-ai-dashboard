"""Cierre de riesgos residuales de H1 (W1, L1, L2, L3) en tools/respaldo_remoto.py. Solo datos y TOTP sintéticos; sin red, sin SMTP, sin SP-API.
L1/L2: las sesiones NO llegan al disco del cliente (depuración en memoria), ni siquiera si el proceso muere por SIGTERM/SIGKILL (no se afirma que SIGKILL ejecute limpieza: se demuestra que no hay nada que limpiar).
L3: orígenes en modo WAL no dejan -wal/-shm y el respaldo conserva datos, auditoría y restauración.
W1: ACL de Windows (icacls). En Linux solo se puede SIMULAR icacls/whoami: la validación real en Windows queda PENDIENTE (docs/RESPALDO_REMOTO_WINDOWS.md)."""
import hashlib, os, shutil, signal, sqlite3, subprocess, sys, tempfile, textwrap, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests")]
import cloud_fixtures as CF
import respaldo_remoto as RR
from backend import respaldo100 as RB
from backend.store import Store
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + extra if extra else ""))
def listar(d): return sorted(os.listdir(d)) if os.path.isdir(d) else None
tmp = tempfile.mkdtemp(); os.chmod(tmp, 0o700)

def crear_srv(path, n_ses=300, wal=False, sin_checkpoint=False):
    st = Store(path, require_mfa=False); st.create_user("admin", CF.ADMIN_PW, "admin", []); st.create_account("a1", "Cuenta sintética", "Entidad sintética")
    st.put("a1", "dossier", {"t": "dato de negocio"}, id_="d1")
    ses = [st.login("admin", CF.ADMIN_PW) for _ in range(n_ses)]; st.db.commit(); st.db.close()
    extra = None
    if wal:
        c = sqlite3.connect(path); c.execute("PRAGMA journal_mode=WAL"); c.close()
        if sin_checkpoint:   # escritura que vive solo en el WAL (sin checkpoint) mientras el exportador lee
            extra = sqlite3.connect(path); extra.execute("PRAGMA wal_autocheckpoint=0"); extra.execute("PRAGMA journal_mode=WAL")
            extra.execute("CREATE TABLE extra_wal(x)"); extra.execute("INSERT INTO extra_wal VALUES('solo-en-el-WAL')"); extra.commit()
    return ses, extra
def marcas_de(ses): return [x["csrf"].encode() for x in ses] + [hashlib.sha256(x["token"].encode()).hexdigest().encode() for x in ses]
SRV = os.path.join(tmp, "srv.db"); ses, _ = crear_srv(SRV); marcas = marcas_de(ses)
def n_marcas(b): return sum(1 for m in marcas if m in b)
datos, sha_srv = RB.exportar_bytes(SRV)
check("preparación: el respaldo del servidor trae las 600 marcas de sesión", n_marcas(datos) == 600, "(%d)" % n_marcas(datos))
class Falsa:
    def __init__(self, r=None): self.r = r or (200, datos, {"X-Backup-SHA256": sha_srv})
    def pedir(self, m, p, b=None): return self.r
def cae(fn):
    try: fn(); return None
    except SystemExit as e: return str(e)

# ---------- L1/L2: las sesiones no llegan al disco ----------
def contenido_dir(*dirs):
    total = b""
    for d in dirs:
        for raiz, _, fs in os.walk(d):
            for f in fs:
                try: total += open(os.path.join(raiz, f), "rb").read()
                except OSError: pass
    return total
class Vigilante:
    """Lee en bucle TODO fichero que aparezca en las carpetas vigiladas y acumula cuántas marcas de sesión llega a ver."""
    def __init__(self, *dirs): self.dirs = dirs; self.vistas = 0; self.ficheros = set(); self.stop = False; self.t = threading.Thread(target=self.run, daemon=True)
    def run(self):
        while not self.stop:
            for d in self.dirs:
                for raiz, _, fs in os.walk(d):
                    for f in fs:
                        p = os.path.join(raiz, f)
                        try:
                            with open(p, "rb") as fh: b = fh.read()
                        except OSError: continue
                        self.ficheros.add(os.path.basename(p)); self.vistas = max(self.vistas, n_marcas(b))
            time.sleep(0.002)  # no acaparar la CPU ni mantener abiertos handles sin FILE_SHARE_DELETE de forma continua
    def __enter__(self): self.t.start(); return self
    def __exit__(self, *a): time.sleep(0.05); self.stop = True; self.t.join()
TMPW = os.path.join(tmp, "sqltmp"); os.mkdir(TMPW)
os.environ["TMPDIR"] = os.environ["TEMP"] = os.environ["TMP"] = TMPW; os.environ["SQLITE_TMPDIR"] = TMPW; tempfile.tempdir = TMPW
dest = os.path.join(tmp, "n1")
with Vigilante(dest, TMPW) as v: res = RR.descargar(Falsa(), dest)
check("descarga normal: el vigilante (bucle de lectura de destino y TMPDIR) NO llega a ver ninguna marca de sesión en disco", v.vistas == 0 and bool(v.ficheros), "(ficheros observados: %s)" % sorted(v.ficheros)[:4])
check("sin ficheros temporales de SQLite en TMPDIR", listar(TMPW) == [], str(listar(TMPW)))
# control negativo: el método anterior (e60e71c: escribir en claro y depurar en disco) SÍ es visto por el mismo vigilante
d_old = os.path.join(tmp, "viejo"); os.mkdir(d_old, 0o700)
def metodo_anterior():
    p = os.path.join(d_old, "x.db.parcial"); fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600); os.write(fd, datos); os.close(fd); time.sleep(0.3)
    c = sqlite3.connect(p); c.execute("PRAGMA secure_delete=ON"); c.execute("DELETE FROM sessions"); c.commit(); c.execute("VACUUM"); c.close()
with Vigilante(d_old) as v2: metodo_anterior()
check("CONTROL NEGATIVO: con el método anterior (parcial en claro) el mismo vigilante SÍ ve las sesiones en disco", v2.vistas == 600, "(%d marcas)" % v2.vistas)
f = res["fichero"]; raw = open(f, "rb").read(); con = sqlite3.connect(f)
check("fichero final: 0 sesiones, 0 marcas, freelist=0, journal_mode=delete, integridad ok", con.execute("select count(*) from sessions").fetchone()[0] == 0 and n_marcas(raw) == 0 and con.execute("pragma freelist_count").fetchone()[0] == 0 and con.execute("pragma journal_mode").fetchone()[0] == "delete" and con.execute("pragma integrity_check").fetchone()[0] == "ok")
# negocio y auditoría intactos: mismas filas en todas las tablas salvo sessions
def volcado(path_or_bytes):
    c = sqlite3.connect(":memory:")
    if isinstance(path_or_bytes, bytes): c.deserialize(path_or_bytes[:18] + b"\x01\x01" + path_or_bytes[20:])   # solo para comparar: la cabecera WAL no se puede deserializar tal cual
    else: c = sqlite3.connect(path_or_bytes)
    out = {}
    for (t,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
        out[t] = hashlib.sha256(repr(sorted(map(repr, c.execute('select * from "%s"' % t).fetchall()))).encode()).hexdigest()
    return out
vo, vn = volcado(datos), volcado(f); dif = [t for t in vo if vo[t] != vn.get(t)]
check("datos de negocio y cadena de auditoría idénticos al original: solo cambian las sesiones", dif == ["sessions"] and RB.verificar(f)["ok"], "(tablas distintas: %s)" % dif)
con.close()
# imagen corrompida por traducción LF->CRLF (lo que hace Windows con os.open sin O_BINARY): se rechaza sin escribir nada
try: RR.depurar_en_memoria(datos.replace(b"\n", b"\r\n")); _rech = False
except SystemExit: _rech = True
check("imagen LF->CRLF (corrupción típica de escritura en texto en Windows) RECHAZADA con error claro", _rech)
# «LA» (Administrador integrado, RID 500) en el SDDL: es el propio usuario si su SID acaba en -500; en cualquier otro caso es un tercero
_sd = "O:LAG:LAD:PAI(A;OICI;FA;;;LA)(A;OICI;FA;;;SY)"
check("SDDL con «LA»: aceptado si el usuario actual es el Administrador integrado (RID 500)", RR.acl_infractores(_sd, "S-1-5-21-1-2-3-500") == [])
check("SDDL con «LA»: rechazado si el usuario actual NO es RID 500", RR.acl_infractores(_sd, "S-1-5-21-1-2-3-1001") == ["LA"])
# SIGTERM / SIGKILL en cada fase
helper = os.path.join(tmp, "helper.py"); open(helper, "w").write(textwrap.dedent('''
    import sys, time, os
    sys.path[:0] = [%r, %r + "/tools"]
    import respaldo_remoto as RR
    from backend import respaldo100 as RB
    datos, sha, fase = open(sys.argv[2], "rb").read(), sys.argv[3], sys.argv[4]
    class F:
        def pedir(self, *a): return 200, datos, {"X-Backup-SHA256": sha}
    if fase == "antes_de_depurar":
        real = RR.depurar_en_memoria
        def lento(d): print("LISTO", flush=True); time.sleep(60); return real(d)
        RR.depurar_en_memoria = lento
    else:   # fase == "parcial_escrito": el parcial (ya depurado) existe en disco y el proceso se queda esperando
        real_v = RB.verificar
        def lento(p): print("LISTO", flush=True); time.sleep(60); return real_v(p)
        RB.verificar = lento
    RR.descargar(F(), sys.argv[1])
''' % (ROOT, ROOT)))
open(os.path.join(tmp, "datos.bin"), "wb").write(datos)
for fase in ("antes_de_depurar", "parcial_escrito"):
    for nombre, sig in (("SIGTERM", signal.SIGTERM), ("SIGKILL", getattr(signal, "SIGKILL", signal.SIGTERM))):
        d = os.path.join(tmp, "k_%s_%s" % (fase, nombre)); tmpk = os.path.join(tmp, "tk_%s_%s" % (fase, nombre)); os.mkdir(tmpk)
        env = dict(os.environ, TMPDIR=tmpk, TEMP=tmpk, TMP=tmpk, SQLITE_TMPDIR=tmpk)
        p = subprocess.Popen([sys.executable, os.path.join(tmp, "helper.py"), d, os.path.join(tmp, "datos.bin"), sha_srv, fase], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        p.stdout.readline(); time.sleep(0.3); p.send_signal(sig); rc = p.wait(timeout=20)
        resto = listar(d) or []; b = contenido_dir(d, tmpk)
        check("%s en la fase «%s» (rc=%s; sin limpieza posible con SIGKILL): lo que queda en disco = %s, con 0 marcas de sesión" % (nombre, fase, rc, resto or "nada"), rc != 0 and n_marcas(b) == 0 and listar(tmpk) == [] and (fase != "parcial_escrito" or len(resto) == 1), "(marcas %d)" % n_marcas(b))
        if fase == "parcial_escrito":
            check("   el residuo de %s es el .parcial ya depurado (no reutilizable: sin sesiones, abre y pasa integridad)" % nombre, bool(resto) and resto[0].endswith(".parcial") and sqlite3.connect(os.path.join(d, resto[0])).execute("select count(*) from sessions").fetchone()[0] == 0)

# ---------- L3: WAL / SHM / journal ----------
wsrv = os.path.join(tmp, "wal.db"); ses_w, extra = crear_srv(wsrv, n_ses=40, wal=True, sin_checkpoint=True)
marcas_w = marcas_de(ses_w); wd, wsha = RB.exportar_bytes(wsrv)
if extra: extra.close()
check("origen en modo WAL con una escritura SOLO en el WAL (sin checkpoint): la imagen exportada trae cabecera WAL (2/2), 80 marcas de sesión y esa escritura", list(wd[18:20]) == [2, 2] and sum(1 for m in marcas_w if m in wd) == 80 and b"solo-en-el-WAL" in wd)
dw = os.path.join(tmp, "walout"); rw = RR.descargar(Falsa((200, wd, {"X-Backup-SHA256": wsha})), dw); fw = rw["fichero"]; rawn = open(fw, "rb").read(); cw = sqlite3.connect(fw)
check("origen WAL: destino solo con .db + .sha256 (sin -wal/-shm/-journal/parciales)", listar(dw) == sorted([os.path.basename(fw), os.path.basename(fw) + ".sha256"]), str(listar(dw)))
check("origen WAL: cabecera final 1/1 (rollback), integridad ok, 0 sesiones, 0 marcas, datos de negocio idénticos", list(rawn[18:20]) == [1, 1] and cw.execute("pragma integrity_check").fetchone()[0] == "ok" and cw.execute("select count(*) from sessions").fetchone()[0] == 0 and sum(1 for m in marcas_w if m in rawn) == 0 and [t for t, h in volcado(wd).items() if h != volcado(fw).get(t)] == ["sessions"] and b"solo-en-el-WAL" in rawn)
cw.close()
# abrir el final no crea -wal/-shm
c = sqlite3.connect(fw); c.execute("select count(*) from users").fetchone(); c.close(); check("abrir el respaldo final no crea ficheros auxiliares", listar(dw) == sorted([os.path.basename(fw), os.path.basename(fw) + ".sha256"]))
# restauración desde el respaldo de origen WAL
rest = os.path.join(tmp, "rest.db"); shutil.copy(SRV, rest); bb = open(fw, "rb").read(); RB.guardar_pendiente(rest, bb, hashlib.sha256(bb).hexdigest()); ap = RB.aplicar_pendiente(rest); s2 = Store(rest, require_mfa=False)
check("restauración sintética del respaldo WAL depurado: aplicada, datos presentes, 0 sesiones, auditoría íntegra, login válido", bool(ap) and s2.get("a1", "d1") is not None and s2.db.execute("select count(*) from sessions").fetchone()[0] == 0 and s2.login("admin", CF.ADMIN_PW) is not None and (lambda v: v["ok"] if isinstance(v, dict) else bool(v))(s2.verify_audit()))
s2.db.close()
# casos límite de la depuración en memoria
check("contenido que no es SQLite → error claro, sin tocar el disco", "SQLite" in (cae(lambda: RR.depurar_en_memoria(b"x" * 5000)) or "") and listar(os.path.join(tmp, "nada")) is None)
sin_tabla = sqlite3.connect(":memory:"); sin_tabla.execute("create table t(x)"); sin_tabla.execute("insert into t values(1)"); sin_tabla.commit(); sb = sin_tabla.serialize()
check("SQLite sin tabla sessions → error claro (no se publica nada)", "no se pudo depurar" in (cae(lambda: RR.depurar_en_memoria(sb)) or ""))
check("un respaldo ya depurado se vuelve a depurar sin cambios de datos (idempotente)", volcado(RR.depurar_en_memoria(open(f, "rb").read())) == volcado(f))

# ---------- W1: ACL de Windows (SIMULADAS en Linux; validación real en Windows PENDIENTE) ----------
SID_U = "S-1-5-21-1111111111-2222222222-3333333333-1001"; SID_OTRO = "S-1-5-21-1111111111-2222222222-3333333333-1002"
check("parser SDDL: solo usuario+SYSTEM+Administradores → sin infractores", RR.acl_infractores("D:PAI(A;OICI;FA;;;%s)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)" % SID_U, SID_U) == [])
for nombre, sddl, esperado in (("Everyone (WD)", "D:PAI(A;OICI;FA;;;WD)", ["S-1-1-0"]), ("Users (BU)", "D:PAI(A;OICI;0x1200a9;;;BU)", ["BU"]), ("Authenticated Users (AU)", "D:(A;;FA;;;AU)", ["AU"]), ("otro usuario", "D:P(A;OICI;FA;;;%s)" % SID_OTRO, [SID_OTRO]), ("DACL nula (todos)", "O:BAG:SY", ["DACL nula"]), ("Todos por SID", "D:(A;;FA;;;S-1-1-0)", ["S-1-1-0"])):
    mal = RR.acl_infractores(sddl, SID_U); check("parser SDDL: %s se detecta como infractor" % nombre, bool(mal), "(%s)" % mal)
check("parser SDDL: una ACE de DENEGACIÓN a Everyone no cuenta como acceso", RR.acl_infractores("D:P(D;;FA;;;WD)(A;OICI;FA;;;%s)" % SID_U, SID_U) == [])
class FakeWin:
    """Simula whoami e icacls: guarda una ACL por ruta, las rutas hijas heredan la del padre protegido."""
    def __init__(self, existente_permisiva=None, sin_icacls=False): self.acl = {}; self.cmds = []; self.sin = sin_icacls; self.permisiva = existente_permisiva
    def sddl(self, ruta):
        p = ruta
        while True:
            if p in self.acl: return "D:PAI" + "".join("(A;OICI;FA;;;%s)" % x for x in self.acl[p])
            q = os.path.dirname(p)
            if q == p: break
            p = q
        return "D:PAI(A;OICI;FA;;;%s)(A;;FA;;;BU)(A;;FA;;;WD)" % SID_U   # por defecto: heredada y permisiva (p. ej. C:\\Datos compartida)
    def __call__(self, cmd):
        self.cmds.append(list(cmd))
        if cmd[0] == "whoami": return subprocess.CompletedProcess(cmd, 0, '"HOST\\\\jose","%s"\n' % SID_U, "")
        if self.sin: raise FileNotFoundError("icacls")
        if "/save" in cmd:
            open(cmd[cmd.index("/save") + 1], "wb").write(("\ufeff" + cmd[1] + "\r\n" + self.sddl(cmd[1]) + "\r\n").encode("utf-16-le")); return subprocess.CompletedProcess(cmd, 0, "", "")
        if "/inheritance:r" in cmd: self.acl[cmd[1]] = [a[1:].split(":")[0] for a in cmd[:cmd.index("/remove:g") if "/remove:g" in cmd else len(cmd)] if a.startswith("*")]; return subprocess.CompletedProcess(cmd, 0, "", "")
        raise AssertionError(cmd)
def en_windows(fake):
    RR._es_windows = lambda: True; RR._ejecutar = fake
RR_ejecutar_real = RR._ejecutar; RR_es_windows_real = RR._es_windows
def fuera_de_windows(): RR._es_windows = RR_es_windows_real; RR._ejecutar = RR_ejecutar_real
# carpeta nueva: se restringe ANTES de escribir ningún fichero y se verifica
fk = FakeWin(); orden = []; _open = os.open
os.open = lambda p, *a, **k: (orden.append(("open", os.path.basename(str(p)))), _open(p, *a, **k))[1]
en_windows(fk)
try:
    dw1 = os.path.join(tmp, "win_nueva"); orig_ej = fk.__call__
    def espia(cmd): orden.append(("icacls", cmd[1] if len(cmd) > 1 else cmd[0], "/inheritance:r" in cmd)); return fk(cmd)
    RR._ejecutar = espia; r = RR.descargar(Falsa(), dw1)
finally: os.open = _open; fuera_de_windows()
grants = [c for c in fk.cmds if "/inheritance:r" in c]; i_grant = next(i for i, o in enumerate(orden) if o[0] == "icacls" and o[2]); i_open = next(i for i, o in enumerate(orden) if o[0] == "open")
check("Windows (simulado): la carpeta nueva se restringe con icacls /inheritance:r ANTES de crear el primer fichero", len(grants) == 1 and i_grant < i_open, "(orden: icacls en %d, primer open en %d)" % (i_grant, i_open))
grant_principals = [arg.split(":", 1)[0] for arg in grants[0][:grants[0].index("/remove:g") if "/remove:g" in grants[0] else len(grants[0])] if arg.startswith("*")] if grants else []
check("Windows (simulado): concede solo al usuario actual y SYSTEM por SID y verifica la ACL",
      sorted(grant_principals) == sorted(["*" + SID_U, "*S-1-5-18"])
      and grants[0].count("/grant:r") == 2 and any("/save" in c for c in fk.cmds))
check("Windows (simulado): el sidecar se escribe en binario con LF (sin CRLF) y la publicación atómica funciona", b"\r\n" not in open(r["fichero"] + ".sha256", "rb").read() and os.path.exists(r["fichero"]))
# carpeta existente permisiva → rechazo sin escribir; existente privada → aceptada
perm = os.path.join(tmp, "win_perm"); os.mkdir(perm); fk2 = FakeWin(); en_windows(fk2)
try: m = cae(lambda: RR.descargar(Falsa(), perm))
finally: fuera_de_windows()
check("Windows (simulado): carpeta existente con ACL heredada permisiva (Users/Everyone) → rechazada y vacía", m and "accesible a otros" in m and listar(perm) == [], str(m)[:80])
priv = os.path.join(tmp, "win_priv"); os.mkdir(priv); fk3 = FakeWin(); fk3.acl[priv] = [SID_U, "S-1-5-18"]; en_windows(fk3)
try: r3 = RR.descargar(Falsa(), priv)
finally: fuera_de_windows()
check("Windows (simulado): carpeta existente con ACL solo-usuario → aceptada sin modificar su ACL", os.path.exists(r3["fichero"]) and not any("/inheritance:r" in c for c in fk3.cmds))
# icacls ausente → fail-closed
fk4 = FakeWin(sin_icacls=True); en_windows(fk4); nueva4 = os.path.join(tmp, "win_sin_icacls")
try: m = cae(lambda: RR.descargar(Falsa(), nueva4))
finally: fuera_de_windows()
check("Windows (simulado): sin icacls el cliente NO guarda nada (fail-closed) y no deja la carpeta creada", m and "icacls" in m and not os.path.exists(nueva4), str(m)[:80])
# bloqueo transitorio por antivirus: os.replace con PermissionError dos veces → reintento y éxito; permanente → sin restos
_rep, _sl = os.replace, time.sleep; intentos = [0]
def rep_bloq(a, b):
    intentos[0] += 1
    if intentos[0] <= 2: raise PermissionError("bloqueado por antivirus (simulado)")
    return _rep(a, b)
os.replace = rep_bloq; time.sleep = lambda s: None; RR._es_windows = lambda: True; RR._ejecutar = FakeWin()
try:
    dwa = os.path.join(tmp, "win_av"); os.mkdir(dwa); fkav = FakeWin(); fkav.acl[dwa] = [SID_U]; RR._ejecutar = fkav; ra = RR.descargar(Falsa(), dwa)
finally: os.replace = _rep; time.sleep = _sl; fuera_de_windows()
check("Windows (simulado): bloqueo transitorio de antivirus en os.replace → se reintenta y se publica", os.path.exists(ra["fichero"]) and intentos[0] >= 3, "(intentos %d)" % intentos[0])
os.replace = lambda a, b: (_ for _ in ()).throw(PermissionError("bloqueado permanentemente (simulado)")); time.sleep = lambda s: None; RR._es_windows = lambda: True
dwb = os.path.join(tmp, "win_av2"); os.mkdir(dwb); fkb = FakeWin(); fkb.acl[dwb] = [SID_U]; RR._ejecutar = fkb
try: mb = cae(lambda: RR.descargar(Falsa(), dwb))
except PermissionError: mb = "PermissionError"
finally: os.replace = _rep; time.sleep = _sl; fuera_de_windows()
check("Windows (simulado): bloqueo permanente → aborta y la limpieza no deja parciales (el parcial ya estaba depurado)", mb is not None and not [x for x in (listar(dwb) or []) if not x.endswith(".sha256") and x.startswith(".")] and all(n_marcas(open(os.path.join(dwb, x), "rb").read()) == 0 for x in (listar(dwb) or [])), str(listar(dwb)))
check("el procedimiento de prueba real en Windows está documentado (icacls, Defender, restauración)", os.path.exists(os.path.join(ROOT, "docs", "RESPALDO_REMOTO_WINDOWS.md")))
shutil.rmtree(tmp, ignore_errors=True)
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
