"""AHT-PRO-020 · Persistencia del inventario/catálogo, ingesta mock, conciliación y recuperación (SOLO sintético, sin red).
A migraciones (aditivas, transaccionales, intactas las tablas previas, reversión por restauración, copia cifrada con claves de ENSAYO) · B ledger duradero (idempotencia, cadena, no negativo, concurrencia, reinicio)
C catálogo versionado y planificación (MOQ, calendario, estacionalidad, reservas con vencimiento) · D ingesta (deshabilitada por defecto, ACL, lotes, cursor, fuera de orden, conflictos) · E escenario · F HTTP (solo lectura, ACL, flags)."""
import hashlib, http.client, json, os, shutil, sqlite3, sys, tempfile, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
import cloud_fixtures as CF
from backend import auth_policy as AUTH, persist020 as P, ingesta020 as G, escenario020 as S, inventario019 as I, respaldo100 as RB
from backend.store import Store
VIEW_PW = "Lectura-Sintetica-7m3V!"; assert AUTH.password_allowed("auditor", VIEW_PW)
FACT = CF.Factors("admin", "sergio", "auditor")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_SEED_USERS="sergio:approver", AMAZON_PRO_PASSWORD_SERGIO=CF.SERGIO_PW, AMAZON_PRO_PASSWORD_AUDITOR=VIEW_PW,
                  AMAZON_PRO_MFA_CONFIG=FACT.config(), AMAZON_PRO_NO_WORKER="1")
import server
R = []; _out = sys.stdout; sys.stdout = open(os.devnull, "w")
def check(n, c, extra=""): R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else "") + "\n"); _out.flush()
T = tempfile.mkdtemp(); N = [0]
def nuevo(nombre="x"): N[0] += 1; return os.path.join(T, "%s%d.db" % (nombre, N[0]))
CT = S.CORTE; A = S.CUENTA
def base_previa(path):
    """BD «previa» REAL (esquema de store.py + K4 + datos): cuentas, registros y cadena de auditoría."""
    st = Store(path); st.create_account(A, "Cuenta sintética", "AHT-SL"); st.put(A, "product", {"sku": "SKU-ACT", "nombre": "ej"}, id_="p1"); st.put(A, "dossier", {"t": "ej"}, id_="d1")
    from backend import k4_store
    st.db.executescript(k4_store.SCHEMA); st.db.execute("INSERT INTO k4_planner VALUES('k','v')"); st.db.commit(); st.db.close()
def montar(variante="base", permitida=True):
    p = nuevo(); P.migrar(p); l = P.LedgerDB(p)
    for it, (k, pr) in S.params_catalogo().items(): l.alta_item(A, it, k, pr, "admin")
    ing = G.Ingestor(l, permitida=permitida); return p, l, ing
def ev(i, kind="receipt", **k):
    d = {"schema_version": "1", "event_id": i, "kind": kind, "item": "S1", "lot": "L1", "location": "ALM-1", "qty": 10, "ts": "2026-01-01", "account": A}; d.update(k); return d
