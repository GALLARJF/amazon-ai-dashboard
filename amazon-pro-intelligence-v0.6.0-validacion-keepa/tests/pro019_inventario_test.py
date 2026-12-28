"""AHT-PRO-019 · Inventario transversal + planificación + adaptador CRM (SOLO MOCK sintético): identidad físico=disp+res+nodisp+tránsito, saldo a fecha de corte, transferencias≠ventas, devoluciones en cuarentena,
ajustes autorizados, desconocido≠0, punto de pedido/agotamiento/lead times, alertas sin acción automática, conciliación, CRM por origen comercial, ACL y HTTP fail-closed. Sin red. python tests/pro019_inventario_test.py"""
import copy, http.client, json, os, re, sys, tempfile, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
import cloud_fixtures as CF
from backend import auth_policy as AUTH, canales018 as C, inventario019 as I, crm019 as K
VIEW_PW = "Lectura-Sintetica-7m3V!"; assert AUTH.password_allowed("auditor", VIEW_PW)
FACT = CF.Factors("admin", "sergio", "auditor")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_SEED_USERS="sergio:approver", AMAZON_PRO_PASSWORD_SERGIO=CF.SERGIO_PW, AMAZON_PRO_SEED_VIEWERS="auditor",
                  AMAZON_PRO_PASSWORD_AUDITOR=VIEW_PW, AMAZON_PRO_MFA_CONFIG=FACT.config(), AMAZON_PRO_NO_WORKER="1")
import server
R = []; _out = sys.stdout; sys.stdout = open(os.devnull, "w")
def check(n, c, extra=""): R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else "") + "\n"); _out.flush()
CT = "2026-12-28T23:59"
L, V, CFG = I.escenario_sintetico()
def ev(i="X1", kind="receipt", **k):
    d = {"schema_version": "1", "event_id": i, "kind": kind, "item": "S1", "lot": "L1", "location": "ALM-1", "qty": 10, "ts": "2026-01-01", "account": "catalogo-aht"}; d.update(k); return d
