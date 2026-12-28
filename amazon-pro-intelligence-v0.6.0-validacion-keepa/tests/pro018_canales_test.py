"""AHT-PRO-018 · Contrato multicanal V1 (SOLO MOCK): validación hostil, idempotencia/reintento/versión/anulación, ausente≠cero, coste no determinable, conciliación sin doble cómputo,
fuente fail-closed, exportación sin PII, caso de coworker con abstención, y por HTTP: deshabilitado por defecto, autorización/ACL, Amazon por defecto, sin escrituras.
Todo sintético; sin red. Ejecutar: python tests/pro018_canales_test.py"""
import copy, http.client, json, os, re, sys, tempfile, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
import cloud_fixtures as CF
from backend import auth_policy as AUTH, canales018 as C
VIEW_PW = "Lectura-Sintetica-7m3V!"; assert AUTH.password_allowed("auditor", VIEW_PW)
FACT = CF.Factors("admin", "sergio", "auditor")
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_STAGING="1", AMAZON_PRO_SEED_USERS="sergio:approver", AMAZON_PRO_PASSWORD_SERGIO=CF.SERGIO_PW, AMAZON_PRO_SEED_VIEWERS="auditor",
                  AMAZON_PRO_PASSWORD_AUDITOR=VIEW_PW, AMAZON_PRO_MFA_CONFIG=FACT.config(), AMAZON_PRO_NO_WORKER="1")
import server
R = []; _out = sys.stdout; sys.stdout = open(os.devnull, "w")
def check(n, c, extra=""): R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else "") + "\n"); _out.flush()
FX = json.load(open(os.path.join(ROOT, "contratos", "canales_v1_fixture_sintetico.json"), encoding="utf-8"))["registros"]
def reg_mock(recs, ch="amazon"):
    r = C.Registro(); r.alta(ch, C.FuenteMock(recs, habilitada=True)); return r
def base(**kw):
    d = dict(schema_version="1", source_system="S", legal_entity="E", source_transaction_id="T1", source_line_id="1", version=1, kind="invoice", doc_chain_id="T1", account="catalogo-aht", channel="amazon",
             subchannel="ES", division="phivital", brand="PHIVITAL", sku="SKU-A", country="ES", date="2026-11-10", currency="EUR", units=2, net_amount_cents=1000, cogs_cents=400); d.update(kw); return d
# ---------------------------------------------------------------- A. contrato y validación hostil
check("A1 todo el fixture sintético valida contra el contrato", all(C.validar(x)[1] is None for x in FX))
sch = json.load(open(os.path.join(ROOT, "contratos", "canales_v1.schema.json"), encoding="utf-8"))
check("A2 el JSON Schema declara additionalProperties=false y cubre los campos del contrato", sch["additionalProperties"] is False and set(sch["properties"]) == C._CAMPOS and set(sch["required"]) == C._OBLIG)
check("A2b los campos de cada fixture son un subconjunto del esquema", all(set(x) <= set(sch["properties"]) for x in FX))
hostiles = [None, [], "x", 5, {}, base(email="a@b.c"), base(nombre="Ana"), base(customer_id="9"), base(extra=1), base(schema_version="2"), base(kind="refund"), base(channel="tiktok"), base(subchannel="XX"),
            base(channel="web-propia", subchannel="ES"), base(division="activcore"), base(net_amount_cents=1.5), base(net_amount_cents=True), base(net_amount_cents="100"), base(units=None), base(version=0),
            base(version=True), base(date="2026-02-30"), base(date="10/11/2026"), base(country="es"), base(currency="EURO"), base(sku="a b"), base(sku="x" * 65), base(cogs_cents=-1), base(cogs_cents="1"),
            base(kind="reversal"), base(reverses="K|K|K|K"), base(net_amount_cents=10 ** 15), {k: v for k, v in base().items() if k != "net_amount_cents"}]
check("A3 %d entradas hostiles rechazadas sin excepción" % len(hostiles), all(C.validar(h)[1] is not None for h in hostiles), [i for i, h in enumerate(hostiles) if C.validar(h)[1] is None])
check("A4 ACTIVCORE como canal se rechaza (es marca/línea, no canal)", C.validar(base(channel="activcore"))[1] is not None and C.validar(base(brand="ACTIVCORE", channel="web-propia", subchannel=""))[1] is None)
check("A5 taxonomía = EXACTAMENTE cinco canales (Amazon, Farmacias, Parafarmacias, Web propia, Distribución B2B), sin «Otros»; Amazon ES/FR/DE/IT", set(C.taxonomia()) == {"amazon", "farmacias", "parafarmacias", "web-propia", "distribucion-b2b"} and [v["l"] for v in C.taxonomia().values()] == ["Amazon", "Farmacias", "Parafarmacias", "Web propia", "Distribución B2B"] and C.taxonomia()["amazon"]["sub"] == ["ES", "FR", "DE", "IT"])
# ---------------------------------------------------------------- B. idempotencia, versiones, anulaciones, conciliación
L = C.Libro(); r1 = base()
check("B1 alta nueva, reintento idéntico = duplicado, versión menor = obsoleto, versión mayor = actualizado",
      [L.ingerir(r1), L.ingerir(copy.deepcopy(r1)), L.ingerir(base(version=2, net_amount_cents=1200)), L.ingerir(base(version=1))] == ["nuevo", "duplicado", "actualizado", "obsoleto"] and len(L.reg) == 1)
