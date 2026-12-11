"""Verificación de migración ORIGEN → DESTINO por MANIFIESTO AUTENTICADO DEL CORTE (solo lectura; sin red; no imprime datos ni secretos).

Problema: comparar contra BASE_ORIGEN.db exigiría transferirla en claro. Solución: en el ORIGEN, con la escritura congelada, se genera un manifiesto
(recuentos + huella SHA-256 determinista del contenido de cada tabla + cabeza y huella de la cadena de auditoría) firmado con HMAC-SHA256. La clave del
manifiesto (32 bytes aleatorios, la entrega el custodio por un canal distinto al del archivo y NO es la clave RSA) autentica el corte; el manifiesto no contiene datos.
  origen :   python tools/verificar_migracion.py manifiesto --db BASE.db --clave CLAVE.hex --salida MANIFIESTO.json
  destino:   python tools/verificar_migracion.py verificar  --manifiesto MANIFIESTO.json --clave CLAVE.hex --db NUEVA.db [--post-apertura]
Cambios ESPERADOS por restauración/rotación (excluidos de forma explícita, ver EXCLUSIONES): sesiones, intentos, factores TOTP, historial de contraseñas, sal/hash de
contraseña de usuarios, y filas de auditoría POSTERIORES al corte. Cualquier otra diferencia (incluido un UPDATE de igual cardinalidad) = fallo."""
import hashlib, hmac, json, os, sqlite3, sys
from contextlib import closing
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend import respaldo100 as RB

VERSION = 2   # v2: valores con TIPO explícito (null/int/real/text/blob); un manifiesto v1 se rechaza
# tabla -> None (excluida entera) o lista de columnas excluidas. Todo lo no listado se compara íntegro (incluidas tablas nuevas futuras).
EXCLUSIONES = {
    "sessions": None,                 # se revocan al restaurar
    "auth_attempts": None,            # contadores de bloqueo: estado transitorio
    "auth_factors": None,             # last_step/TOTP: se regeneran y se protege la ventana al restaurar
    "password_history": None,         # la rotación de credenciales lo modifica por diseño
    "audit": None,                    # se verifica aparte (prefijo de la cadena)
    "users": ["pw_salt", "pw_hash"],  # rotación de contraseñas; rol, cuentas y activo SÍ se comparan
}


# Tablas de telemetría/estado que el entorno NUEVO genera legítimamente al abrirse (alertas, entregas de alertas, ajustes de autenticación): solo se
# toleran en la verificación POSTERIOR a la apertura (--post-apertura); en la verificación previa a abrir (base recién restaurada) todo debe coincidir.
POSTERIOR_A_APERTURA = ("auth_settings", "security_alerts", "security_delivery")


def _valor(v):
    """Representación canónica con TIPO: TEXT 'ab', BLOB x'6162', INTEGER 1, REAL 1.0 y NULL jamás colisionan."""
    if v is None: return ["null"]
    if isinstance(v, bool): raise ValueError("tipo bool inesperado")
    if isinstance(v, int): return ["int", str(v)]
    if isinstance(v, float): return ["real", v.hex()]
    if isinstance(v, str): return ["text", v]
    if isinstance(v, (bytes, bytearray, memoryview)): return ["blob", bytes(v).hex()]
    raise ValueError("tipo SQLite inesperado: %s" % type(v).__name__)


def _fila(cols, row):
    return json.dumps([_valor(r) for r in row], ensure_ascii=False, separators=(",", ":"))


def _cabeza(path):
    with closing(sqlite3.connect("file:%s?mode=ro" % os.path.abspath(path).replace("\\", "/"), uri=True)) as c:
        r = c.execute("SELECT COUNT(*), COALESCE((SELECT hash FROM audit ORDER BY seq DESC LIMIT 1),'') FROM audit").fetchone()
    return tuple(r)