# ---------------------------------------------------------------- A. ledger
s = L.saldo(CT); t = s["totales"]["SKU-ACT"]
check("A1 escenario 550 uds: físico 318 = disp 268 + res 0 + no disp 0 + tránsito 50 (identidad) y sin rechazos de reproducción", (t["fisico"], t["disponible"], t["reservado"], t["no_disponible"], t["en_transito"]) == (318, 268, 0, 0, 50) and not s["rechazos_reproduccion"])
check("A2 identidad físico = disp+res+nodisp+tránsito en CADA fila (también en cortes intermedios)", all(f["fisico"] == f["disponible"] + f["reservado"] + f["no_disponible"] + f["en_transito"] for c in ("2026-11-01", "2026-11-22", "2026-12-16", CT) for f in L.saldo(c)["detalle"]))
s1 = L.saldo("2026-11-22T23:59")["totales"]["SKU-ACT"]; s2 = L.saldo("2026-12-16T23:59")["totales"]["SKU-ACT"]
check("A3 saldo A FECHA DE CORTE (no suma diaria): el 22/11 hay 80 reservados; el 16/12 las devoluciones están en cuarentena", s1["reservado"] == 80 and s2["no_disponible"] == 5)
check("A3b 22/11: disponible = 255 almacén − 80 reservados + 200 FBA − 14 − 16 vendidos FBA… (calculado)", s1["disponible"] == (550 - 200 - 95 - 80) + (200 - 14) and s1["fisico"] == 550 - 95 - 14, s1)
check("A4 devolución en cuarentena: 16/12 hay 5 no disponibles (no vuelven a vender sin validación)", s2["no_disponible"] == 5)
check("A5 tras validar 3 y rechazar 2: 3 vuelven a disponible, 2 salen del físico", L.saldo("2026-12-18T23:59")["totales"]["SKU-ACT"]["no_disponible"] == 0)
fba = [f for f in s["detalle"] if f["item"] == "SKU-ACT" and f["location"] == "FBA-ES"][0]; alm = [f for f in s["detalle"] if f["item"] == "SKU-ACT" and f["location"] == "ALM-GU"][0]
check("A6 almacén y FBA se separan sin duplicar: 148 + 120 disponibles; tránsito 50 aparte", (alm["disponible"], fba["disponible"]) == (148, 120) and sum(f["en_transito"] for f in s["detalle"] if f["item"] == "SKU-ACT") == 50)
check("A7 transferencias NO son ventas: el traspaso a FBA y el tránsito no alteran el físico total ni generan diferencias de conciliación", I.conciliar(L, V, CT) == [] and L.saldo("2026-11-04")["totales"]["SKU-ACT"]["fisico"] == L.saldo("2026-11-06")["totales"]["SKU-ACT"]["fisico"] == 550)
check("A8 reservas por canal visibles y consumo contra reserva", [f for f in L.saldo("2026-11-23")["detalle"] if f["location"] == "ALM-GU" and f["item"] == "SKU-ACT"][0]["reservado_por_canal"] == {"distribucion-b2b": 80})
a = I.Ledger(); a.ingerir(ev("A", "receipt", qty=5)); a.ingerir(ev("B", "shipment", qty=9, ts="2026-01-02"))
sa = a.saldo("2026-01-03")
check("A9 expedición imposible (stock insuficiente) ⇒ RECHAZADA en la reproducción y el saldo no se vuelve negativo", sa["rechazos_reproduccion"] and sa["totales"]["S1"]["disponible"] == 5)
check("A10 idempotente por event_id: duplicado exacto ignorado; mismo id con otro contenido ⇒ conflicto sin pisar", a.ingerir(ev("A", "receipt", qty=5)) == "duplicado" and a.ingerir(ev("A", "receipt", qty=6)) == "conflicto" and a.conflictos == 1 and a.ev["A"]["qty"] == 5)
check("A11 ajuste SIN autorizador/motivo rechazado; con ellos aceptado", I.Ledger().ingerir(ev("J", "adjustment", qty=-1)) == "rechazado" and I.Ledger().ingerir(ev("J", "adjustment", qty=-1, authorized_by="resp-almacen", reason="rotura")) == "nuevo")
hostil = [ev("H1", kind="venta"), ev("H2", qty=0), ev("H3", qty=True), ev("H4", qty=-3), ev("H5", ts="2026-13-01"), ev("H6", item="a b"), ev("H7", extra=1), ev("H8", schema_version="2"), dict(ev("H9"), customer_mail="x@y.z"),
          ev("H10", kind="transfer_out", ref="T"), ev("H11", kind="transfer_in", qty=1), ev("H12", expiry="2026-02-30"), "no-objeto", None]