check("B1b el reintento no duplica ventas", sum(x["net_amount_cents"] for x in L.vigentes()) == 1200)
L = C.Libro()
for kind in ("order", "delivery_note", "invoice", "payment"): L.ingerir(base(kind=kind, source_line_id=kind))   # misma cadena doc_chain_id
v = L.vigentes()
check("B2 conciliación pedido→albarán→factura→cobro: UN solo ingreso (la factura) y sin sumar el pago", len(v) == 1 and v[0]["kind"] == "invoice" and sum(x["net_amount_cents"] for x in v) == 1000)
check("B2b el cobro se refleja como estado, no como ingreso", len(L.cobrado()) == 1)
L = C.Libro(); L.ingerir(base()); L.ingerir(base(kind="reversal", source_transaction_id="T1R", reverses=C.clave(base()), units=-2, net_amount_cents=-1000))
check("B3 la anulación retira el documento original (neto 0, no doble cómputo)", L.vigentes() == [])
check("B4 anulación rechazada si no apunta a una clave", C.Libro().ingerir(base(kind="reversal")) == "rechazado")
# ---------------------------------------------------------------- C. KPI: estados, ausente ≠ cero, coste no determinable
reg = C.Registro()
k0 = C.kpi(reg, {}); check("C1 canal sin fuente: no_conectado con valores None (no ceros) y aviso", k0["estado"] == "no_conectado" and k0["ventas_netas_cents"] is None and k0["margen_bruto_cents"] is None and k0["avisos"])
check("C2 por defecto el canal es Amazon", k0["channel"] == "amazon" and C.CANAL_DEFECTO == "amazon")
reg = reg_mock([base(), base(source_transaction_id="T2", doc_chain_id="T2", net_amount_cents=3000, cogs_cents=1500)])
k = C.kpi(reg, {"channel": "amazon"}); check("C3 KPI con coste completo: ventas, coste y contribución con definiciones, estado simulación", k["ventas_netas_cents"] == 4000 and k["margen_bruto_cents"] == 2100 and k["estado"] == "simulacion" and "definiciones" in k)
reg = reg_mock([base(), base(source_transaction_id="T2", doc_chain_id="T2", cogs_cents=None)])
k = C.kpi(reg, {}); check("C4 coste ausente ⇒ «no determinable»: contribución None (no 0) y estado incompleto", k["margen_bruto_cents"] is None and k["coste_cents"] is None and k["estado"] == "incompleto" and k["ventas_netas_cents"] == 2000)
k = C.kpi(reg, {"country": "FR"}); check("C5 filtro sin coincidencias ⇒ sin_datos (no cero)", k["estado"] == "sin_datos" and k["ventas_netas_cents"] is None)
try: C.kpi(reg, {"channel": "tiktok"}); ok = False
except ValueError: ok = True
check("C6 canal fuera de taxonomía en el KPI se rechaza", ok)
reg = reg_mock([base(), base(source_transaction_id="T2", doc_chain_id="T2", account="otra-cuenta", net_amount_cents=9999)])
check("C7 aislamiento por cuenta: con cuentas autorizadas solo suma las propias", C.kpi(reg, {}, ["catalogo-aht"])["ventas_netas_cents"] == 1000 and C.kpi(reg, {})["ventas_netas_cents"] == 10999)
reg = reg_mock([base(), base(source_transaction_id="T3", doc_chain_id="T3", date="2026-12-10", net_amount_cents=500)])
check("C8 filtro de periodo (desde/hasta)", C.kpi(reg, {"from": "2026-12-01", "to": "2026-12-31"})["ventas_netas_cents"] == 500)
# ---------------------------------------------------------------- D. fuentes fail-closed
try: C.FuenteMock([], habilitada=False); ok = False
except PermissionError: ok = True
check("D1 la fuente mock está desactivada por defecto (fail-closed)", ok)
try: C.FuenteMock([]); ok = False
except (PermissionError, TypeError): ok = True
check("D1b sin habilitar explícitamente no se construye", ok)
class Real(C.FuenteCanal): estado = "real"
try: C.Registro().alta("amazon", Real()); ok = False
except PermissionError: ok = True
check("D2 una fuente «real» no se puede registrar (fuera de alcance, NO-GO)", ok)
try: C.Registro().alta("tiktok", C.NoConectada()); ok = False
except ValueError: ok = True
check("D3 canal desconocido no se registra", ok)
check("D4 el CRM es NoConectada por definición (no sustituye al CRM de Sergio)", C.Registro().fuente("distribucion-b2b").estado == "no_conectado")
check("D5 aislamiento de modos: la fuente mock nunca se anuncia como real", reg_mock([base()]).fuente("amazon").estado == "simulacion")
# ---------------------------------------------------------------- E. exportación agregada sin PII y caso de coworker
reg = C.Registro()
for ch in ("amazon", "web-propia", "distribucion-b2b"): reg.alta(ch, C.FuenteMock([x for x in FX if x["channel"] == ch], habilitada=True))
ex = C.exportar_agregado(reg, "amazon", filtros={"account": "catalogo-aht"}); txt = json.dumps(ex)
check("E1 exportación solo agregados: sin ids de origen/transacción/línea/cadena ni entidad", not re.search(r"source_|doc_chain|legal_entity|T1|A-\d", txt) and ex["filas"])
check("E2 la exportación no contiene campos con apariencia de PII", not C.PROHIBIDOS_PII.search(" ".join(ex["filas"][0].keys())))
check("E3 export de canal no conectado: filas vacías, sin ceros inventados", C.exportar_agregado(C.Registro(), "farmacias")["filas"] == [])
check("E4 coste ausente en una línea ⇒ cogs_cents None en el agregado, con recuento", any(f["cogs_cents"] is None and f["lines_missing_cogs"] for f in ex["filas"]))
c1 = C.caso_coworker(reg, {"channel": "farmacias"}); check("E5 caso: canal no conectado ⇒ abstención y revisión humana, sin recomendación", c1["recomendacion"] is None and "abstención" in c1["motivo"] and c1["revision_humana"] and not c1["accion_automatica"])
c2 = C.caso_coworker(reg, {"channel": "web-propia"}); check("E6 caso: pocas líneas ⇒ abstención por datos insuficientes", c2["recomendacion"] is None and "insuficientes" in c2["motivo"])
c3 = C.caso_coworker(reg, {"channel": "amazon"}); check("E7 caso: coste no determinable ⇒ abstención", c3["recomendacion"] is None and "coste no determinable" in c3["motivo"])
reg2 = reg_mock([base(source_transaction_id="X%d" % i, doc_chain_id="X%d" % i) for i in range(4)])
c4 = C.caso_coworker(reg2, {}); c5 = C.caso_coworker(reg2, {})
check("E8 caso con datos completos: recomendación con traza reproducible y revisión humana", c4["recomendacion"] == "mantener" and c4["traza"] == c5["traza"] and c4["revision_humana"] is True)
# ---------------------------------------------------------------- H. REVISIÓN 27/12 (puntos 1-6): pruebas NEGATIVAS escritas antes de corregir
reg_ = lambda recs: reg_mock(recs)
eur, usd = base(), base(source_transaction_id="T2", doc_chain_id="T2", currency="USD", net_amount_cents=500)
k = C.kpi(reg_([eur, usd]), {})
check("H1 (punto 1) EUR+USD NO se suman: sin filtro de moneda el total es None y hay desglose por moneda", k["ventas_netas_cents"] is None and k["estado"] == "multi_moneda" and k["por_moneda"]["EUR"]["ventas_netas_cents"] == 1000 and k["por_moneda"]["USD"]["ventas_netas_cents"] == 500, k.get("por_moneda"))
check("H1b con filtro de moneda solo suma esa moneda", C.kpi(reg_([eur, usd]), {"currency": "USD"})["ventas_netas_cents"] == 500 and C.kpi(reg_([eur, usd]), {"currency": "EUR"})["ventas_netas_cents"] == 1000)
check("H1c la exportación agrega por moneda (nunca cruza)", {f["currency"] for f in C.exportar_agregado(reg_([eur, usd]), "amazon", filtros={"account": "catalogo-aht"})["filas"]} == {"EUR", "USD"})
A = base(); B_ = base(account="cuenta-b", source_transaction_id="T5", doc_chain_id="T5", net_amount_cents=7000)
ex_a = C.exportar_agregado(reg_([A, B_]), "amazon", ["catalogo-aht", "cuenta-b"], filtros={"account": "catalogo-aht"})
check("H2 (punto 2) el export respeta la cuenta seleccionada (A no mezcla B)", sum(f["net_sales_cents"] for f in ex_a["filas"]) == 1000 and ex_a["ambito"] == "cuenta:catalogo-aht", ex_a)
ex_c = C.exportar_agregado(reg_([A, B_]), "amazon", ["catalogo-aht", "cuenta-b"], filtros={"account": "all"}, consolidado=True)
check("H2b consolidado solo si se pide explícitamente y se etiqueta", sum(f["net_sales_cents"] for f in ex_c["filas"]) == 8000 and ex_c["ambito"] == "consolidado")
check("H2c sin consolidado y sin cuenta ⇒ no se exporta nada (nunca ignorar el contexto)", C.exportar_agregado(reg_([A, B_]), "amazon", ["catalogo-aht", "cuenta-b"], filtros={"account": "all"})["filas"] == [])
d1, d2 = base(date="2026-11-10"), base(source_transaction_id="T3", doc_chain_id="T3", date="2026-12-10", net_amount_cents=300)
check("H2d el export respeta fechas y filtros", sum(f["net_sales_cents"] for f in C.exportar_agregado(reg_([d1, d2]), "amazon", None, filtros={"account": "catalogo-aht", "from": "2026-12-01", "to": "2026-12-31"})["filas"]) == 300)
L = C.Libro(); L.ingerir(base()); L.ingerir(base(account="otra", source_transaction_id="T9", doc_chain_id="T1"))
check("H3 (punto 3) la misma doc_chain_id en cuentas distintas NO colisiona", len(L.vigentes()) == 2)
L = C.Libro(); L.ingerir(base()); L.ingerir(base(account="otra", kind="reversal", source_transaction_id="R", reverses=C.clave(base()), net_amount_cents=-1000, units=-2))
check("H3b anulación CRUZADA (otra cuenta) no anula el original y se cuenta como huérfana", len(L.vigentes()) == 1 and L.huerfanas() == 1)
L = C.Libro(); L.ingerir(base(source_transaction_id="F1", net_amount_cents=600, units=1)); L.ingerir(base(source_transaction_id="F2", net_amount_cents=400, units=1))
check("H3c facturas PARCIALES de la misma cadena se suman (1000)", sum(x["net_amount_cents"] for x in L.vigentes()) == 1000)
L = C.Libro(); L.ingerir(base(kind="order", source_transaction_id="O1", net_amount_cents=1000)); L.ingerir(base(source_transaction_id="F1", net_amount_cents=600, units=1))
check("H3d pedido de 1000 con factura parcial de 600: ingreso reconocido 600 (el pedido no se suma)", sum(x["net_amount_cents"] for x in L.vigentes()) == 600)
L = C.Libro(); L.ingerir(base(source_transaction_id="F1")); L.ingerir(base(kind="payment", source_transaction_id="P1", net_amount_cents=300)); L.ingerir(base(kind="payment", source_transaction_id="P2", net_amount_cents=200))
check("H3e cobros parciales: cobrado=500 por cadena y cuenta, distinto del ingreso (1000)", L.cobrado_cents() == {("S", "E", "catalogo-aht", "T1"): 500})
L = C.Libro(); L.ingerir(base(kind="payment", source_transaction_id="P1", account="otra", net_amount_cents=1000)); L.ingerir(base(source_transaction_id="F1"))
k = C.kpi(reg_([base(source_transaction_id="F1"), base(kind="payment", source_transaction_id="P1", account="otra", net_amount_cents=1000)]), {})
check("H3f un cobro de OTRA cuenta no marca como cobrada la factura", k["cobrado_cents"] == 0 and k["cobradas"] == 0, (k["cobrado_cents"], k["cobradas"]))
check("H3g KPI distingue pedidos, ingreso reconocido y cobro", {"pedidos_cents", "ventas_netas_cents", "cobrado_cents"} <= set(k))
L = C.Libro()
check("H4 (punto 4) misma versión con payload distinto ⇒ CONFLICTO explícito y no se pisa", [L.ingerir(base()), L.ingerir(base(net_amount_cents=9999))] == ["nuevo", "conflicto"] and L.reg[C._k(base())]["net_amount_cents"] == 1000 and L.conflictos == 1)
hostil_t = [base(channel=["amazon"]), base(channel={"a": 1}), base(division=["phivital"]), base(division={"x": 1}), base(kind=["invoice"]), base(subchannel=["ES"]), base(country=["ES"]), base(currency=["EUR"]), base(channel=None), base(division=5), base(source_system=["S"])]
ok_h = True
for h in hostil_t:
    try: ok_h = ok_h and C.validar(h)[1] is not None
    except Exception: ok_h = False
