"""Comparación ORIGEN → DESTINO de una migración (solo lectura; sin red; imprime recuentos y huellas, nunca contenidos ni secretos).
Uso: python tools/verificar_migracion.py ORIGEN.db DESTINO.db  → código 0 solo si: integridad SQLite OK, cadena de auditoría íntegra, 0 sesiones en el destino,
mismos recuentos por tabla (salvo sessions) y misma cabeza de la cadena de auditoría. Cualquier diferencia = posible pérdida silenciosa: NO cerrar el servicio antiguo."""
import hashlib, json, os, sqlite3, sys
from contextlib import closing
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend import respaldo100 as RB


def resumen(path):
    v = RB.verificar(path)
    if not v.get("ok"): return {"ok": False, "motivo": v.get("motivo")}
    with closing(sqlite3.connect("file:%s?mode=ro" % os.path.abspath(path).replace("\\", "/"), uri=True)) as c:
        tablas = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        n = {t: c.execute('SELECT COUNT(*) FROM "%s"' % t.replace('"', '')).fetchone()[0] for t in tablas}
        cabeza = c.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
    return {"ok": True, "filas_auditoria": v["filas_auditoria"], "recuentos": n, "cabeza_auditoria": cabeza[0] if cabeza else None, "sesiones": n.get("sessions", 0)}


def comparar(origen, destino):
    a, b = resumen(origen), resumen(destino); problemas = []
    if not a["ok"]: problemas.append("ORIGEN no íntegro")
    if not b["ok"]: problemas.append("DESTINO no íntegro")
    if not problemas:
        if b["sesiones"] != 0: problemas.append("el destino contiene sesiones heredadas")
        for t in sorted(set(a["recuentos"]) | set(b["recuentos"])):
            if t != "sessions" and a["recuentos"].get(t) != b["recuentos"].get(t): problemas.append("recuento distinto en la tabla %s (%s → %s)" % (t, a["recuentos"].get(t), b["recuentos"].get(t)))
        if a["cabeza_auditoria"] != b["cabeza_auditoria"]: problemas.append("la cabeza de la cadena de auditoría difiere")
    return {"ok": not problemas, "problemas": problemas, "origen": {k: a.get(k) for k in ("filas_auditoria", "sesiones")}, "destino": {k: b.get(k) for k in ("filas_auditoria", "sesiones")}}


if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit("uso: verificar_migracion.py ORIGEN.db DESTINO.db")
    r = comparar(sys.argv[1], sys.argv[2]); print(json.dumps(r, ensure_ascii=False, indent=1)); sys.exit(0 if r["ok"] else 1)
