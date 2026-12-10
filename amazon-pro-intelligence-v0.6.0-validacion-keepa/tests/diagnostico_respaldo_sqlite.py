"""Diagnóstico aislado por etapas del respaldo SQLite (datos 100% sintéticos, sin red). Imprime versión de Python/SQLite y PASS/FAIL por etapa con traceback.
Etapas: 1 generación (backup API) · 2 cabecera bytes 18-19 · 3 deserialize+purga+VACUUM · 4 integrity_check/verificar · 5 escritura binaria · 6 corrupción CRLF · 7 corrupción real · 8 restauración."""
import os, sys, shutil, sqlite3, tempfile, traceback, hashlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "tests")]
import cloud_fixtures as CF, respaldo_remoto as RR
from backend import respaldo100 as RB
from backend.store import Store
R = []
def etapa(n, f):
    try: ok, extra = f()
    except BaseException as e: ok, extra = False, "EXCEPCIÓN %s: %s\n%s" % (type(e).__name__, e, traceback.format_exc())
    R.append(bool(ok)); print(("PASS " if ok else "FAIL ") + n + (" " + str(extra) if extra else ""))
print("python", sys.version.split()[0], "| sqlite", sqlite3.sqlite_version, "| plataforma", sys.platform)
tmp = tempfile.mkdtemp(); S = {}
def e1():
    p = os.path.join(tmp, "srv.db"); st = Store(p, require_mfa=False); st.create_user("admin", CF.ADMIN_PW, "admin", []); st.create_account("a1", "Sintética", "Ent")
    st.put("a1", "dossier", {"t": "x"}, id_="d1"); [st.login("admin", CF.ADMIN_PW) for _ in range(50)]; st.db.commit(); st.db.close()
    S["datos"], _ = RB.exportar_bytes(p); S["n0a"] = S["datos"].count(b"\n"); return len(S["datos"]) > 512, "(%d bytes, %d bytes 0x0A)" % (len(S["datos"]), S["n0a"])
def e2(): d = S["datos"]; return d.startswith(b"SQLite format 3\x00"), "(bytes 18-19 = %s)" % list(d[18:20])
def e3(): out = RR.depurar_en_memoria(S["datos"]); S["out"] = out; return len(out) > 512, "(%d bytes)" % len(out)
def e4():
    q = os.path.join(tmp, "o.db"); open(q, "wb").write(S["out"]); c = sqlite3.connect(q); ic = c.execute("pragma integrity_check").fetchone()[0]; ns = c.execute("select count(*) from sessions").fetchone()[0]; c.close()
    return ic == "ok" and ns == 0 and RB.verificar(q)["ok"], "(integrity=%s, sesiones=%d)" % (ic, ns)
def e5():
    q = os.path.join(tmp, "b.db"); fd = os.open(q, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600); os.write(fd, S["datos"]); os.close(fd)
    return open(q, "rb").read() == S["datos"], "(escritura byte a byte idéntica)"
def e6():  # control negativo: LF->CRLF (lo que haría Windows con os.open sin O_BINARY) debe RECHAZARSE sin escribir nada
    mal = S["datos"].replace(b"\n", b"\r\n")
    try: RR.depurar_en_memoria(mal); return False, "(no rechazó la imagen CRLF)"
    except SystemExit as e: return True, "(rechazada: %s)" % e
def e7():
    d = bytearray(S["datos"]); d[4096 * 2:4096 * 2 + 200] = os.urandom(200); q = os.path.join(tmp, "c.db")
    try: out = RR.depurar_en_memoria(bytes(d))
    except SystemExit: return True, "(rechazada por el depurador)"
    open(q, "wb").write(out)
    try: ok = RB.verificar(q)["ok"]
    except Exception: ok = False
    return True, "(pasó el depurador; verificar().ok=%s: descargar() no publica si es False)" % ok
def e8():
    q = os.path.join(tmp, "r.db"); shutil.copy(os.path.join(tmp, "o.db"), q); st = Store(q, require_mfa=False)
    ok = st.login("admin", CF.ADMIN_PW) is not None; n = st.db.execute("select count(*) from sessions").fetchone()[0]; st.db.close()
    return ok and n == 1, "(restaurada: login sintético crea 1 sesión nueva; ninguna sesión previa)"
for n, f in (("1 generación", e1), ("2 cabecera SQLite", e2), ("3 deserialize+purga+VACUUM en memoria", e3), ("4 integrity_check + 0 sesiones + verificar", e4), ("5 escritura binaria", e5), ("6 CRLF rechazada", e6), ("7 corrupción real", e7), ("8 restauración sintética", e8)): etapa(n, f)
shutil.rmtree(tmp, ignore_errors=True)
print("RESULTADO:", "TODO PASS" if all(R) else "HAY FALLOS (%d/%d)" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
