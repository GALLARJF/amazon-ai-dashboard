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
            base(channel="web-phivital", subchannel="ES"), base(division="activcore"), base(net_amount_cents=1.5), base(net_amount_cents=True), base(net_amount_cents="100"), base(units=None), base(version=0),
            base(version=True), base(date="2026-02-30"), base(date="10/11/2026"), base(country="es"), base(currency="EURO"), base(sku="a b"), base(sku="x" * 65), base(cogs_cents=-1), base(cogs_cents="1"),
            base(kind="reversal"), base(reverses="K|K|K|K"), base(net_amount_cents=10 ** 15), {k: v for k, v in base().items() if k != "net_amount_cents"}]
check("A3 %d entradas hostiles rechazadas sin excepción" % len(hostiles), all(C.validar(h)[1] is not None for h in hostiles), [i for i, h in enumerate(hostiles) if C.validar(h)[1] is None])
check("A4 ACTIVCORE como canal se rechaza (es marca/línea, no canal)", C.validar(base(channel="activcore"))[1] is not None and C.validar(base(brand="ACTIVCORE", channel="web-phivital", subchannel=""))[1] is None)
check("A5 taxonomía inicial completa y Amazon ES/FR/DE/IT", set(C.CANALES) >= {"amazon", "web-phivital", "farmacias", "parafarmacias", "suplementos-herbolarios", "gimnasios", "distribuidores", "b2b", "otros"} and C.CANALES["amazon"]["sub"] == ["ES", "FR", "DE", "IT"])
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
k0 = C.kpi(reg, {}); check("C1 canal sin fuente: no_conectado con valores None (no ceros) y aviso", k0["estado"] == "no_conectado" and k0["ventas_netas_cents"] is None and k0["contribucion_cents"] is None and k0["avisos"])
check("C2 por defecto el canal es Amazon", k0["channel"] == "amazon" and C.CANAL_DEFECTO == "amazon")
reg = reg_mock([base(), base(source_transaction_id="T2", doc_chain_id="T2", net_amount_cents=3000, cogs_cents=1500)])
k = C.kpi(reg, {"channel": "amazon"}); check("C3 KPI con coste completo: ventas, coste y contribución con definiciones, estado simulación", k["ventas_netas_cents"] == 4000 and k["contribucion_cents"] == 2100 and k["estado"] == "simulacion" and "definiciones" in k)
reg = reg_mock([base(), base(source_transaction_id="T2", doc_chain_id="T2", cogs_cents=None)])
k = C.kpi(reg, {}); check("C4 coste ausente ⇒ «no determinable»: contribución None (no 0) y estado incompleto", k["contribucion_cents"] is None and k["coste_cents"] is None and k["estado"] == "incompleto" and k["ventas_netas_cents"] == 2000)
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
check("D4 el CRM es NoConectada por definición (no sustituye al CRM de Sergio)", C.Registro().fuente("b2b").estado == "no_conectado")
check("D5 aislamiento de modos: la fuente mock nunca se anuncia como real", reg_mock([base()]).fuente("amazon").estado == "simulacion")
# ---------------------------------------------------------------- E. exportación agregada sin PII y caso de coworker
reg = C.Registro()
for ch in ("amazon", "web-phivital", "distribuidores"): reg.alta(ch, C.FuenteMock([x for x in FX if x["channel"] == ch], habilitada=True))
ex = C.exportar_agregado(reg, "amazon"); txt = json.dumps(ex)
check("E1 exportación solo agregados: sin ids de origen/transacción/línea/cadena ni entidad", not re.search(r"source_|doc_chain|legal_entity|T1|A-\d", txt) and ex["filas"])
check("E2 la exportación no contiene campos con apariencia de PII", not C.PROHIBIDOS_PII.search(" ".join(ex["filas"][0].keys())))
check("E3 export de canal no conectado: filas vacías, sin ceros inventados", C.exportar_agregado(C.Registro(), "farmacias")["filas"] == [])
check("E4 coste ausente en una línea ⇒ cogs_cents None en el agregado, con recuento", any(f["cogs_cents"] is None and f["lines_missing_cogs"] for f in ex["filas"]))
c1 = C.caso_coworker(reg, {"channel": "farmacias"}); check("E5 caso: canal no conectado ⇒ abstención y revisión humana, sin recomendación", c1["recomendacion"] is None and "abstención" in c1["motivo"] and c1["revision_humana"] and not c1["accion_automatica"])
c2 = C.caso_coworker(reg, {"channel": "web-phivital"}); check("E6 caso: pocas líneas ⇒ abstención por datos insuficientes", c2["recomendacion"] is None and "insuficientes" in c2["motivo"])
c3 = C.caso_coworker(reg, {"channel": "amazon"}); check("E7 caso: coste no determinable ⇒ abstención", c3["recomendacion"] is None and "coste no determinable" in c3["motivo"])
reg2 = reg_mock([base(source_transaction_id="X%d" % i, doc_chain_id="X%d" % i) for i in range(4)])
c4 = C.caso_coworker(reg2, {}); c5 = C.caso_coworker(reg2, {})
check("E8 caso con datos completos: recomendación con traza reproducible y revisión humana", c4["recomendacion"] == "mantener" and c4["traza"] == c5["traza"] and c4["revision_humana"] is True)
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
    check("F4 sin parámetro de canal el KPI es de AMAZON y el aprobador de «catalogo-aht» lo ve", s == 200 and j["channel"] == "amazon" and j["origen"] == "simulacion" and j["estado"] == "incompleto" and j["contribucion_cents"] is None and j["ventas_netas_cents"] == 50000 + 25000 + 64000, (s, b[:160]))
    s, b = rq("GET", U + "&channel=farmacias", ck=ap[0]); j = json.loads(b) if s == 200 else {}
    check("F5 canal no conectado por HTTP: no_conectado y None (sin ventas ficticias)", s == 200 and j["estado"] == "no_conectado" and j["ventas_netas_cents"] is None)
    s, _ = rq("GET", U + "&channel=tiktok", ck=ap[0]); check("F6 canal fuera de taxonomía ⇒ 400", s == 400, s)
    s, _ = rq("GET", "/api/v18/kpi?account=activcore-eu", ck=ap[0]); check("F7 cuenta no asignada al aprobador ⇒ 403", s == 403, s)
    s, _ = rq("GET", U, ck=vw[0]); check("F8 viewer sin acceso a la cuenta ⇒ 403 (no amplía la ACL)", s in (401, 403), s)
    s, b = rq("GET", U + "&channel=web-phivital&division=phivital", ck=ad[0]); j = json.loads(b) if s == 200 else {}
    check("F9 admin con filtros: web propia PhiVital", s == 200 and j["ventas_netas_cents"] == 36000 and j["channel"] == "web-phivital", (s, b[:120]))
    s, b = rq("GET", "/api/v18/export?account=catalogo-aht&channel=amazon", ck=ap[0]); check("F10 exportación agregada por HTTP sin ids de origen", s == 200 and not re.search(rb"source_|doc_chain|legal_entity", b), s)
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
_out.write("%d/%d OK\n" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