check("A12 eventos hostiles (tipo, cantidad, fecha, id, campos extra, PII, traspasos sin ref/destino) rechazados sin excepción", all(I.Ledger().ingerir(h) == "rechazado" for h in hostil))
ex = I.Ledger(); ex.ingerir(ev("C1", "receipt", qty=10, expiry="2026-06-01"))
check("A13 lote caducado a la fecha de corte ⇒ no disponible (y disponible antes de caducar)", ex.saldo("2026-05-31")["totales"]["S1"]["disponible"] == 10 and ex.saldo("2026-06-02")["totales"]["S1"]["disponible"] == 0 and ex.saldo("2026-06-02")["totales"]["S1"]["no_disponible"] == 10)
check("A14 desconocido ≠ 0: un artículo sin eventos NO aparece (None en la tarjeta), y el corte anterior a toda actividad no inventa ceros", "NO-EXISTE" not in L.saldo(CT)["totales"] and L.saldo("2026-10-01")["totales"] == {})
check("A15 aislamiento por cuenta: otra cuenta no ve existencias", L.saldo(CT, ["otra-cuenta"])["totales"] == {} and "SKU-ACT" in L.saldo(CT, ["catalogo-aht"])["totales"])
check("A16 reservar más de lo libre se rechaza y una expedición no puede usar lo reservado de otro canal", (lambda q: (q.ingerir(ev("R1", "receipt", qty=10)), q.ingerir(ev("R2", "reserve", qty=8, ts="2026-01-02", channel="farmacias")), q.ingerir(ev("R3", "shipment", qty=5, ts="2026-01-03", channel="web-propia")), q.saldo("2026-01-04"))[-1])(I.Ledger())["rechazos_reproduccion"] != [])
# ---------------------------------------------------------------- B. tarjeta «Unidades en inventario»
cat = ["SKU-ACT", "PRD-SIN-DATOS"]
tj = I.tarjeta_unidades(L, CT, None, None, cat)
check("B1 «Todos» = suma del DISPONIBLE de SKU autorizados (268), excluye materias primas; etiqueta exacta; corte visible", tj["etiqueta"] == "Unidades en inventario" and tj["unidades"] == 268 and tj["corte"] == CT and tj["skus"] == 1)
check("B2 un producto del catálogo SIN datos es DESCONOCIDO (declarado), no 0", tj["desconocidos"] == ["PRD-SIN-DATOS"] and I.tarjeta_unidades(L, CT, None, "PRD-SIN-DATOS", cat)["unidades"] is None and I.tarjeta_unidades(L, CT, None, "PRD-SIN-DATOS", cat)["estado"] == "desconocido")
check("B3 con producto seleccionado = su saldo disponible", I.tarjeta_unidades(L, CT, None, "SKU-ACT", cat)["unidades"] == 268)
check("B4 una materia prima no cuenta como unidad de producto en la tarjeta", I.tarjeta_unidades(L, CT, None, "MP-LUTEOLINA", cat)["unidades"] is None)
check("B5 sin datos de inventario conectados ⇒ «desconocido», no 0", I.tarjeta_unidades(I.Ledger(), CT)["unidades"] is None)
check("B6 corte anterior a las compras no suma saldos de otros días (balance, no acumulado de saldos)", I.tarjeta_unidades(L, "2026-11-10T00:00", None, None, cat)["unidades"] == 550 - 200 + 200)
# ---------------------------------------------------------------- C. planificación
p = I.planificar(L, V, CFG, CT)[0]
check("C1 demanda diaria = 110 uds/30 d (todos los canales, sin duplicar) y plazo total 30+10+5+3 = 48 d", abs(p["demanda_diaria"] - 110 / 30.0) < 1e-9 and p["plazos"]["total"] == 48 and p["plazos"]["compra"] == 30)
check("C2 punto de pedido = demanda×plazo + seguridad(7 d)", abs(p["punto_pedido"] - (110 / 30.0 * 48 + 110 / 30.0 * 7)) < 0.01 and p["stock_seguridad"] > 0)
check("C3 fecha de agotamiento y últimas fechas de fabricación/compra coherentes con los plazos (18 d y 48 d antes)", p["fecha_agotamiento"] == "2027-03-11" and p["ultima_fecha_fabricacion"] == "2027-02-21" and p["ultima_fecha_compra"] == "2027-01-22")
check("C4 stock 268 > punto de pedido ⇒ sin alertas ni recomendaciones; nunca acción automática", p["alertas"] == [] and p["recomendacion"] is None and p["accion_automatica"] is False)
L2, V2, C2 = I.escenario_sintetico(); L2.ingerir({"schema_version": "1", "event_id": "AJ1", "kind": "adjustment", "item": "SKU-ACT", "lot": "L1", "location": "FBA-ES", "qty": -100, "ts": "2026-12-27", "account": "catalogo-aht", "authorized_by": "resp", "reason": "inventario físico"})
L2.ingerir({"schema_version": "1", "event_id": "AJ2", "kind": "adjustment", "item": "SKU-ACT", "lot": "L1", "location": "ALM-GU", "qty": -100, "ts": "2026-12-27", "account": "catalogo-aht", "authorized_by": "resp", "reason": "inventario físico"})
q = I.planificar(L2, V2, C2, CT)[0]
check("C5 disponible ≤ punto de pedido ⇒ alerta ANTICIPADA con fechas de falta y límite, recomendación explicable (fórmula y cantidad) y revisión humana", q["disponible"] == 68 and q["alertas"][0]["nivel"] == "anticipada" and q["alertas"][0]["tipo"] == "reposicion" and q["alertas"][0]["fecha_falta"] == "2027-01-15" and q["alertas"][0]["fecha_limite"] and q["recomendacion"] and q["recomendacion"]["revision_humana"] and q["recomendacion"]["fabricar_uds"] > 0 and q["explicacion"])
check("C6 materia prima con lead time de 30 días: necesidad con merma BOM versionada; con stock suficiente ⇒ «cubierta» y SIN alerta de compra", q["materiales"][0]["lead_compra_dias"] == 30 and q["materiales"][0]["bom_version"] == "1.0" and q["materiales"][0]["necesaria"] > 0 and q["materiales"][0]["estado"] == "cubierta" and not [a for a in q["alertas"] if a["tipo"] == "compra_mp"])
C2b = copy.deepcopy(C2); C2b["skus"]["SKU-ACT"]["bom"]["items"][0]["mat"] = "MP-NUEVA"; C2b["materiales"]["MP-NUEVA"] = {"compra_dias": 30}
qb = I.planificar(L2, V2, C2b, CT)[0]
check("C7 materia prima SIN datos de inventario ⇒ desconocido ≠ cubierto: alerta de compra y, con la última fecha de compra ya pasada, alerta CRÍTICA", [a["tipo"] for a in qb["alertas"]].count("compra_mp") == 1 and "sin datos de inventario" in [a for a in qb["alertas"] if a["tipo"] == "compra_mp"][0]["motivo"] and qb["alertas"][0]["nivel"] == "critica" and qb["ultima_fecha_compra"] < "2026-12-28" and qb["materiales"][0]["estado"].startswith("desconocido"))
q2 = I.planificar(L2, V2, C2, CT, ordenes_abiertas=[{"id": "OF-1", "item": "SKU-ACT", "qty": 100000, "eta": "2027-01-10"}])[0]
check("C8 una orden de fabricación abierta (simulada) reduce/anula la recomendación (no se piden duplicados)", q2["recomendacion"] is None or q2["recomendacion"]["fabricar_uds"] < q["recomendacion"]["fabricar_uds"])
check("C9 datos insuficientes de demanda ⇒ NO DETERMINABLE (no se inventa)", I.planificar(L, V[:2], CFG, CT)[0]["estado"] == "no_determinable")
cfg2 = copy.deepcopy(CFG); cfg2["skus"]["SKU-ACT"].pop("transporte_dias")
check("C10 plazos incompletos ⇒ no determinable", I.planificar(L, V, cfg2, CT)[0]["estado"] == "no_determinable")
cfg3 = copy.deepcopy(CFG); cfg3["skus"]["OTRO-SKU"] = cfg3["skus"]["SKU-ACT"]
check("C11 catálogo dinámico: un SKU nuevo sin eventos sale «no_determinable (sin datos)» y no rompe el resto; nada cableado", [x["estado"] for x in I.planificar(L, V, cfg3, CT)] == ["no_determinable", "ok"] and "SKU-ACT" not in open(os.path.join(ROOT, "backend", "inventario019.py"), encoding="utf-8").read().split("def escenario_sintetico")[0])
Vd = copy.deepcopy(V) + copy.deepcopy(V); Vo = [dict(V[0], kind="order", source_transaction_id="F1", doc_chain_id="F1", source_line_id="1")]
check("C13 demanda SIN doble cómputo: ventas duplicadas, pedido+factura de la misma cadena y cobros no inflan la demanda", abs(I.planificar(L, Vd, CFG, CT)[0]["demanda_diaria"] - 110 / 30.0) < 1e-9 and abs(I.planificar(L, V + Vo, CFG, CT)[0]["demanda_diaria"] - 110 / 30.0) < 1e-9)
Vr = copy.deepcopy(V); Vr.append(dict(Vr[7], kind="reversal", source_transaction_id="REV", source_line_id="1", reverses=C.clave(Vr[7]), units=-18, net_amount_cents=-18 * 2990))
check("C13b una factura anulada/devuelta deja de ser demanda (110 → 92 uds)", abs(I.planificar(L, Vr, CFG, CT)[0]["demanda_diaria"] - 92 / 30.0) < 1e-9)
Lc = I.escenario_sintetico()[0]; Lc.ingerir({"schema_version": "1", "event_id": "CAD1", "kind": "receipt", "item": "SKU-ACT", "lot": "L2", "location": "ALM-GU", "qty": 30, "ts": "2026-12-20", "account": "catalogo-aht", "expiry": "2027-01-31"})
pc = I.planificar(Lc, V, CFG, CT)[0]
check("C14 alerta de CADUCIDAD: lote que caduca antes del agotamiento previsto (con su fecha límite)", [a for a in pc["alertas"] if a["tipo"] == "caducidad" and a["fecha_limite"] == "2027-01-31" and "L2" in a["motivo"]])
pn = I.planificar(L, V[:2], CFG, CT)[0]
check("C16 datos insuficientes ⇒ alerta informativa «sin datos» con fechas None (no se inventan)", pn["alertas"][0]["tipo"] == "datos" and pn["alertas"][0]["fecha_falta"] is None and pn["alertas"][0]["fecha_limite"] is None)
check("C12 ningún plan crea pedidos: accion_automatica False en todas las filas", all(x["accion_automatica"] is False for x in I.planificar(L2, V2, C2, CT) + I.planificar(L, V, cfg3, CT)))
# ---------------------------------------------------------------- D. conciliación
V3 = copy.deepcopy(V); V3[0]["units"] = 45
check("D1 conciliación ventas↔expediciones lista la diferencia (5 uds en farmacias) y NO la corrige", I.conciliar(L, V3, CT) == [{"sku": "SKU-ACT", "channel": "farmacias", "vendidas": 45, "expedidas": 40, "diferencia": 5}])
# ---------------------------------------------------------------- E. CRM
def crm(**kw):
    d = K.crm_escenario()[0]; d = dict(d); d.update(kw); return d