def huella(path):
    """Manifiesto sin autenticar (dict). Falla si la base no es íntegra o si CAMBIÓ durante el corte (escritura no congelada)."""
    antes = _cabeza(path)
    v = RB.verificar(path)
    if not v.get("ok"): raise ValueError("base no íntegra: %s" % v.get("motivo"))
    with closing(sqlite3.connect("file:%s?mode=ro" % os.path.abspath(path).replace("\\", "/"), uri=True)) as c:
        c.isolation_level = None
        c.execute("BEGIN")   # UNA transacción de lectura: todas las tablas y la auditoría salen del mismo instante
        tablas = {}
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
            if EXCLUSIONES.get(t, 0) is None: continue
            excl = set(EXCLUSIONES.get(t) or [])
            cols = [r[1] for r in c.execute('PRAGMA table_info("%s")' % t.replace('"', "")) if r[1] not in excl]
            q = 'SELECT %s FROM "%s"' % (",".join('"%s"' % x for x in cols), t.replace('"', ""))
            filas = sorted(_fila(cols, r) for r in c.execute(q))
            h = hashlib.sha256()
            h.update(json.dumps(cols).encode())
            for f in filas: h.update(hashlib.sha256(f.encode()).digest())
            tablas[t] = {"n": len(filas), "sha256": h.hexdigest(), "columnas": cols}
        hs = [r[0] for r in c.execute("SELECT hash FROM audit ORDER BY seq")]
        c.execute("COMMIT")
    despues = _cabeza(path)
    if not (antes == despues == (len(hs), hs[-1] if hs else "")):
        raise ValueError("la base cambió durante el corte (¿escritura no congelada?): repetir con el servicio en solo lectura")
    return {"version": VERSION, "tablas": tablas, "exclusiones": {k: v for k, v in EXCLUSIONES.items()},
            "auditoria": {"filas": len(hs), "cabeza": hs[-1] if hs else None, "sha256_cadena": hashlib.sha256("".join(hs).encode()).hexdigest()}}


