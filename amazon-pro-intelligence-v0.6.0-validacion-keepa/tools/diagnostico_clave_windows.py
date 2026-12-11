"""Diagnóstico LOCALIZADO y SANEADO de la lectura de la clave HMAC en Windows (incidencia AHT-PR10-c401d0e-WINDOWS-FIX).
Solo biblioteca estándar. Crea una clave SINTÉTICA aleatoria en una carpeta temporal propia, reproduce paso a paso lo que hace `verificar_migracion.leer_clave`
(lstat, SID, SDDL antes y después de proteger_acl, acl_infractores, exigir_acl) y escribe un informe en el que los SID de dominio/máquina, las rutas y el nombre de usuario
van enmascarados (se conservan los SID conocidos y el RID final). No lee ni escribe nada fuera de su carpeta temporal, que borra al terminar. Uso: python -I diagnostico_clave_windows.py RAIZ_DEL_ARBOL"""
import ctypes, os, re, shutil, stat, sys, tempfile, traceback

raiz = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, raiz)
USER = os.environ.get("USERNAME", "")
L = []


def mask(t):
    t = str(t)
    t = re.sub(r"S-1-5-21-\d+-\d+-\d+-(\d+)", r"S-1-5-21-*-\1", t)
    t = re.sub(r"S-1-12-1-[\d-]+", "S-1-12-1-*", t)
    for a in (os.path.expanduser("~"), tempfile.gettempdir(), raiz):
        if a: t = t.replace(a, "<ruta>")
    if USER: t = re.sub(re.escape(USER), "<usuario>", t, flags=re.I)
    return t


def log(s=""): L.append(mask(s)); print(L[-1])


def paso(nombre, f):
    try: r = f(); log("PASS  %s %s" % (nombre, ("-> " + str(r)) if r not in (None, True) else "")); return r
    except BaseException as e:
        log("FAIL  %s -> %s: %s" % (nombre, type(e).__name__, str(e)[:300])); return None


log("DIAGNÓSTICO clave HMAC Windows (sanitizado)")
log("os.name=%s python=%s sqlite=%s" % (os.name, sys.version.split()[0], __import__("sqlite3").sqlite_version))
try: log("windows=%s elevado=%s" % (sys.getwindowsversion().build if hasattr(sys, "getwindowsversion") else "n/a", bool(ctypes.windll.shell32.IsUserAnAdmin())))
except Exception as e: log("elevado=desconocido (%s)" % type(e).__name__)
log("modo_entorno=%s" % (sys.argv[2] if len(sys.argv) > 2 else "normal"))
log("variables_PYTHON/PIP_presentes=%s" % sorted(k for k in os.environ if k.upper().startswith(("PYTHON", "PIP_"))))
try:
    from tools import respaldo_remoto as RR
    from tools import verificar_migracion as VM
except BaseException as e:
    log("FAIL importación: %s: %s" % (type(e).__name__, e)); sys.exit(2)

base = tempfile.mkdtemp(prefix="aht_diag_")
try:
    sid = paso("whoami /user -> SID actual", lambda: RR.sid_actual())
    log("SID usuario (enmascarado): %s  RID=%s" % (sid, (sid or "").split("-")[-1]))
    clave = os.path.join(base, "clave.hex")
    with open(clave, "w") as f: f.write(os.urandom(32).hex())
    st = os.lstat(clave)
    log("lstat: S_ISREG=%s S_ISLNK=%s st_file_attributes=%s st_reparse_tag=%s" % (stat.S_ISREG(st.st_mode), stat.S_ISLNK(st.st_mode), hex(getattr(st, "st_file_attributes", 0)), getattr(st, "st_reparse_tag", None)))
    log("SDDL ANTES de proteger_acl (heredada de la carpeta temporal):")
    sd0 = paso("icacls /save (antes)", lambda: RR.acl_ruta(clave)); log(sd0 or "")
    log("infractores ANTES: %s" % paso("acl_infractores(antes)", lambda: RR.acl_infractores(sd0, sid)))
    paso("proteger_acl(clave)", lambda: RR.proteger_acl(clave))
    sd1 = paso("icacls /save (después)", lambda: RR.acl_ruta(clave)); log("SDDL DESPUÉS de proteger_acl:"); log(sd1 or "")
    log("infractores DESPUÉS: %s" % paso("acl_infractores(después)", lambda: RR.acl_infractores(sd1, sid)))
    paso("exigir_acl(clave)", lambda: RR.exigir_acl(clave))
    k = paso("verificar_migracion.leer_clave(clave)", lambda: len(VM.leer_clave(clave)))
    log("RESULTADO leer_clave: %s" % ("OK (%s bytes)" % k if k else "FALLA"))
    # control: fichero creado dentro de una carpeta preparada por el propio RR (ruta usada por el resto de herramientas)
    ctl = os.path.join(base, "ctl"); paso("_preparar_carpeta(ctl)", lambda: RR._preparar_carpeta(ctl))
    c2 = os.path.join(ctl, "clave.hex")
    with open(c2, "w") as f: f.write(os.urandom(32).hex())
    sd2 = paso("icacls /save (control)", lambda: RR.acl_ruta(c2)); log("SDDL control (fichero heredado de carpeta protegida):"); log(sd2 or "")
    k2 = paso("leer_clave(control)", lambda: len(VM.leer_clave(c2))); log("RESULTADO leer_clave control: %s" % ("OK" if k2 else "FALLA"))
    # CLI: parte de verificar_migracion que solo depende de la clave
    paso("leer_clave con ruta relativa/abs normalizada", lambda: len(VM.leer_clave(os.path.normpath(clave))))
finally:
    shutil.rmtree(base, ignore_errors=True)
    log("limpieza: %s" % ("completa" if not os.path.exists(base) else "INCOMPLETA"))
informe = os.path.join(tempfile.gettempdir(), "AHT_DIAG_CLAVE_%s.txt" % (sys.argv[2] if len(sys.argv) > 2 else "normal"))
open(informe, "w", encoding="utf-8").write("\n".join(L))
print("INFORME (sin secretos): " + mask(informe))