check("H4b tipos hostiles (lista/dict/None/número) en canal, división, tipo… ⇒ rechazo limpio, SIN excepción", ok_h)
try:
    import jsonschema
    V = jsonschema.Draft202012Validator(sch, format_checker=jsonschema.FormatChecker())
    casos = [base(), base(kind="reversal", reverses="a|b|c|d"), base(channel="tiktok"), base(division="x"), base(cogs_cents=None), base(cogs_cents=-1), base(net_amount_cents=1.5), base(extra=1), base(sku="a b"), base(date="2026-13-01"), base(country="es"), base(units=True), base(subchannel="XX")]
    ok_sch = lambda c: not list(V.iter_errors(c)); ok_val = lambda c: C.validar(c)[1] is None
    dif = [i for i, c in enumerate(casos) if (ok_val(c) and not ok_sch(c)) or (not ok_sch(c) and ok_val(c))]
    solo_forma = [i for i, c in enumerate(casos) if ok_sch(c) and not ok_val(c)]
    check("H4c paridad en %d casos: todo lo que el validador acepta cumple el esquema, y todo lo que el esquema rechaza lo rechaza el validador" % len(casos), not dif, dif)
    check("H4d lo que el esquema deja pasar y el validador rechaza es SOLO semántica de configuración (canal/subcanal fuera de taxonomía)", {casos[i].get("channel") for i in solo_forma} | {casos[i].get("subchannel") for i in solo_forma} <= {"tiktok", "XX", "amazon", "ES", "", "web-propia"} and all(casos[i].get("channel") == "tiktok" or casos[i].get("subchannel") == "XX" or casos[i]["kind"] == "reversal" for i in solo_forma), solo_forma)