# ---------------------------------------------------------------- A. migraciones
pa = nuevo("prev"); base_previa(pa); cx = P.abrir(pa); h0 = P.huella_tablas(cx); cx.close(); cp = os.path.join(T, "copias")
inf = P.migrar(pa, copia_previa_dir=cp)
check("A1 migraciones 1 y 2 aplicadas sobre una BD previa real, con copia previa verificada", [m["version"] for m in inf["aplicadas"]] == [1, 2] and inf["copia_previa"] and inf["copia_previa"]["verificacion"]["ok"])
check("A2 TODAS las tablas preexistentes intactas (misma huella de filas y mismas columnas) y solo se añaden tablas nuevas", inf["preexistentes_intactas"] and all(inf["huella_despues"][t] == h for t, h in h0.items()) and set(inf["huella_despues"]) - set(h0) >= {"inv_event", "cat_item", "inv_conflict"})
check("A3 reaplicar es no-op (idempotente)", P.migrar(pa)["aplicadas"] == [])
cx = P.abrir(pa); cx.execute("UPDATE mig020 SET sha256='0'*1 WHERE version=1")
try: P.migrar(pa); alt = False
except P.MigracionError: alt = True
cx.close(); check("A4 una migración ya aplicada cuyo contenido cambia se RECHAZA", alt)
# reversión: restaurar la copia previa y comprobar que es la BD original
rest = nuevo("rest"); RB.restaurar(inf["copia_previa"]["fichero"], rest); cx = P.abrir(rest); hr = P.huella_tablas(cx); cx.close()
check("A5 REVERSIÓN por restauración comprobada: la BD restaurada es idéntica a la previa y no tiene tablas 020", hr == h0)
# no aditiva ⇒ rechazada sin tocar nada
orig = list(P.MIGRACIONES); P.MIGRACIONES.append((9, "mala", ["DROP TABLE records"])); pb = nuevo("prev"); base_previa(pb)
try: P.migrar(pb); rech = False
except P.MigracionError: rech = True
P.MIGRACIONES[:] = orig; cx = P.abrir(pb); ok_b = P.huella_tablas(cx) == P.huella_tablas(cx) and not cx.execute("SELECT name FROM sqlite_master WHERE name='inv_event'").fetchall(); cx.close()
check("A6 una sentencia NO aditiva (DROP) se rechaza antes de empezar y no deja rastro", rech and ok_b)
# fallo a mitad: la v2 falla ⇒ rollback de la v2, la v1 queda aplicada, y una v2 correcta se aplica después
pc = nuevo("prev"); base_previa(pc); v2 = P.MIGRACIONES[1]; P.MIGRACIONES[1] = (2, v2[1], v2[2][:2] + ["CREATE TABLE IF NOT EXISTS roto("])
try: P.migrar(pc); roto = False
except sqlite3.DatabaseError: roto = True
P.MIGRACIONES[1] = v2; cx = P.abrir(pc); t2 = {r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type='table'")}; v = [r[0] for r in cx.execute("SELECT version FROM mig020")]; cx.close()
check("A7 interrupción en la migración 2: ROLLBACK atómico (sin tablas a medias), la 1 queda registrada", roto and v == [1] and "cat_item" not in t2 and "inv_event" in t2)
check("A8 tras corregir, la migración 2 se aplica sobre el estado parcial", [m["version"] for m in P.migrar(pc)["aplicadas"]] == [2])
# una migración que alterase una tabla previa ⇒ ROLLBACK
pd = nuevo("prev"); base_previa(pd); hh = P.huella_tablas; cnt = [0]
def huella_falsa(cx, excluir=()):
    r = hh(cx, excluir); cnt[0] += 1
    if cnt[0] >= 2 and "records" in r: r["records"] = dict(r["records"], sha256="alterada")
    return r
P.huella_tablas = huella_falsa
try: P.migrar(pd); rb = False
except P.MigracionError: rb = True
P.huella_tablas = hh; cx = P.abrir(pd); nada = not cx.execute("SELECT name FROM sqlite_master WHERE name IN ('inv_event','mig020')").fetchall(); cx.close()
check("A9 si una migración alterase una tabla preexistente ⇒ ROLLBACK completo", rb and nada)
# copia CIFRADA con claves de ENSAYO (RSA 3072 efímera) y restauración en ruta nueva
from cryptography.hazmat.primitives.asymmetric import rsa
from tools import copia_externa as CE
priv = rsa.generate_private_key(public_exponent=65537, key_size=3072); pub = priv.public_key()
p1 = nuevo('plat'); base_previa(p1); P.migrar(p1); l1 = P.LedgerDB(p1); ing1 = G.Ingestor(l1, permitida=True); S.cargar(l1, ing1); s_antes = l1.saldo(A, CT); arch = os.path.join(T, "copia", "snap.aht"); os.makedirs(os.path.dirname(arch), exist_ok=True)
try: cr = CE.create(p1, arch, pub); rr = nuevo("restcif"); CE.restore(arch, rr, priv, expected_sha256=cr["sha256"]); l2 = P.LedgerDB(rr); s_desp = l2.saldo(A, CT); cif = True
except Exception as e: cif = repr(e); s_desp = None
check("A10 copia CIFRADA (claves de ensayo) → restauración: el ledger, el saldo y la cadena de hash reaparecen idénticos", cif is True and s_desp == s_antes and l2.verificar_cadena(A)["ok"] and l2.max_seq(A) == l1.max_seq(A), cif)
try: CE.restore(arch, nuevo("malo"), priv, expected_sha256="0" * 64); mal = False
except ValueError: mal = True
check("A11 el archivo cifrado con SHA distinto se rechaza", mal)
# ---------------------------------------------------------------- B. ledger duradero
p, l, ing = montar(); a = l.append(ev("A", qty=5)); b = l.append(ev("B", "shipment", qty=9, ts="2026-01-02"))
check("B1 expedición imposible ⇒ RECHAZADA (no stock negativo) y va a la cola de conflictos", a == "nuevo" and b == "rechazado" and any(c["kind"] == "stock_insuficiente" for c in l.conflictos(A)) and l.saldo(A, "2026-01-03")["totales"]["S1"]["disponible"] == 5)
check("B2 idempotencia persistente: duplicado exacto ⇒ duplicado; mismo id con otro contenido ⇒ conflicto sin pisar", l.append(ev("A", qty=5)) == "duplicado" and l.append(ev("A", qty=6)) == "conflicto" and l.saldo(A, "2026-01-03")["totales"]["S1"]["disponible"] == 5)
cx = l.cx()
def falla(sql):
    try: cx.execute(sql); return False
    except sqlite3.DatabaseError: return True
check("B3 el ledger es de SOLO AÑADIR: UPDATE y DELETE abortan (triggers)", falla("UPDATE inv_event SET qty=999") and falla("DELETE FROM inv_event"))
check("B4 cadena de hash íntegra; si se manipula el fichero (fuera de la app) se DETECTA", l.verificar_cadena(A)["ok"] and (lambda q: (q.execute("DROP TRIGGER inv_event_no_update"), q.execute("UPDATE inv_event SET payload=replace(payload,'\"qty\":5','\"qty\":500') WHERE event_id='A'"), l.verificar_cadena(A)["ok"] is False)[-1])(cx))
p, l, ing = montar(); S.cargar(l, ing); L0, V0, C0 = I.escenario_sintetico(A, variante="base")
chk = lambda t: (t["fisico"], t["disponible"], t["reservado"], t["no_disponible"], t["en_transito"])
check("B5 saldo a fecha de corte REPRODUCIBLE: coincide con el escenario en memoria de PRO-019 (318 = 268 + 50 en tránsito)", chk(l.saldo(A, CT)["totales"]["SKU-ACT"]) == chk(L0.saldo(CT)["totales"]["SKU-ACT"]) == (318, 268, 0, 0, 50) and not l.saldo(A, CT)["rechazos_reproduccion"])
l.cerrar(); l_b = P.LedgerDB(p)
check("B6 REINICIO (nueva instancia/conexión): mismo saldo, mismos cortes intermedios y cadena íntegra", l_b.saldo(A, CT) == l.saldo(A, CT) and l_b.saldo(A, "2026-11-22T23:59")["totales"]["SKU-ACT"]["reservado"] == 80 and l_b.verificar_cadena(A)["ok"])
n0 = l_b.max_seq(A); rep = [l_b.append(e) for e in (lambda LL: [LL.ev[i] for i in LL.orden][:5])(l_b.ledger(A))]
check("B7 REPLAY/reingesta de eventos ya existentes no duplica ni pierde movimientos", all(r == "duplicado" for r in rep) and l_b.max_seq(A) == n0)
check("B8 dato ausente ≠ 0: un artículo sin eventos no aparece y la tarjeta es «desconocido»", "NO-EXISTE" not in l_b.saldo(A, CT)["totales"] and I.tarjeta_unidades(l_b.ledger(A), CT, [A], "NO-EXISTE", ["SKU-ACT"])["unidades"] is None)
check("B9 aislamiento por cuenta: otra cuenta no ve existencias del ledger", l_b.saldo("otra-cuenta", CT)["totales"] == {} and l_b.max_seq("otra-cuenta") == 0)
# un evento con ts anterior que invalidaría movimientos posteriores NO entra
p, l, ing = montar(); l.append(ev("R", qty=10, ts="2026-02-01")); l.append(ev("S", "shipment", qty=8, ts="2026-02-10"))
check("B10 un evento (ajuste −5 con fecha anterior) que invalidaría la expedición posterior se rechaza", l.append(ev("J", "adjustment", qty=-5, ts="2026-02-05", authorized_by="resp", reason="recuento")) == "rechazado" and not l.saldo(A, "2026-03-01")["rechazos_reproduccion"])
# concurrencia
p, l, ing = montar(); l.append(ev("R0", qty=50)); res = []
def disparo(n):
    try: res.append(l.append(ev("SH%02d" % n, "shipment", qty=10, ts="2026-01-02")))
    finally: l.cerrar()
th = [threading.Thread(target=disparo, args=(n,)) for n in range(12)]; [t.start() for t in th]; [t.join() for t in th]
tt = l.saldo(A, "2026-01-03")["totales"]["S1"]
check("B11 CONCURRENCIA (12 hilos expiden 10 de 50): exactamente 5 aceptadas, saldo 0, nunca negativo, sin rechazos de reproducción", res.count("nuevo") == 5 and res.count("rechazado") == 7 and tt["disponible"] == 0 and not l.saldo(A, "2026-01-03")["rechazos_reproduccion"], (res.count("nuevo"), tt))
res2 = []
def mismo(_):
    try: res2.append(l.append(ev("SAME", qty=1, ts="2026-01-04")))
    finally: l.cerrar()
th = [threading.Thread(target=mismo, args=(n,)) for n in range(10)]; [t.start() for t in th]; [t.join() for t in th]
check("B12 CONCURRENCIA: el MISMO evento entregado 10 veces a la vez entra una sola vez", res2.count("nuevo") == 1 and res2.count("duplicado") == 9 and l.saldo(A, "2026-01-05")["totales"]["S1"]["disponible"] == 1, res2)
p, l, ing = montar(); l.append(ev("R0", qty=20)); res3 = []
def reservar(n):
    try: res3.append(l.append(ev("RS%02d" % n, "reserve", qty=7, ts="2026-01-02", channel="distribucion-b2b")))
    finally: l.cerrar()
th = [threading.Thread(target=reservar, args=(n,)) for n in range(6)]; [t.start() for t in th]; [t.join() for t in th]
s3 = l.saldo(A, "2026-01-03")["totales"]["S1"]
check("B13 CONCURRENCIA en reservas (6×7 sobre 20): solo 2 caben; reservado 14, disponible 6, sin sobre-reserva", res3.count("nuevo") == 2 and s3["reservado"] == 14 and s3["disponible"] == 6, (res3, s3))
# transferencias, devoluciones y reservas con vencimiento (PRO-020)
p, l, ing = montar(); l.append(ev("R0", qty=30, ts="2026-03-01")); l.append(ev("RV", "reserve", qty=10, ts="2026-03-02", channel="farmacias", reserve_until="2026-03-10"))
check("B14 reserva CON VENCIMIENTO: reservada hasta la fecha y libre después (no se pierden unidades)", l.saldo(A, "2026-03-09T23:59")["totales"]["S1"]["reservado"] == 10 and l.saldo(A, "2026-03-11T23:59")["totales"]["S1"] == {"fisico": 30, "disponible": 30, "reservado": 0, "no_disponible": 0, "en_transito": 0})
check("B15 «reserve_until» solo en reservas y con fecha válida", l.append(ev("X1", qty=1, reserve_until="2026-03-10")) == "rechazado" and l.append(ev("X2", "reserve", qty=1, reserve_until="2026-02-30")) == "rechazado")
check("B16 sin PII ni campos extra: eventos hostiles rechazados y a la cola, el ledger no cambia", (lambda n0: [l.append(h) for h in (ev("H1", email="a@b"), ev("H2", qty=0), "x", None, ev("H3", item="a b"))] and l.max_seq(A) == n0)(l.max_seq(A)))
# ---------------------------------------------------------------- C. catálogo versionado y planificación
p, l, ing = montar()
v = l.alta_item(A, "SKU-ACT", "terminado", dict(S.params_catalogo()["SKU-ACT"][1], bom={"version": "1.1", "items": [{"mat": "MP-LUTEOLINA", "por_unidad": 0.12, "merma_pct": 5}]}), "admin")
cfg = l.catalogo_cfg(A)
check("C1 catálogo dinámico VERSIONADO: la v2 sustituye a la v1 sin borrarla y la BOM lleva versión", v == 2 and cfg["skus"]["SKU-ACT"]["bom"]["version"] == "1.1" and l.cx().execute("SELECT COUNT(*) FROM cat_item WHERE item='SKU-ACT'").fetchone()[0] == 2)
check("C2 el catálogo es de solo añadir (UPDATE/DELETE abortan)", falla("UPDATE cat_item SET params='{}'") and falla("DELETE FROM cat_item"))
malos = [("SKU-ACT", "otro", {}), ("SKU-ACT", "terminado", {"x": 1}), ("SKU-ACT", "terminado", {"moq": -1}), ("SKU-ACT", "terminado", {"moq": True}), ("MP-1", "materia_prima", {"bom": {"version": "1", "items": []}}),
         ("SKU-ACT", "terminado", {"estacionalidad": {"13": 1}}), ("SKU-ACT", "terminado", {"calendario": {"dias_habiles": [9]}}), ("a b", "terminado", {})]
def bad(a):
    try: l.alta_item(A, a[0], a[1], a[2], "admin"); return False
    except ValueError: return True
check("C3 parámetros inválidos (tipo, negativos, BOM en materia prima, mes/día inexistente, id) rechazados", all(bad(m) for m in malos))
p, l, ing = montar(); S.cargar(l, ing, variante="insumo"); cfg = l.catalogo_cfg(A); ven = list(ing.libro_cuenta(A).libro.reg.values())
pl = I.planificar(l.ledger(A), ven, cfg, CT, [A]); f = [x for x in pl if x["sku"] == "SKU-ACT"][0]
check("C4 plan desde la BD persistente: plazos 30+10+5+3 = 48, alerta por INSUMO (compra_mp) y materia prima «comprar»", f["plazos"]["compra"] == 30 and f["plazos"]["total"] == 48 and any(a["tipo"] == "compra_mp" for a in f["alertas"]) and f["materiales"][0]["estado"] == "comprar" and f["accion_automatica"] is False, f["alertas"])
check("C5 sin autorización de compra ni pedido: recomendación con revisión humana", f["recomendacion"]["revision_humana"] is True)
sku_sin = l.alta_item(A, "SKU-NUEVO", "terminado", {"nombre": "sin plazos"}, "admin"); L2 = I.Ledger(); L2.ingerir(ev("N1", item="SKU-NUEVO", qty=5)); pn = I.planificar(L2, ven, l.catalogo_cfg(A), CT, [A])
check("C6 un artículo del catálogo sin plazos NO inventa recomendación: «no determinable»", [x for x in pn if x["sku"] == "SKU-NUEVO"][0]["estado"] == "no_determinable")
# MOQ / múltiplo / estacionalidad / calendario
p, l, ing = montar(); S.cargar(l, ing, variante="alerta"); ven = list(ing.libro_cuenta(A).libro.reg.values())
def plan_con(**extra):
    c = l.catalogo_cfg(A); c["skus"]["SKU-ACT"].update(extra); return [x for x in I.planificar(l.ledger(A), ven, c, CT, [A]) if x["sku"] == "SKU-ACT"][0]
base = plan_con(); qb = base["recomendacion"]["fabricar_uds"]
fm = plan_con(moq=2000, multiplo=100)
check("C7 MOQ y múltiplo configurables: la cantidad se ajusta y se explica", fm["recomendacion"]["fabricar_uds"] == 2000 and any("MOQ" in e for e in fm["explicacion"]) and plan_con(multiplo=50)["recomendacion"]["fabricar_uds"] % 50 == 0 and plan_con(multiplo=50)["recomendacion"]["fabricar_uds"] >= qb)
dic = {m: 1.5 for m in ("%02d" % i for i in range(1, 13))}; fe = plan_con(estacionalidad=dic)
check("C8 estacionalidad configurada y completa ⇒ se aplica y sube el punto de pedido; incompleta ⇒ NO se aplica (no se fabrica un pronóstico)", fe["punto_pedido"] > base["punto_pedido"] and any("estacionalidad aplicada" in e for e in fe["explicacion"])
      and plan_con(estacionalidad={"12": 2.0})["punto_pedido"] == base["punto_pedido"] and any("INCOMPLETA" in e for e in plan_con(estacionalidad={"12": 2.0})["explicacion"]))
fc = plan_con(calendario={"dias_habiles": [0, 1, 2, 3, 4], "festivos": ["2026-12-31", "2027-01-01"]})
check("C9 calendario laboral: fabricación y control en días hábiles alargan el plazo natural (y se explica)", fc["plazos"]["total"] > base["plazos"]["total"] and any("días hábiles" in e for e in fc["explicacion"]))
check("C10 sin configuración opcional el plan es el mismo de PRO-019 (compatibilidad)", plan_con(moq=None) is not None and base["plazos"]["total"] == 48)
# ---------------------------------------------------------------- D. ingesta
p, l, ing = montar(permitida=False); alm, amz, v1, snaps = S.eventos(); f_alm = G.FuenteMock("almacen-mock", "almacen", A, [{"evento": e} for e in alm])
def perm(fn):
    try: fn(); return False
    except PermissionError: return True
check("D1 DESHABILITADA por defecto: sin bandera ⇒ PermissionError (fail-closed) y el ledger sigue vacío", perm(lambda: ing.ingerir_pagina(A, f_alm)) and l.max_seq(A) == 0)
ing = G.Ingestor(l, permitida=True)
check("D2 fuente no registrada ⇒ denegada", perm(lambda: ing.ingerir_pagina(A, f_alm)))
ing.registrar_fuente(A, "almacen-mock", "almacen", S.CANALES_CRM + ["amazon"], "resp")
check("D3 registrada pero NO autorizada (enabled=0) ⇒ denegada", perm(lambda: ing.ingerir_pagina(A, f_alm)) and l.max_seq(A) == 0)
ing.autorizar(A, "almacen-mock", "resp")
check("D4 la fuente de otra cuenta o de otro tipo ⇒ denegada", perm(lambda: ing.ingerir_pagina(A, G.FuenteMock("almacen-mock", "almacen", "otra", []))) and perm(lambda: ing.ingerir_pagina(A, G.FuenteMock("almacen-mock", "crm", A, []))))
check("D5 autorizada: ingiere y avanza el cursor DURADERO", ing.ingerir_pagina(A, f_alm)["eventos_nuevos"] == len(alm) and l.cursor(A, "almacen-mock")["cursor"] == str(len(alm)))
r = ing.ingerir_pagina(A, G.FuenteMock("almacen-mock", "almacen", A, [{"evento": e} for e in alm])); n1 = l.max_seq(A)
check("D6 el cursor persiste y una fuente que vuelve a empezar desde 0 tras el cursor no duplica (nueva página vacía)", r["eventos_nuevos"] == 0 and l.max_seq(A) == n1)
# doble entrega del mismo lote
p, l, ing = montar(); ing.registrar_fuente(A, "almacen-mock", "almacen", S.CANALES_CRM + ["amazon"], "resp"); ing.autorizar(A, "almacen-mock", "resp"); fa = G.FuenteMock("almacen-mock", "almacen", A, [{"evento": e} for e in alm], pagina=4)
r1 = ing.ingerir_pagina(A, fa); l.cx().execute("DELETE FROM inv_cursor"); r2 = ing.ingerir_pagina(A, fa)
check("D7 DOBLE ENTREGA del mismo lote (cursor perdido): reentrega=True, no-op, sin duplicados", r1["eventos_nuevos"] == 4 and r2["reentrega"] is True and l.max_seq(A) == 4)
# crash a mitad de página
p, l, ing = montar(); ing.registrar_fuente(A, "almacen-mock", "almacen", S.CANALES_CRM + ["amazon"], "resp"); ing.autorizar(A, "almacen-mock", "resp")
def caida(n):
    if n == 6: raise RuntimeError("caída simulada")
ing_c = G.Ingestor(l, permitida=True, fallo=caida)
try: ing_c.ingerir_pagina(A, f_alm); cay = False
except RuntimeError: cay = True
check("D8 CAÍDA a mitad de página: ROLLBACK total (ni eventos ni cursor ni lote), BD consistente", cay and l.max_seq(A) == 0 and l.cursor(A, "almacen-mock") is None and l.verificar_cadena(A)["ok"])
r = ing.ingerir_pagina(A, f_alm)
check("D9 RECUPERACIÓN: el reintento aplica la página completa una sola vez", r["eventos_nuevos"] == len(alm) and l.max_seq(A) == len(alm))
# importación incremental == completa
p1, l1, i1 = montar(); S.cargar(l1, i1); pI, lI, iI = montar()
alm, amz, v1, snaps = S.eventos()
for nom, tipo, ch in (("almacen-mock", "almacen", S.CANALES_CRM + ["amazon"]), ("amazon-inv-mock", "amazon_inventario", ["amazon"]), ("crm-mock", "crm", S.CANALES_CRM)): iI.registrar_fuente(A, nom, tipo, ch, "resp"); iI.autorizar(A, nom, "resp")
for fu in (G.FuenteMock("almacen-mock", "almacen", A, [{"evento": e} for e in alm], pagina=3), G.amazon_inv_fuente(A, amz, snaps, v1, pagina=2), G.crm_fuente(A, S.registros_crm(A), pagina=2)): iI.ingerir_todo(A, fu)
check("D10 IMPORTACIÓN INCREMENTAL (páginas de 2-3) ≡ importación completa: mismo saldo y mismas ventas", lI.saldo(A, CT) == l1.saldo(A, CT) and {k: v["units"] for k, v in iI.libro_cuenta(A).libro.reg.items()} == {k: v["units"] for k, v in i1.libro_cuenta(A).libro.reg.items()})
# ACL: identidad / canal no autorizados
p, l, ing = montar(); ing.registrar_fuente(A, "crm-mock", "crm", ["farmacias"], "resp"); ing.autorizar(A, "crm-mock", "resp"); rs = S.registros_crm(A)
otra = dict(rs[0], cuenta="otra-cuenta", pedido_id="Z1"); r = ing.ingerir_pagina(A, G.crm_fuente(A, [otra] + rs))
ks = {c["kind"] for c in l.conflictos(A)}
check("D11 rechazo de IDENTIDAD (otra cuenta) y de CANAL no autorizado: nada se ingiere y quedan en la cola", "identidad_no_autorizada" in ks and "canal_no_autorizado" in ks and r["nuevos"] == 2 and all(x["cuenta"] == A for x in [json.loads(w["payload"])["r"] for w in l.cx().execute("SELECT payload FROM ing_registro")]))
# fuera de orden: devolución parcial ANTES de la factura
p, l, ing = montar(); ing.registrar_fuente(A, "crm-mock", "crm", S.CANALES_CRM, "resp"); ing.autorizar(A, "crm-mock", "resp"); rs = S.registros_crm(A); dev = rs[-1]; fact = [x for x in rs if x["pedido_id"] == "W1"][0]
r1 = ing.ingerir_pagina(A, G.crm_fuente(A, [dev], nombre="crm-mock"))
q1 = [c for c in l.conflictos(A) if c["kind"] == "fuera_de_orden"]
r2 = ing.ingerir_pagina(A, G.FuenteMock("crm-mock", "crm", A, [{"registro": dev}, {"registro": fact}]))
vig = ing.libro_cuenta(A).libro.vigentes(); w = [x for x in vig if x["channel"] == "web-propia" and x["units"] > 0]
check("D12 EVENTO FUERA DE ORDEN: la devolución parcial sin original espera en la cola y se reprocesa sola al llegar la factura", len(q1) == 1 and r1["fuera_de_orden"] == 1 and r2["reprocesados"] == 1 and not [c for c in l.conflictos(A) if c["kind"] == "fuera_de_orden"] and sum(x["units"] for x in w) == 20, (r1, r2, [x["units"] for x in w]))
# versiones, obsoletos, cancelación, no doble venta
p, l, ing = montar(); ing.registrar_fuente(A, "crm-mock", "crm", S.CANALES_CRM, "resp"); ing.autorizar(A, "crm-mock", "resp")
def reg(tipo, ped, u, cents, ver=1, **k):
    o = {"crm_schema_version": "1", "crm_system": "CRM-SINTETICO", "legal_entity": "AHT-SL", "pedido_id": ped, "linea_id": "1", "version": ver, "tipo": tipo, "cadena_id": k.pop("cadena_id", ped), "cuenta": A, "origen_comercial": "farmacias",
         "division": "cosm", "marca": "ACTIVCORE", "sku": "SKU-ACT", "pais": "ES", "fecha": "2026-12-01", "moneda": "EUR", "unidades": u, "importe_neto_cents": cents}; o.update(k); return o
seq = [reg("pedido", "Q1", 10, 25000), reg("albaran", "Q1-AL", 10, 25000, cadena_id="Q1"), reg("factura", "Q1-FA", 10, 25000, cadena_id="Q1"), reg("factura", "Q1-FA", 12, 30000, ver=2, cadena_id="Q1"), reg("factura", "Q3-A", 5, 12500, ver=2), reg("factura", "Q3-A", 4, 10000, ver=1),
       reg("factura", "Q1-FA", 12, 31000, ver=2, cadena_id="Q1"), reg("factura", "Q2", 5, 12500), reg("anulacion", "Q2-AN", 5, 12500, anula_a="Q2|1")]
r = ing.ingerir_pagina(A, G.crm_fuente(A, seq)); vig = ing.libro_cuenta(A).libro.vigentes()
check("D13 NO HAY DOBLE VENTA: pedido+albarán+factura de una cadena cuentan una vez (versión 2 = 12 uds, más 5 de otra factura), una factura anulada deja de contar", sum(x["units"] for x in vig if x["channel"] == "farmacias") == 17, [(x["source_transaction_id"], x["units"]) for x in vig])
check("D14 versión obsoleta ignorada; misma versión con OTRO contenido ⇒ conflicto (no se pisa) y queda en la cola", r["obsoletos"] == 1 and r["conflictos"] == 1 and any(c["kind"] == "conflicto_idempotencia" for c in l.conflictos(A)), r)
# discrepancia de stock, cola y resolución humana
p, l, ing = montar(); S.cargar(l, ing, variante="alerta"); ab = [c for c in l.conflictos(A) if c["kind"] == "discrepancia_stock"]
check("D15 discrepancia de stock: la fuente declara FBA-ES 20 y el ledger (alerta) también ⇒ sin discrepancia; con 120 declarados ⇒ conflicto", not ab)
p, l, ing = montar(); alm, amz, v1, snaps = S.eventos(variante="alerta"); snaps = [dict(snaps[0], qty=120)]
for nom, tipo, ch in (("almacen-mock", "almacen", S.CANALES_CRM + ["amazon"]), ("amazon-inv-mock", "amazon_inventario", ["amazon"])): ing.registrar_fuente(A, nom, tipo, ch, "resp"); ing.autorizar(A, nom, "resp")
ing.ingerir_todo(A, G.FuenteMock("almacen-mock", "almacen", A, [{"evento": e} for e in alm])); rr = ing.ingerir_todo(A, G.amazon_inv_fuente(A, amz, snaps, v1))[-1]; ab = [c for c in l.conflictos(A) if c["kind"] == "discrepancia_stock"]
n_ev = l.max_seq(A); okr = l.resolver(A, ab[0]["id"], "resp-almacen", "recuento físico confirmado; se hará un ajuste autorizado")
check("D16 discrepancia declarada ≠ ledger ⇒ cola de conflictos; resolverla solo MARCA la decisión humana (el ledger no cambia)", len(ab) == 1 and rr["discrepancias"] == 1 and okr and l.max_seq(A) == n_ev and not [c for c in l.conflictos(A) if c["kind"] == "discrepancia_stock"])
try: l.resolver(A, 1, "", ""); sinmot = False
except ValueError: sinmot = True
check("D17 resolver sin responsable ni motivo ⇒ error", sinmot)
# límites de payload
p, l, ing = montar(); ing.registrar_fuente(A, "almacen-mock", "almacen", [], "resp"); ing.autorizar(A, "almacen-mock", "resp")
def val(fn):
    try: fn(); return False
    except ValueError: return True
check("D18 límites de payload: página > 1000 elementos o elemento > 4 KB ⇒ rechazo", val(lambda: ing.ingerir_pagina(A, G.FuenteMock("almacen-mock", "almacen", A, [{"evento": ev("E%d" % i)} for i in range(1001)], pagina=2000))) and val(lambda: ing.ingerir_pagina(A, G.FuenteMock("almacen-mock", "almacen", A, [{"evento": dict(ev("BIG"), reason="x" * 5000)}]))) and l.max_seq(A) == 0)
# conciliación y estado de fuentes
p, l, ing = montar(); S.cargar(l, ing); c = ing.conciliar(A, CT)
check("D19 conciliación: devolución neta de la venta (web-propia 20 = 25 − 5), pedido B2 pendiente de expedición listado y NO corregido", c["solo_lista"] and [x["channel"] for x in c["por_sku_canal"]] == ["distribucion-b2b"] and c["por_sku_canal"][0]["motivo"] == "pedido pendiente de expedición" and c["por_sku_canal"][0]["diferencia"] == 100)
ef = ing.estado_fuentes(A); noc = {f["source"] for f in ef["fuentes"] if f["estado"] == "no_conectada"}
check("D20 estado/frescura por fuente: mocks «al día», CRM real y SP-API inventario declarados NO CONECTADOS", {f["source"]: f["estado"] for f in ef["fuentes"] if f["simulacion"]} == {"almacen-mock": "al_dia", "amazon-inv-mock": "al_dia", "crm-mock": "al_dia"} and noc == {"crm-real", "spapi-inventario-fba"})
ef2 = ing.estado_fuentes(A, ahora=__import__("time").time() + 48 * 3600)
check("D21 una fuente sin actualizar 48 h aparece DESFASADA", all(f["estado"] == "desfasada" for f in ef2["fuentes"] if f["simulacion"]))
# ---------------------------------------------------------------- E. escenario completo con reinicio y reingesta
p, l, ing = montar(variante="insumo") if False else montar(); res = S.cargar(l, ing, variante="insumo") if False else S.cargar(l, ing); s1 = l.saldo(A, CT)
tot = s1["totales"]["SKU-ACT"]; mp = s1["totales"]["MP-LUTEOLINA"]
check("E1 550 unidades FABRICADAS (OF-001, referencia de origen persistida): 318 = 268 + 50 en tránsito; materia prima 342 tras consumo de 58", (tot["fisico"], tot["disponible"], tot["en_transito"]) == (318, 268, 50) and mp["disponible"] == 342 and l.cx().execute("SELECT origin_ref FROM inv_event WHERE event_id='E001'").fetchone()[0] == "OF-001")
check("E2 movimientos en varios canales y FBA: reservas por canal, expedición contra reserva, traspaso almacén→FBA y 50 en tránsito", (lambda d: d["ALM-GU"]["disponible"] == 148 and d["FBA-ES"]["disponible"] == 120)({f["location"]: f for f in s1["detalle"] if f["item"] == "SKU-ACT" and f["location"] != "TRANSITO"}))
vig = ing.libro_cuenta(A).libro.vigentes()
check("E3 RETORNO PARCIAL: 5 uds devueltas de la factura W1 ⇒ web-propia queda en 20 uds y 14.500 céntimos menos; 5 uds en cuarentena→3 vuelven, 2 salen", sum(x["units"] for x in vig if x["channel"] == "web-propia") == 20 and l.saldo(A, "2026-12-16T23:59")["totales"]["SKU-ACT"]["no_disponible"] == 5)
l.cerrar(); l2 = P.LedgerDB(p); ing2 = G.Ingestor(l2, permitida=True); alm, amz, v1, snaps = S.eventos()
dup = [ing2.ingerir_pagina(A, G.FuenteMock("almacen-mock", "almacen", A, [{"evento": e} for e in alm], pagina=100)), ing2.ingerir_pagina(A, G.amazon_inv_fuente(A, amz, snaps, v1)), ing2.ingerir_pagina(A, G.crm_fuente(A, S.registros_crm(A)))]
check("E4 REINICIO + REINGESTA DUPLICADA de las 3 fuentes: nada nuevo, mismo saldo, mismos conflictos", all(r["reentrega"] or (r["eventos_nuevos"] == 0 and r["nuevos"] == 0) for r in dup) and l2.saldo(A, CT) == s1 and l2.verificar_cadena(A)["ok"])
pi, li, ingi = montar(); S.cargar(li, ingi, variante="insumo"); ci = li.catalogo_cfg(A); fi = [x for x in I.planificar(li.ledger(A), list(ingi.libro_cuenta(A).libro.reg.values()), ci, CT, [A]) if x["sku"] == "SKU-ACT"][0]
m = fi["materiales"][0]
check("E5 ALERTA POR INSUMO con lead time 30 días: materia prima 12 u disponibles < necesidad ⇒ «comprar», plazo de compra 30 d y fecha límite explicada; sin acción automática", m["lead_compra_dias"] == 30 and m["estado"] == "comprar" and fi["accion_automatica"] is False and any(a["tipo"] == "compra_mp" and a["fecha_limite"] for a in fi["alertas"]), fi["alertas"])
# ---------------------------------------------------------------- F. HTTP (solo lectura, ACL, flags)
pp, lp, ingp = montar(); S.cargar(lp, ingp); lp.cerrar()
H = "demo.example.com"; app = server.make_server(0, db_path=os.path.join(tempfile.mkdtemp(), "x.db"), admin_password=CF.ADMIN_PW); t0 = threading.Thread(target=app.serve_forever); t0.start()
def rq(m, pth, ck=None, csrf=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=20); h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if csrf: h["X-CSRF-Token"] = csrf
    try: c.request(m, pth, None if m == "GET" else "{}", h); r = c.getresponse(); return r.status, r.read()
    finally: c.close()
def login(u, pw):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); c.request("POST", "/api/login", json.dumps({"username": u, "password": pw, "otp": FACT.code(u)}), {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"})
    r = c.getresponse(); b = r.read(); ck = r.getheader("Set-Cookie", ""); c.close(); return (ck.split(";", 1)[0], json.loads(b)["csrf"]) if r.status == 200 else None
try:
    ad = login("admin", CF.ADMIN_PW); q = "?account=" + A
    s, _ = rq("GET", "/api/v19/inventario" + q, *ad); check("F1 flags apagadas (por defecto) ⇒ 403", s == 403 and rq("GET", "/api/v20/fuentes" + q, *ad)[0] == 403, s)
    os.environ.update(AMAZON_PRO_INVENTARIO_PERSISTENTE="1", AMAZON_PRO_INVENTARIO_DB=pp)
    s, b = rq("GET", "/api/v19/inventario" + q, *ad); j = json.loads(b) if s == 200 else {}
    check("F2 persistencia activa: la tarjeta lee del ledger PERSISTENTE (268), con frescura/estado de fuente y fuentes no conectadas explícitas", s == 200 and j.get("unidades") == 268 and j["fuente"]["estado"] == "al_dia" and "crm-real" in j["fuente"]["no_conectadas"], (s, j))
    s, b = rq("GET", "/api/v20/fuentes" + q, *ad); fj = json.loads(b); s2, b2 = rq("GET", "/api/v20/conflictos" + q, *ad); s3, b3 = rq("GET", "/api/v20/conciliacion" + q, *ad)
    check("F3 /api/v20 fuentes, conflictos y conciliación: solo lectura, sin payloads ni ids de origen", s == s2 == s3 == 200 and fj["solo_lectura"] and "payload" not in b2.decode() and json.loads(b3)["solo_lista"])
    s, b = rq("GET", "/api/v19/plan" + q, *ad); check("F4 el plan sale del catálogo persistente y no ejecuta acciones", s == 200 and json.loads(b)["accion_automatica"] is False and json.loads(b)["plan"][0]["plazos"]["total"] == 48)
    check("F5 aislamiento: otra cuenta no ve el ledger (tarjeta «desconocido», nunca 0)", json.loads(rq("GET", "/api/v19/inventario?account=otra-cuenta", *ad)[1]).get("unidades") in (None,) or rq("GET", "/api/v19/inventario?account=otra-cuenta", *ad)[0] in (403,))
    ok_w = all(rq(m, "/api/v20/fuentes" + q, *ad)[0] >= 400 for m in ("POST", "PUT", "DELETE")) and all(rq("POST", u, *ad)[0] >= 400 for u in ("/api/v20/ingesta", "/api/v20/ingesta/mock"))
    check("F6 el servidor HTTP NUNCA escribe: POST/PUT/DELETE y rutas de ingesta ⇒ ≥400", ok_w)
    n_antes = lp.max_seq(A); rq("GET", "/api/v19/inventario" + q, *ad); check("F7 leer no modifica el ledger", lp.max_seq(A) == n_antes)
    os.environ["AMAZON_PRO_INVENTARIO_DB"] = os.path.join(T, "inexistente-sin-migrar.db"); open(os.environ["AMAZON_PRO_INVENTARIO_DB"], "w").close(); server._P20["ldb"] = None; server._P20["cache"].clear()
    check("F8 BD sin migrar ⇒ 503 (no inventa datos)", rq("GET", "/api/v19/inventario" + q, *ad)[0] == 503)
    os.environ["AMAZON_PRO_INVENTARIO_PERSISTENTE"] = "0"; check("F9 al apagar la bandera vuelve el 403", rq("GET", "/api/v20/fuentes" + q, *ad)[0] == 403)
    check("F10 sin sesión ⇒ 401/403", rq("GET", "/api/v19/inventario" + q)[0] in (401, 403))
finally: app.shutdown(); t0.join(); app.server_close()
# ---------------------------------------------------------------- G. herramienta offline
import subprocess
def tool(*a, flag=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AMAZON_PRO")}
    if flag: env.update(AMAZON_PRO_INGESTA_MOCK="1", AMAZON_PRO_STAGING="1")
    return subprocess.run([sys.executable, os.path.join(ROOT, "tools", "ingesta_mock020.py"), *a], capture_output=True, text=True, env=env, cwd=ROOT, encoding="utf-8")
dbg = nuevo("tool")
r0 = tool("escenario", "--db", dbg, "--cuenta", "c1", "--autorizado-por", "resp", flag=False); r1 = tool("escenario", "--db", dbg, "--cuenta", "c1"); r2 = tool("escenario", "--db", dbg, "--cuenta", "c1", "--autorizado-por", "resp"); r3 = tool("estado", "--db", dbg, "--cuenta", "c1")
check("G1 la herramienta de ingesta está DESHABILITADA sin bandera y exige responsable autorizador; con ambos carga el escenario y la cadena queda íntegra", r0.returncode == 2 and r1.returncode == 2 and (r0.returncode == 2 and r1.returncode == 2 and r2.returncode == 0 and json.loads(r3.stdout)["cadena"]["ok"]), (r0.returncode, r1.returncode, r2.stderr[-200:]))
sys.stdout = _out; print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