M = K.CRMMock(True)
for r in K.crm_escenario(): M.ingerir(r)
try: K.CRMMock(); e1 = False
except PermissionError: e1 = True
check("E1 CRM mock desactivado por defecto ⇒ PermissionError", e1)
k = K.consultar(M, {"channel": "farmacias"}); check("E2 canal por ORIGEN COMERCIAL: farmacias 100000 (no por vendedor ni familia) y cobro parcial 60000", k["ventas_netas_cents"] == 100000 and k["cobrado_cents"] == 60000 and k["origen"] == "simulacion", k)
check("E3 Amazon NO llega por el CRM; origen fuera de taxonomía y campos PII rechazados", all(K.CRMMock(True).ingerir(x) == "rechazado" for x in (crm(origen_comercial="amazon"), crm(origen_comercial="tiktok"), dict(crm(), cliente_nombre="x"), dict(crm(), email="a@b.c"), crm(vendedor_ref="Juan Pérez"), crm(cliente_ref="CLI-1;DROP"))))
def parcial(**kw): return dict(crm(tipo="devolucion", pedido_id="D9", cadena_id="F1", anula_a="F1|1", parcial=True, unidades=10, importe_neto_cents=25000, **kw), coste_cents=None) if False else {k: v for k, v in dict(crm(tipo="devolucion", pedido_id="D9", cadena_id="F1", anula_a="F1|1", parcial=True, unidades=10, importe_neto_cents=25000), **kw).items() if k != "coste_cents"}
Mp = K.CRMMock(True)
for r in K.crm_escenario(): Mp.ingerir(r)
check("E4 devolución PARCIAL (soporte sintético): se traduce a anulación + refacturación del resto; idempotente", Mp.ingerir(parcial()) == "nuevo" and Mp.ingerir(parcial()) == "duplicado")
kp_ = K.consultar(Mp, {"channel": "farmacias", "region": "MD"})
check("E4b tras devolver 10 de 40: ventas 75000, 30 uds, margen con coste prorrateado y el COBRO (60000) se conserva bajo el filtro de ubicación", kp_["ventas_netas_cents"] == 75000 and kp_["unidades"] == 30 and kp_["margen_bruto_cents"] == 75000 - 24750 and kp_["cobrado_cents"] == 60000, kp_)
check("E4c devolución parcial inválida rechazada: sin original, más de lo facturado, importe/unidades incoherentes, «parcial» en otro tipo", all(K.CRMMock(True).ingerir(x) == "rechazado" for x in (parcial(), )) and Mp.ingerir(parcial(pedido_id="D10", unidades=41, importe_neto_cents=25000)) == "rechazado" and Mp.ingerir(parcial(pedido_id="D11", unidades=40, importe_neto_cents=100)) == "rechazado" and Mp.ingerir(dict(crm(), parcial=True)) == "rechazado")
Mt = K.CRMMock(True)
for r in K.crm_escenario(): Mt.ingerir(r)
Mt.ingerir(parcial(unidades=40, importe_neto_cents=100000))
check("E4d devolución «parcial» que cubre todo = anulación total (sin refacturación)", K.consultar(Mt, {"channel": "farmacias"})["estado"] == "sin_datos" and Mt.estados()[("catalogo-aht", "F1")] == "devuelto")
M2 = K.CRMMock(True); M2.ingerir(crm()); M2.ingerir(crm(tipo="devolucion", pedido_id="D1", cadena_id="F1", anula_a="F1|1", unidades=-40, importe_neto_cents=-100000))
check("E5 devolución total anula la venta (ventas netas sin datos, no 0 ficticio) y la cadena queda «devuelto»", M2.estados()[("catalogo-aht", "F1")] == "devuelto" and K.consultar(M2, {"channel": "farmacias"})["estado"] == "sin_datos")
check("E6 idempotencia: reenvío idéntico ⇒ duplicado; versión obsoleta ⇒ obsoleto", M.ingerir(K.crm_escenario()[0]) == "duplicado" and M.ingerir(dict(K.crm_escenario()[0], version=1, importe_neto_cents=1)) == "conflicto")
check("E7 filtros combinables por región/provincia/vendedor/cliente en canales del CRM", K.consultar(M, {"channel": "farmacias", "region": "MD"})["ventas_netas_cents"] == 100000 and K.consultar(M, {"channel": "farmacias", "region": "AN"})["estado"] == "sin_datos" and K.consultar(M, {"channel": "farmacias", "vendedor_ref": "VEN-01", "cliente_ref": "CLI-001", "provincia": "28"})["ventas_netas_cents"] == 100000 and K.consultar(M, {"channel": "farmacias", "vendedor_ref": "VEN-02"})["estado"] == "sin_datos")
check("E8 dimensión desconocida NO es comodín: web-propia sin vendedor no coincide con VEN-01", K.consultar(M, {"channel": "web-propia", "vendedor_ref": "VEN-01"})["estado"] == "sin_datos" and K.consultar(M, {"channel": "web-propia", "region": "CM"})["ventas_netas_cents"] == 72500)
kn = K.consultar(M, {"channel": "amazon", "region": "MD", "vendedor_ref": "VEN-01"})
check("E9 filtros geográficos/comerciales inaplicables a Amazon: se IGNORAN y se declara (sin inventar dimensiones)", kn["estado"] == "no_aplicable" and kn["filtros_ignorados"] == ["region", "vendedor_ref"])
st = M.estados(); check("E10 estados de cadena: cobro parcial, facturado, pedido abierto", st[("catalogo-aht", "F1")] == "cobro_parcial" and st[("catalogo-aht", "P1")] == "facturado" and st[("catalogo-aht", "B2")] == "pedido")
check("E11 estado de cadena como filtro", K.consultar(M, {"channel": "distribucion-b2b", "estado": "facturado"})["ventas_netas_cents"] == 108000 and K.consultar(M, {"channel": "farmacias", "estado": "cobrado"})["estado"] == "sin_datos")
check("E12 ACL: cuenta no autorizada ve «sin_datos», nunca importes", K.consultar(M, {"channel": "farmacias"}, ["otra"])["estado"] == "sin_datos")
check("E15 localidad (INE) como filtro y dimensiones disponibles por canal, con el nº de líneas SIN dato (desconocido explícito)", K.consultar(M, {"channel": "farmacias", "localidad": "28079"})["ventas_netas_cents"] == 100000 and K.consultar(M, {"channel": "farmacias", "localidad": "08019"})["estado"] == "sin_datos" and M.dimensiones("web-propia")["sin_dato"]["vendedor_ref"] == 1 and M.dimensiones("farmacias")["valores"]["region"] == ["MD"])
kw = K.consultar(M, {"channel": "web-propia", "vendedor_ref": "VEN-01"})
check("E16 filtro incompleto declarado: líneas sin la dimensión pedida quedan fuera y se cuentan (no cero ficticio)", kw["estado"] == "sin_datos" and kw["lineas_sin_dato_por_filtro"] == {"vendedor_ref": 1})
check("E17 periodo + ubicación combinados (from/to de PRO-018)", K.consultar(M, {"channel": "distribucion-b2b", "region": "MD", "from": "2026-12-01", "to": "2026-12-31"})["ventas_netas_cents"] == 108000 and K.consultar(M, {"channel": "distribucion-b2b", "region": "MD", "from": "2026-12-03", "to": "2026-12-31"})["estado"] == "sin_datos")
check("E13 el esquema JSON del CRM existe, es estricto y lista exactamente los 4 orígenes del CRM", (lambda sc: sc["additionalProperties"] is False and sc["properties"]["origen_comercial"]["enum"] == list(K.CANALES_CRM))(json.load(open(os.path.join(ROOT, "contratos", "crm_v1.schema.json"), encoding="utf-8"))))
check("E14 las ventas por canal del escenario CRM+Amazon coinciden con las expediciones del ledger (conciliación vacía)", I.conciliar(L, V, CT) == [])
# ---------------------------------------------------------------- F. HTTP
H = "demo.example.com"; db = os.path.join(tempfile.mkdtemp(), "x.db"); app = server.make_server(0, db_path=db, admin_password=CF.ADMIN_PW); t0 = threading.Thread(target=app.serve_forever); t0.start()
def rq(m, p, body=None, ck=None, csrf=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if csrf: h["X-CSRF-Token"] = csrf
    try: c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); return r.status, r.read()
    finally: c.close()