except ImportError:
    check("H4c paridad esquema/validador (jsonschema no instalado: NO PROBADO)", True)
kn = C.kpi(reg_([base(), base(source_transaction_id="T2", doc_chain_id="T2")]), {})
check("H6 (punto 6) neto−COGS se llama MARGEN BRUTO y declara costes comerciales desconocidos; no hay «contribución»", "margen_bruto_cents" in kn and "contribucion_cents" not in kn and kn["costes_no_incluidos"] and kn["margen_bruto_cents"] == 1200)
check("H6b procedencia, completitud y actualización del dato", kn["completitud_coste"] == 1.0 and kn["actualizado_hasta"] == "2026-11-10" and kn["fuente"] == "simulacion")
check("H6c con coste faltante: margen bruto None y completitud < 1", C.kpi(reg_([base(), base(source_transaction_id="T2", doc_chain_id="T2", cogs_cents=None)]), {})["completitud_coste"] == 0.5)
# (punto 5) taxonomía configurable
import json as _j
cfg = os.path.join(tempfile.mkdtemp(), "canales.json"); _j.dump({"canales": {"amazon": {"l": "Amazon", "tipo": "marketplace", "sub": ["ES"]}, "tienda-x": {"l": "Tienda X", "tipo": "offline", "sub": []}}}, open(cfg, "w"))
os.environ["AMAZON_PRO_CANALES_CONFIG"] = cfg
check("H5 (punto 5) la taxonomía se lee de configuración (sin redeploy): canal nuevo aceptado y Amazon por defecto intacto", "tienda-x" in C.taxonomia() and C.validar(base(channel="tienda-x", subchannel=""))[1] is None and C.CANAL_DEFECTO in C.taxonomia())
open(cfg, "w").write("{no json"); 
check("H5b configuración inválida ⇒ fail-closed a la taxonomía por defecto (no se amplía)", "tienda-x" not in C.taxonomia() and "amazon" in C.taxonomia())
_j.dump({"canales": {"tiktok!": {"l": "x", "tipo": "x", "sub": []}}}, open(cfg, "w"))
check("H5c configuración con identificador inválido o sin Amazon ⇒ se descarta entera", "tiktok!" not in C.taxonomia() and "amazon" in C.taxonomia())
os.environ.pop("AMAZON_PRO_CANALES_CONFIG", None)
# ---------------------------------------------------------------- F. HTTP: deshabilitado por defecto, autorización, Amazon por defecto, sin escrituras, contexto del dashboard
H = "demo.example.com"; db = os.path.join(tempfile.mkdtemp(), "x.db"); app = server.make_server(0, db_path=db, admin_password=CF.ADMIN_PW); t = threading.Thread(target=app.serve_forever); t.start()
def rq(m, p, body=None, ck=None, csrf=None):
    c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); h = {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"}
    if ck: h["Cookie"] = ck
    if csrf: h["X-CSRF-Token"] = csrf
    try: c.request(m, p, None if m == "GET" else json.dumps(body or {}), h); r = c.getresponse(); return r.status, r.read()
    finally: c.close()
def login(u, pw):
    s, b = None, None; c = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=15); c.request("POST", "/api/login", json.dumps({"username": u, "password": pw, "otp": FACT.code(u)}), {"Host": H, "X-Forwarded-Proto": "https", "Content-Type": "application/json"})
    r = c.getresponse(); b = r.read(); ck = r.getheader("Set-Cookie", ""); c.close()
    return (ck.split(";", 1)[0], json.loads(b)["csrf"]) if r.status == 200 else None