def _mac(m, clave):
    cuerpo = json.dumps({k: v for k, v in m.items() if k != "mac"}, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(clave, cuerpo, hashlib.sha256).hexdigest()


def _clave(texto):
    b = bytes.fromhex(texto.strip())
    if len(b) < 32: raise ValueError("la clave del manifiesto debe tener al menos 32 bytes")
    return b


def leer_clave(ruta):
    """Lee la clave HMAC solo si el fichero es PRIVADO: no enlace simbólico, del usuario actual y sin acceso de grupo/otros (POSIX) o ACL privada (Windows)."""
    st = os.lstat(ruta)
    import stat as _st
    if _st.S_ISLNK(st.st_mode) or not _st.S_ISREG(st.st_mode): raise ValueError("la clave debe ser un fichero normal (no un enlace)")
    if os.name == "nt":
        from tools import respaldo_remoto as RR
        try: RR.exigir_acl(ruta)
        except SystemExit as e: raise ValueError(str(e))
    else:
        if st.st_uid != os.getuid(): raise ValueError("la clave pertenece a otro usuario")
        if st.st_mode & 0o077: raise ValueError("la clave es accesible a otros usuarios (%o): chmod 600" % _st.S_IMODE(st.st_mode))
    with open(ruta, encoding="ascii") as f: return _clave(f.read())


def escribir_privado(ruta, texto):
    """Crea el fichero de forma exclusiva (nunca sobrescribe) con 0600 desde el primer byte; en Windows se exige ACL privada y, si no, se elimina."""
    if os.name == "nt": f = open(ruta, "x", encoding="utf-8")
    else: f = os.fdopen(os.open(ruta, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8")
    with f: f.write(texto)
    if os.name == "nt":
        from tools import respaldo_remoto as RR
        try: RR.exigir_acl(ruta)
        except SystemExit as e:
            os.remove(ruta); raise ValueError(str(e))


def firmar(path, clave):
    m = huella(path); m["mac"] = _mac(m, clave); return m


def comprobar_manifiesto(m, clave):
    if not isinstance(m, dict) or m.get("version") != VERSION or not isinstance(m.get("mac"), str): raise ValueError("manifiesto inválido")
    if not hmac.compare_digest(m["mac"], _mac(m, clave)): raise ValueError("manifiesto no auténtico (MAC no coincide)")


def verificar(m, destino, permitir_sesiones=False, post_apertura=False):
    """Compara un manifiesto YA autenticado con la base de destino. Devuelve {ok, problemas, ...} sin datos."""
    problemas = []
    try: d = huella(destino)
    except ValueError as e: return {"ok": False, "problemas": [str(e)]}
    for t in sorted(set(m["tablas"]) | set(d["tablas"])):
        if post_apertura and t in POSTERIOR_A_APERTURA: continue
        a, b = m["tablas"].get(t), d["tablas"].get(t)
        if a is None or b is None: problemas.append("la tabla %s solo existe en %s" % (t, "el destino" if a is None else "el corte")); continue
        if a["n"] != b["n"]: problemas.append("recuento distinto en %s (%s → %s)" % (t, a["n"], b["n"]))
        elif a["sha256"] != b["sha256"]: problemas.append("CONTENIDO distinto en %s con el mismo recuento (huella no coincide)" % t)
    ma, da = m["auditoria"], d["auditoria"]
    posteriores = da["filas"] - ma["filas"]
    if posteriores < 0: problemas.append("el destino tiene MENOS filas de auditoría que el corte")
    else:
        with closing(sqlite3.connect("file:%s?mode=ro" % os.path.abspath(destino).replace("\\", "/"), uri=True)) as c:
            hs = [r[0] for r in c.execute("SELECT hash FROM audit ORDER BY seq")]
        pref = hs[:ma["filas"]]
        if (pref[-1] if pref else None) != ma["cabeza"] or hashlib.sha256("".join(pref).encode()).hexdigest() != ma["sha256_cadena"]:
            problemas.append("el historial de auditoría del destino no contiene el del corte como prefijo")
    with closing(sqlite3.connect("file:%s?mode=ro" % os.path.abspath(destino).replace("\\", "/"), uri=True)) as c:
        ses = c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    if ses and not permitir_sesiones: problemas.append("el destino contiene sesiones (%d)" % ses)
    return {"ok": not problemas, "problemas": problemas, "auditoria_posterior_al_corte": max(posteriores, 0), "sesiones": ses}


def comparar(origen, destino):
    """Compatibilidad: origen y destino locales (sin manifiesto firmado); mismas reglas de contenido."""
    try: m = huella(origen)
    except ValueError as e: return {"ok": False, "problemas": ["ORIGEN: %s" % e]}
    r = verificar(m, destino); return r


def main(argv):
    import argparse
    p = argparse.ArgumentParser(); sp = p.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("manifiesto"); a.add_argument("--db", required=True); a.add_argument("--clave", required=True); a.add_argument("--salida", required=True)
    b = sp.add_parser("verificar"); b.add_argument("--manifiesto", required=True); b.add_argument("--clave", required=True); b.add_argument("--db", required=True); b.add_argument("--post-apertura", action="store_true", help="tras abrir el servicio nuevo y rotar credenciales: admite sesiones nuevas y telemetría propia del entorno nuevo")
    x = p.parse_args(argv)
    try:
        clave = leer_clave(x.clave)
        if x.cmd == "manifiesto":
            m = firmar(x.db, clave)
            escribir_privado(x.salida, json.dumps(m, indent=1, sort_keys=True))
            print(json.dumps({"ok": True, "tablas": len(m["tablas"]), "filas_auditoria": m["auditoria"]["filas"]})); return 0
        m = json.load(open(x.manifiesto, encoding="utf-8")); comprobar_manifiesto(m, clave)
        r = verificar(m, x.db, x.post_apertura, x.post_apertura); print(json.dumps(r, ensure_ascii=False, indent=1)); return 0 if r["ok"] else 1
    except (ValueError, OSError, json.JSONDecodeError, SystemExit) as e:
        print(json.dumps({"ok": False, "problemas": [type(e).__name__ + ": " + str(e)[:120]]})); return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