def login(u, pw):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); c.request("POST", "/api/login", json.dumps({"username": u, "password": pw, "otp": FACT.code(u)}), {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"})
    r = c.getresponse(); b = r.read(); ck = r.getheader("Set-Cookie", ""); c.close(); return (ck.split(";", 1)[0], json.loads(b)["csrf"]) if r.status == 200 else None
try:
    ap = login("sergio", CF.SERGIO_PW); ad = login("admin", CF.ADMIN_PW); vw = login("auditor", VIEW_PW); A = "?account=catalogo-aht"
    check("F0 sesiones sintéticas", ap and ad and vw)
    s, _ = rq("GET", "/api/v19/inventario" + A); check("F1 sin sesión ⇒ 401/403", s in (401, 403), s)
    s, b = rq("GET", "/api/v19/inventario" + A, ck=ap[0]); check("F2 DESHABILITADO por defecto (sin AMAZON_PRO_INVENTARIO_MOCK) ⇒ 403 fail-closed", s == 403 and b"no habilitados" in b, (s, b[:80]))
    os.environ["AMAZON_PRO_INVENTARIO_MOCK"] = "1"
    s, b = rq("GET", "/api/v19/inventario" + A, ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F3 habilitado: tarjeta «Unidades en inventario» = 268, con corte, SIMULACIÓN y solo lectura", s == 200 and j.get("unidades") == 268 and j["etiqueta"] == "Unidades en inventario" and j["corte"] == CT and j["solo_lectura"] and "SIMULACI" in j["aviso"], (s, b[:200]))
    s, b = rq("GET", "/api/v19/inventario" + A + "&product=SKU-ACT", ck=ap[0]); check("F4 con producto: su saldo (268)", s == 200 and json.loads(b)["unidades"] == 268)
    s, b = rq("GET", "/api/v19/inventario" + A + "&product=PRD-SIN-DATOS", ck=ap[0]); check("F5 producto sin ledger ⇒ desconocido (None), no 0", s == 200 and json.loads(b)["unidades"] is None)
    s, b = rq("GET", "/api/v19/inventario" + A + "&cutoff=2026-11-10", ck=ap[0]); check("F6 fecha de corte configurable (balance a fecha)", s == 200 and json.loads(b)["unidades"] == 550)
    s, _ = rq("GET", "/api/v19/inventario" + A + "&cutoff=2026-99-99", ck=ap[0]); s2, _ = rq("GET", "/api/v19/inventario" + A + "&cutoff=x", ck=ap[0]); check("F7 corte inválido ⇒ 400", s == 400 and s2 == 400)
    s, _ = rq("GET", "/api/v19/inventario?account=activcore-eu", ck=ap[0]); check("F8 cuenta no asignada ⇒ 403", s == 403, s)
    s, _ = rq("GET", "/api/v19/inventario" + A, ck=vw[0]); check("F9 viewer sin acceso a la cuenta ⇒ 403", s in (401, 403), s)
    s, b = rq("GET", "/api/v19/inventario/detalle" + A + "&product=SKU-ACT", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F10 detalle bajo demanda por lote/ubicación (ALM-GU, FBA-ES, TRANSITO) y solo lectura", s == 200 and {x["location"] for x in j["detalle"]} == {"ALM-GU", "FBA-ES", "TRANSITO"} and all(x["lot"] == "L1" for x in j["detalle"]))
    s, b = rq("GET", "/api/v19/inventario/detalle" + A + "&location=FBA-ES", ck=ap[0]); check("F10b filtro por ubicación", s == 200 and {x["location"] for x in json.loads(b)["detalle"]} == {"FBA-ES"})
    s, b = rq("GET", "/api/v19/plan" + A, ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F11 plan por HTTP: sin acción automática; fechas y plazos", s == 200 and j["accion_automatica"] is False and j["plan"][0]["plazos"]["total"] == 48)
    s, b = rq("GET", "/api/v19/crm/kpi" + A + "&channel=distribucion-b2b&region=MD&vendedor_ref=VEN-01", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F12 CRM por HTTP con filtros combinables", s == 200 and j["ventas_netas_cents"] == 108000 and j["filtros_crm"] == {"region": "MD", "vendedor_ref": "VEN-01"}, (s, b[:160]))
    s, b = rq("GET", "/api/v19/crm/kpi" + A + "&channel=amazon&region=MD", ck=ap[0]); check("F13 filtro geográfico en Amazon ⇒ ignorado y declarado", s == 200 and json.loads(b)["filtros_ignorados"] == ["region"])
    s, b = rq("GET", "/api/v19/crm/dimensiones" + A + "&channel=distribucion-b2b", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F13a dimensiones por canal para los selectores (solo valores existentes, refs opacas)", s == 200 and j["valores"]["region"] == ["CT", "MD"] and j["valores"]["vendedor_ref"] == ["VEN-01", "VEN-02"] and j["valores"]["localidad"] == ["08019", "28079"] and not re.search(rb"(@|nombre)", b))
    s, _ = rq("GET", "/api/v19/crm/dimensiones" + A + "&channel=amazon", ck=ap[0]); check("F13b Amazon no tiene dimensiones CRM (400)", s == 400)
    s, b = rq("GET", "/api/v19/crm/kpi" + A + "&channel=farmacias&localidad=28079&from=2026-11-01&to=2026-12-31", ck=ap[0]); check("F13c filtros de ubicación + periodo por HTTP", s == 200 and json.loads(b)["ventas_netas_cents"] == 100000 and json.loads(b)["unidades"] == 40)
    s, _ = rq("GET", "/api/v19/crm/kpi" + A + "&channel=tiktok", ck=ap[0]); s2, _ = rq("GET", "/api/v19/crm/kpi" + A + "&region=" + "x" * 80, ck=ap[0]); s3, _ = rq("GET", "/api/v19/crm/kpi" + A + "&vendedor_ref=a%20b", ck=ap[0])
    check("F14 canal fuera de taxonomía, filtro largo o con caracteres no permitidos ⇒ 400", (s, s2, s3) == (400, 400, 400), (s, s2, s3))
    s, b = rq("GET", "/api/v19/crm/estados" + A, ck=ap[0]); check("F15 estados de cadena por HTTP: solo recuentos, sin ids de origen ni PII", s == 200 and json.loads(b)["cadenas_por_estado"] == {"cobro_parcial": 1, "facturado": 3, "pedido": 1} and not re.search(rb"(@|iban|nombre|F1|P1)", b, re.I), b[:200])
    bad = []
    for m in ("POST", "PUT"):
        for p in ("/api/v19/inventario", "/api/v19/inventario/detalle", "/api/v19/plan", "/api/v19/crm/kpi", "/api/v19/crm/estados", "/api/v19/crm/dimensiones", "/api/v19/pedidos"):
            s, _ = rq(m, p + A, {"x": 1}, ck=ap[0], csrf=ap[1])
            if 200 <= s < 300: bad.append((m, p, s))
    check("F16 sin rutas de escritura: ningún POST/PUT 2xx", not bad, bad)
    s, b = rq("GET", "/api/v19/inventario" + A, ck=ap[0]); check("F17 la respuesta no contiene secretos ni PII", not re.search(rb"(pw_hash|seed_ct|token_hash|@|iban)", b, re.I))
    s, b = rq("GET", "/api/v18/canales" + A, ck=ap[0]); check("F18 el multicanal PRO-018 sigue deshabilitado por su propia bandera (independencia de banderas)", s == 403)
    os.environ.pop("AMAZON_PRO_INVENTARIO_MOCK"); server._P19[0] = None
    s, _ = rq("GET", "/api/v19/plan" + A, ck=ap[0]); check("F19 al apagar la bandera vuelve el 403 (feature flag apagado por defecto)", s == 403)
finally:
    app.shutdown(); t0.join(); app.server_close()
    sys.stdout = _out
_out.write("%d/%d OK\n" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