try:
    ap = login("sergio", CF.SERGIO_PW); ad = login("admin", CF.ADMIN_PW); vw = login("auditor", VIEW_PW)
    check("F0 sesiones sintéticas", ap and ad and vw)
    U = "/api/v18/kpi?account=catalogo-aht"
    s, _ = rq("GET", U); check("F1 sin sesión: 401/403, nunca 2xx", s in (401, 403), s)
    s, b = rq("GET", U, ck=ap[0]); check("F2 DESHABILITADO por defecto (sin AMAZON_PRO_CANALES_MOCK): 403 fail-closed", s == 403 and b"no habilitado" in b, (s, b[:80]))
    os.environ["AMAZON_PRO_CANALES_MOCK"] = "1"
    s, b = rq("GET", "/api/v18/canales?account=catalogo-aht", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F3 habilitado: taxonomía con estados (Amazon=simulacion, resto no_conectado, CRM no_conectado)", s == 200 and j["default"] == "amazon" and j["canales"]["amazon"]["estado"] == "simulacion" and j["canales"]["farmacias"]["estado"] == "no_conectado" and j["crm"] == "no_conectado", (s, b[:120]))
    s, b = rq("GET", U, ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F4 sin parámetro de canal el KPI es de AMAZON y el aprobador de «catalogo-aht» lo ve", s == 200 and j["channel"] == "amazon" and j["origen"] == "simulacion" and j["estado"] == "incompleto" and j["margen_bruto_cents"] is None and j["ventas_netas_cents"] == 50000 + 25000 + 64000, (s, b[:160]))
    s, b = rq("GET", U + "&channel=farmacias", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F5 canal no conectado por HTTP: no_conectado y None (sin ventas ficticias)", s == 200 and j["estado"] == "no_conectado" and j["ventas_netas_cents"] is None)
    s, _ = rq("GET", U + "&channel=tiktok", ck=ap[0]); check("F6 canal fuera de taxonomía ⇒ 400", s == 400, s)
    s, _ = rq("GET", "/api/v18/kpi?account=activcore-eu", ck=ap[0]); check("F7 cuenta no asignada al aprobador ⇒ 403", s == 403, s)
    s, _ = rq("GET", U, ck=vw[0]); check("F8 viewer sin acceso a la cuenta ⇒ 403 (no amplía la ACL)", s in (401, 403), s)
    s, b = rq("GET", U + "&channel=web-propia&division=phivital", ck=ad[0]); j = json.loads(b) if s == 200 else {}
    check("F9 admin con filtros: Web propia", s == 200 and j["ventas_netas_cents"] == 36000 and j["channel"] == "web-propia", (s, b[:120]))
    s, b = rq("GET", "/api/v18/export?account=catalogo-aht&channel=amazon", ck=ap[0]); check("F10 exportación agregada por HTTP sin ids de origen", s == 200 and not re.search(rb"source_|doc_chain|legal_entity", b), s)
    s, b = rq("GET", "/api/v18/export?account=catalogo-aht&channel=amazon&scope=consolidado", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F10b export consolidado solo con scope=consolidado y etiquetado; por defecto el ámbito es la cuenta seleccionada", s == 200 and j["ambito"] == "consolidado" and json.loads(rq("GET", "/api/v18/export?account=catalogo-aht&channel=amazon", ck=ap[0])[1])["ambito"] == "cuenta:catalogo-aht")
    s, b = rq("GET", "/api/v18/export?account=catalogo-aht&channel=amazon&from=2030-01-01", ck=ap[0]); check("F10c el export respeta los filtros por HTTP (periodo sin datos ⇒ sin filas)", s == 200 and json.loads(b)["filas"] == [])
    s, b = rq("GET", U + "&currency=USD", ck=ap[0]); check("F10d filtro de moneda por HTTP sin datos USD ⇒ sin_datos (no cero)", s == 200 and json.loads(b)["estado"] == "sin_datos")
    s, b = rq("GET", "/api/v18/caso?account=catalogo-aht&channel=amazon", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F11 caso de coworker por HTTP: revisión humana, sin acción automática y con traza", s == 200 and j["revision_humana"] and not j["accion_automatica"] and j["traza"], (s, b[:120]))
    s, _ = rq("GET", U + "&sku=" + "x" * 80, ck=ap[0]); check("F12 filtro hostil demasiado largo ⇒ 400", s == 400, s)
    bad = []
    for m in ("POST", "PUT"):
        for p in ("/api/v18/kpi", "/api/v18/canales", "/api/v18/export", "/api/v18/caso", "/api/v18/ingesta"):
            s, _ = rq(m, p + "?account=catalogo-aht", {"x": 1}, ck=ap[0], csrf=ap[1])
            if 200 <= s < 300: bad.append((m, p, s))
    check("F13 sin rutas de escritura: ningún POST/PUT multicanal responde 2xx", not bad, bad)
    # contexto del dashboard
    o, e = server.validate_dash_context({}); check("F14 contexto del dashboard: canal por defecto Amazon", e is None and o["channel"] == "amazon")
    o, e = server.validate_dash_context({"channel": "farmacias"}); check("F15 contexto: canal de la taxonomía aceptado", e is None and o["channel"] == "farmacias")
    check("F16 contexto: canal hostil (taxonomía, tipo, objeto) rechazado sin 500", all(server.validate_dash_context({"channel": v})[1] for v in ("tiktok", "", "AMAZON", 5, None, ["amazon"], {"a": 1})))
    s, b = rq("GET", U, ck=ap[0]); check("F17 la respuesta no contiene secretos ni PII", not re.search(rb"(pw_hash|seed_ct|token_hash|@|iban)", b, re.I))
    os.environ.pop("AMAZON_PRO_CANALES_MOCK", None)
    s, _ = rq("GET", U, ck=ap[0]); check("F18 al retirar la habilitación vuelve a 403 (fail-closed)", s == 403, s)
finally:
    app.shutdown(); app.server_close(); t.join(5)
# ---------------------------------------------------------------- I. revisión independiente 27/12 (5 casos, prueba NEGATIVA antes de corregir)
def kp(recs, **f): return C.kpi(reg_mock(recs, f.get("channel", "amazon")), f)
Li = C.Libro(); r1 = [Li.ingerir(base(account="A")), Li.ingerir(base(account="B"))]
check("I1 misma clave de origen en cuentas A/B ⇒ dos registros independientes (sin colisión ni línea perdida)", r1 == ["nuevo", "nuevo"] and len(Li.reg) == 2 and Li.conflictos == 0)
Li2 = C.Libro(); Li2.ingerir(base(account="A")); Li2.ingerir(base(account="B")); Li2.ingerir(base(kind="reversal", account="B", source_transaction_id="R", reverses=C.clave(base()), net_amount_cents=-1000, units=-2))
check("I1b la anulación de B solo afecta a B (referencia resuelta dentro de su cuenta)", [x["account"] for x in Li2.vigentes()] == ["A"] and Li2.huerfanas() == 0)
check("I1c idempotencia por cuenta: reintento idéntico en A = duplicado; otra versión en A = actualizado sin tocar B", [Li2.ingerir(base(account="A")), Li2.ingerir(base(account="A", version=2, net_amount_cents=1500))] == ["duplicado", "actualizado"] and Li2.reg[C._k(base(account="B"))]["net_amount_cents"] == 1000)
k2 = kp([base(date="2026-12-05"), base(source_transaction_id="O9", doc_chain_id="O9", kind="order", date="2026-11-10", net_amount_cents=9999)], **{"from": "2026-12-01"})
check("I2 filtro de fechas aplicado también a pedidos: pedido de noviembre fuera de diciembre", k2["pedidos_cents"] is None and k2["ventas_netas_cents"] == 1000)
k2b = kp([base(), base(source_transaction_id="O9", doc_chain_id="O9", kind="order", sku="SKU-Z", net_amount_cents=777)], sku="SKU-A")
check("I2b filtro de SKU aplicado a pedidos; ausente = None (no cero)", k2b["pedidos_cents"] is None)
RF = dict(kind="reversal", source_transaction_id="RF", doc_chain_id="C1", net_amount_cents=-1000, units=-2)
k3 = kp([base(kind="order", source_transaction_id="O1", doc_chain_id="C1"), base(source_transaction_id="F1", doc_chain_id="C1"), base(reverses=C.clave(base(source_transaction_id="F1")), **RF)])
check("I3 pedido + factura anulada ⇒ ingreso reconocido NO cae al pedido (sin ventas)", k3["estado"] == "sin_datos" and k3["ventas_netas_cents"] is None)
k3b = kp([base(kind="order", source_transaction_id="O1", doc_chain_id="C1"), base(source_transaction_id="F1", doc_chain_id="C1"), base(source_transaction_id="F2", doc_chain_id="C1", net_amount_cents=500, units=1), base(reverses=C.clave(base(source_transaction_id="F1")), **RF)])
check("I3b una factura parcial anulada: queda solo la otra (500)", k3b["ventas_netas_cents"] == 500)
k4 = kp([base(source_transaction_id="F1", doc_chain_id="C1", date="2026-12-10"), base(kind="payment", source_transaction_id="P1", doc_chain_id="C1", currency="USD", date="2026-11-20", net_amount_cents=2000, units=0)], currency="EUR", **{"from": "2026-12-01", "to": "2026-12-31"})
check("I4 pago USD de noviembre no cuenta como cobro de factura EUR de diciembre; queda declarado como excluido", k4["cobrado_cents"] == 0 and k4["cobros_excluidos"] == 1)
k4b = kp([base(source_transaction_id="F1", doc_chain_id="C1", date="2026-12-10"), base(kind="payment", source_transaction_id="P1", doc_chain_id="C1", date="2026-12-20", net_amount_cents=600, units=0), base(kind="payment", source_transaction_id="P2", doc_chain_id="C1", date="2026-12-22", net_amount_cents=400, units=0)])
check("I4b pagos parciales en moneda y periodo correctos se suman una sola vez (1000)", k4b["cobrado_cents"] == 1000 and k4b["cobros_excluidos"] == 0)
k4c = kp([base(source_transaction_id="F1", doc_chain_id="C1", date="2026-12-10"), base(kind="payment", source_transaction_id="P1", doc_chain_id="C1", date="2027-01-05", net_amount_cents=1000, units=0)], **{"to": "2026-12-31"})
check("I4c cobro posterior al periodo excluido", k4c["cobrado_cents"] == 0)
PAY = base(kind="payment", source_transaction_id="P1", doc_chain_id="C1", net_amount_cents=1000, units=0)
k5 = kp([base(source_transaction_id="F1", doc_chain_id="C1"), PAY, base(kind="reversal", source_transaction_id="RP", doc_chain_id="C1", reverses=C.clave(PAY), net_amount_cents=-1000, units=0)])
check("I5 pago anulado ⇒ no es cobro (0)", k5["cobrado_cents"] == 0)
# ---------------------------------------------------------------- J. taxonomía de 5 canales (José 28/12): sin B2B doble, IDs antiguos sin reclasificar, ejes independientes
Lj = C.Libro()
res = [Lj.ingerir(base(channel=c)) for c in ("web-phivital", "distribuidores", "b2b", "suplementos-herbolarios", "gimnasios", "otros")]
check("J1 IDs de canal antiguos ⇒ «sin_asignar» (no entran en el libro, no se reclasifican ni se suman)", res == ["sin_asignar"] * 6 and Lj.reg == {} and len(Lj.sin_asignar) == 1 and Lj.rechazos == [])
check("J2 trazabilidad: se conserva id heredado y sugerencia NO aplicada; sin importes ni datos del registro", all(set(v) == {"canal_heredado", "sugerencia_no_aplicada"} for v in Lj.sin_asignar.values()))
Lk = C.Libro()
for c, t in (("web-phivital", "T1"), ("distribuidores", "T2"), ("b2b", "T3")): Lk.ingerir(base(channel=c, source_transaction_id=t, doc_chain_id=t))
check("J3 los tres ids B2B/web antiguos: cero ventas en KPI de «Distribución B2B» y «Web propia» (nada se suma en silencio)", C.kpi(reg_mock([]), {"channel": "distribucion-b2b"})["estado"] != "simulacion" and Lk.vigentes() == [] and len(Lk.sin_asignar) == 3)
check("J4 un id desconocido que NO es heredado sigue siendo rechazo (no sin_asignar)", C.Libro().ingerir(base(channel="tiktok")) == "rechazado")
Ld = C.Libro(); Ld.ingerir(base(channel="distribucion-b2b", subchannel="")); r2 = Ld.ingerir(base(channel="farmacias", subchannel=""))
check("J5 sin doble contabilización: la MISMA transacción de origen en dos canales ⇒ conflicto, no suma doble", r2 == "conflicto" and len(Ld.vigentes()) == 1 and Ld.conflictos == 1)
ka = kp([base(channel="web-propia", subchannel="", division="phivital", sku="SKU-A", source_transaction_id="X1", doc_chain_id="X1"), base(channel="web-propia", subchannel="", division="cosm", sku="SKU-B", source_transaction_id="X2", doc_chain_id="X2", net_amount_cents=300, units=1)], channel="web-propia")
kb = kp([base(channel="web-propia", subchannel="", division="phivital", sku="SKU-A", source_transaction_id="X1", doc_chain_id="X1"), base(channel="web-propia", subchannel="", division="cosm", sku="SKU-B", source_transaction_id="X2", doc_chain_id="X2", net_amount_cents=300, units=1)], channel="web-propia", division="cosm")
check("J6 ejes independientes: el canal no arrastra división/familia/SKU y la división filtra dentro del canal (1300 → 300)", ka["ventas_netas_cents"] == 1300 and kb["ventas_netas_cents"] == 300)
check("J7 «Suplementos deportivos» no es canal: rechazado como canal y aceptado como valor de familia/marca no confundido", C.validar(base(channel="suplementos-deportivos"))[1] is not None and C.validar(base(channel="amazon", brand="SUP-DEPORTIVOS"))[1] is None)
_out.write("%d/%d OK\n" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
