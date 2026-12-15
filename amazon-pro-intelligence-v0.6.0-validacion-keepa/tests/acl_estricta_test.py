"""AHT-PRO-ONBOARDING-007 · ACL ESTRICTA: las carpetas/ficheros que crean copia_externa y respaldo_remoto solo admiten al usuario actual y SYSTEM.
Causa: Python 3.12 crea las carpetas con modo 0o700 en Windows con ACE EXPLÍCITAS para Administradores y «Derechos de propietario»; icacls /inheritance:r solo retira las heredadas,
los ficheros hijos las heredaban y exigir_acl las TOLERABA (Administradores/CO/OW permitidos). Parte 1: lógica con SDDL sintéticos (todas las plataformas). Parte 2: Windows real."""
import os, re, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import os, re, sys, tempfile, subprocess, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from tools import respaldo_remoto as RR, copia_externa as CE
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(extra) if extra and not c else ""))
SU = "S-1-5-21-1111111111-2222222222-3333333333-1001"
# --- Parte 1: SDDL sintético con la forma que dejó el entorno real (usuario + SYSTEM + BA + OW explícitas/heredadas)
real = "O:%sG:%sD:PAI(A;OICI;FA;;;%s)(A;OICIID;FA;;;SY)(A;OICIID;FA;;;BA)(A;OICIID;FA;;;OW)" % (SU, SU, SU)
check("el modo tolerante ANTERIOR no detectaba Administradores ni Owner Rights (causa del PASS silencioso)", RR.acl_infractores(real, SU) == [])
check("el modo ESTRICTO los detecta: BA y OW (como SID)", sorted(RR.acl_infractores(real, SU, estricto=True)) == sorted(["S-1-5-32-544", "S-1-3-4"]), RR.acl_infractores(real, SU, estricto=True))
ok = "O:%sG:%sD:PAI(A;OICI;FA;;;%s)(A;OICI;FA;;;SY)" % (SU, SU, SU)
check("estricto: solo usuario + SYSTEM → sin infractores", RR.acl_infractores(ok, SU, estricto=True) == [])
check("estricto: CREATOR OWNER (CO), Usuarios (BU), Todos (WD) y Usuarios autenticados (AU) también se rechazan", len(RR.acl_infractores("D:PAI(A;;FA;;;CO)(A;;FA;;;BU)(A;;FA;;;WD)(A;;FA;;;AU)(A;;FA;;;%s)" % SU, SU, estricto=True)) == 4)
check("estricto: DACL nula sigue rechazada", RR.acl_infractores("O:BAG:SY", SU, estricto=True) == ["DACL nula"])
cmds = []
def fake(cmd):
    cmds.append(list(cmd)); return type("P", (), {"stdout": "", "stderr": "", "returncode": 0})()
RR.proteger_acl(os.path.join(tempfile.gettempdir(), "x_carpeta"), lambda c: (cmds.append(list(c)), type("P", (), {"stdout": "x\\u: \"%s\"" % SU})())[1], es_directorio=True)
ic = [c for c in cmds if c and c[0] == "icacls"][0]
check("proteger_acl retira por SID Administradores y Owner Rights (explícitas) en la MISMA orden de icacls, tras /inheritance:r", "/remove:g" in ic and "*S-1-5-32-544" in ic and "*S-1-3-4" in ic and ic.index("/inheritance:r") < ic.index("/remove:g"), ic)
check("proteger_acl no retira al propio usuario ni a SYSTEM", "*" + SU not in ic[ic.index("/remove:g"):] and "*S-1-5-18" not in ic[ic.index("/remove:g"):])
src = open(os.path.join(ROOT, "tools", "copia_externa.py"), encoding="utf-8").read()
check("copia_externa: carpeta de trabajo y resultado publicado se exigen en modo estricto", src.count("estricto=True") >= 3)
check("copia_externa: el fichero se crea VACÍO y su ACL se exige ANTES de escribir datos", "open(path, \"xb\").close()" in src and src.index("exigir_acl(str(path)") < src.index("return open(path, \"wb\")"))
# --- Parte 2: Windows real (CI y equipo del operador)
if os.name == "nt":
    def sddl_de(p): return RR.acl_ruta(p)
    def principales(p):
        sd = sddl_de(p); sid = RR.sid_actual()
        return sorted(set(RR.acl_infractores(sd, sid, estricto=True)))
    base = tempfile.mkdtemp(prefix="aht_acl_")
    try:
        sid = RR.sid_actual(); print("SID efectivo del usuario (enmascarado): ...-%s" % sid.split("-")[-1])
        nueva = os.path.join(base, "nueva"); os.mkdir(nueva, 0o700)   # igual que respaldo_remoto/mkdtemp
        antes = principales(nueva); print("REPRODUCCIÓN · principales ajenos ANTES de proteger_acl: %s" % (antes or "ninguno (no reproducido en este runner)"))
        print("SDDL antes:", re.sub(r"S-1-5-21(?:-\d+){3}", "S-1-5-21-X", sddl_de(nueva).strip()))
        RR.proteger_acl(nueva); despues = principales(nueva)
        print("SDDL después:", re.sub(r"S-1-5-21(?:-\d+){3}", "S-1-5-21-X", sddl_de(nueva).strip()))
        check("REAL: tras proteger_acl la carpeta solo admite usuario actual + SYSTEM (SID efectivos)", despues == [], despues)
        RR.exigir_acl(nueva, estricto=True)
        hijo = os.path.join(nueva, "hijo.bin"); open(hijo, "wb").write(b"x")
        check("REAL: un fichero creado dentro hereda solo usuario + SYSTEM", principales(hijo) == [], principales(hijo))
        # ciclo real create/restore con RSA sintética
        from cryptography.hazmat.primitives.asymmetric import rsa
        import sqlite3
        key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        db = os.path.join(base, "o.db"); c = sqlite3.connect(db); c.executescript("CREATE TABLE sessions(token_hash TEXT); CREATE TABLE t(a); INSERT INTO t VALUES(1);"); c.commit(); c.close()
        arch = os.path.join(base, "copia.aht"); r = CE.create(db, arch, key.public_key())
        check("REAL create: copia cifrada con ACL estricta (solo usuario + SYSTEM)", principales(arch) == [], principales(arch))
        out = os.path.join(base, "r.db"); CE.restore(arch, out, key, expected_sha256=r["sha256"])
        check("REAL restore: base restaurada con ACL estricta (solo usuario + SYSTEM)", principales(out) == [], principales(out))
        check("REAL: sin carpetas aht_ residuales tras create/restore", not [d for d in os.listdir(base) if d.startswith("aht_")], os.listdir(base))
        # negativo real: añadir Administradores al fichero → el modo estricto lo rechaza (y el tolerante antiguo NO)
        subprocess.run(["icacls", out, "/grant", "*S-1-5-32-544:R"], check=True, capture_output=True)
        check("REAL negativo: con Administradores añadido, exigir_acl estricto RECHAZA", subprocess.run([sys.executable, "-I", "-c", "import sys;sys.path.insert(0,%r);from tools import respaldo_remoto as R;R.exigir_acl(%r,estricto=True)" % (ROOT, out)], capture_output=True).returncode != 0)
        try: RR.exigir_acl(out); tol = True
        except SystemExit: tol = False
        check("REAL negativo: el modo tolerante anterior lo habría aceptado (justifica el endurecimiento)", tol)
    finally:
        shutil.rmtree(base, ignore_errors=True)
else:
    print("(parte Windows real omitida: no es Windows; se ejecuta en CI seguridad-windows)")
print("%d/%d comprobaciones OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
