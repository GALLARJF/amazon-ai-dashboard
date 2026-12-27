"""AHT-PRO-016 · Activación GRADUAL de SP-API SOLO LECTURA (España, allowlist de ASIN, deny-by-default, permisos mínimos) verificada con TRANSPORTES FICTICIOS.
No hay ninguna petición real: `server._open` se sustituye por una función que falla si alguien intenta salir a la red, y las credenciales son sintéticas.
Ejecutar: python tests/pro016_spapi_lectura_test.py"""
import json, os, re, sys, urllib.parse
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
for k in [k for k in os.environ if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del os.environ[k]
os.environ.update(AMAZON_PRO_PUBLIC_HOST="demo.example.com", AMAZON_PRO_NO_WORKER="1")   # CLOUD sí; STAGING no (para ejercitar la rama de activación)
import server
from backend import conectores100 as C
R = []; _out = sys.stdout; sys.stdout = open(os.devnull, "w")
def check(n, c, extra=""): R.append(bool(c)); _out.write(("OK   " if c else "FAIL ") + n + (" → " + str(extra)[:300] if extra and not c else "") + "\n"); _out.flush()
RED = []
def _sin_red(*a, **k): RED.append(a); raise AssertionError("PROHIBIDO: salida real a la red")
server._open = _sin_red
H = "sellingpartnerapi-eu.amazon.com"
def U(path, host=H): return urllib.parse.urlparse("https://" + host + path)
ASIN = "B0TESTAAAA"; OTRO = "B0TESTBBBB"
# ---------------------------------------------------------------- A. transporte: deny-by-default en la capa de red (defensa en profundidad)
check("A0 el servidor se evalúa en modo CLOUD y fuera de STAGING (rama de activación real)", server.CLOUD and not server.STAGING)
ok = [("GET", "/catalog/2022-04-01/items/" + ASIN)]
check("A1 solo getCatalogItem de un ASIN de 10 caracteres está permitido en el transporte", all(server._allowed(m, U(p)) for m, p in ok))
negadas = ["/orders/v0/orders", "/fba/inventory/v1/summaries", "/finances/v0/financialEvents", "/finances/2024-06-19/transactions", "/finances/v0/financialEventGroups", "/reports/2021-06-30/reports",
           "/reports/2021-06-30/documents/abc", "/sellers/v1/marketplaceParticipations", "/catalog/2022-04-01/items", "/catalog/2022-04-01/items/" + ASIN + "/x", "/catalog/2022-04-01/items/short",
           "/catalog/2022-04-01/items/b0testaaaa", "/feeds/2021-06-30/feeds", "/listings/2021-08-01/items/A/SKU", "/notifications/v1/subscriptions", "/", "/catalog/2022-04-01/items/" + ASIN + "/../../orders", "/catalog/2022-04-01/items/" + ASIN + "%2f..%2forders", "//" + H + "/orders/v0/orders"]
mal = [p for p in negadas if server._allowed("GET", U(p))]
check("A2 resto de rutas SP-API (pedidos, inventario, finanzas, informes, feeds, listings, notificaciones, participaciones…) DENEGADAS en cloud", not mal, mal)
check("A3 ningún método de escritura hacia SP-API (POST/PUT/PATCH/DELETE) está permitido", not any(server._allowed(m, U("/catalog/2022-04-01/items/" + ASIN)) for m in ("POST", "PUT", "PATCH", "DELETE")))
check("A4 Ads cerrado en cloud en el transporte (cualquier ruta)", not any(server._allowed("GET", U(p, "advertising-api-eu.amazon.com")) for p in ("/v2/profiles", "/v2/sp/campaigns", "/reporting/reports/abc")))
check("A5 hosts SP-API no-UE o ajenos denegados", not any(server._allowed("GET", U("/catalog/2022-04-01/items/" + ASIN, h)) for h in ("sellingpartnerapi-na.amazon.com", "sellingpartnerapi-fe.amazon.com", "evil.example.com", H + ".evil.com")))
try: server.guarded_request("GET", "http://" + H + "/catalog/2022-04-01/items/" + ASIN); ok_ = False
except server.Blocked: ok_ = True
check("A6 HTTP sin TLS rechazado antes de salir", ok_ and not RED)
# ---------------------------------------------------------------- B. capa de aplicación: doble activación, allowlist de ASIN, España, operación única
CRED = dict(AMAZON_PRO_SPAPI_CLIENT_ID="fake-id", AMAZON_PRO_SPAPI_CLIENT_SECRET="fake-secret", AMAZON_PRO_SPAPI_REFRESH_TOKEN="fake-refresh")
LLAMADAS = []
def fake_transport(url, hdr): LLAMADAS.append(url); return {"asin": ASIN, "summaries": [{"marketplaceId": server.SPAPI_ES_MARKETPLACE, "itemName": "Producto ficticio"}]}
def fake_post(url, data, hdr): return {"access_token": "FAKE-ACCESS", "expires_in": 3600, "token_type": "bearer"}
server._amz_transport = fake_transport; server._amz_post = fake_post
def reset(**env):
    for k in [k for k in os.environ if k.startswith("AMAZON_PRO_") and k not in ("AMAZON_PRO_PUBLIC_HOST", "AMAZON_PRO_NO_WORKER")]: del os.environ[k]
    os.environ.update(CRED); os.environ.update(env); LLAMADAS.clear()
def leer(op="catalog_item", **p):
    try: return "ok", server.amazon_leer("sp-api", op, p)
    except server.Blocked as e: return "blocked", str(e)
    except C.ConectorError as e: return "conector", str(e)
reset(AMAZON_PRO_SPAPI_OWN_ASINS=ASIN)
r = leer(asin=ASIN, marketplaceIds=server.SPAPI_ES_MARKETPLACE)
check("B1 sin doble activación (CONNECTORS+LIVE) NO sale ninguna petición", r[0] != "ok" and not LLAMADAS, r)
reset(AMAZON_PRO_SPAPI_OWN_ASINS=ASIN, AMAZON_PRO_CONNECTORS="sp-api")
r = leer(asin=ASIN); check("B2 con solo CONNECTORS (sin LIVE_SPAPI) tampoco", r[0] != "ok" and not LLAMADAS, r)
reset(AMAZON_PRO_SPAPI_OWN_ASINS=ASIN, AMAZON_PRO_LIVE_SPAPI="1")
r = leer(asin=ASIN); check("B3 con solo LIVE_SPAPI (sin CONNECTORS) tampoco", r[0] != "ok" and not LLAMADAS, r)
reset(AMAZON_PRO_CONNECTORS="sp-api", AMAZON_PRO_LIVE_SPAPI="1")
r = leer(asin=ASIN); check("B4 allowlist de ASIN VACÍA ⇒ deny-by-default (nada sale)", r[0] == "blocked" and not LLAMADAS, r)
reset(AMAZON_PRO_CONNECTORS="sp-api", AMAZON_PRO_LIVE_SPAPI="1", AMAZON_PRO_SPAPI_OWN_ASINS=ASIN)
r = leer(asin=OTRO); check("B5 ASIN fuera de la allowlist ⇒ Blocked, sin petición", r[0] == "blocked" and not LLAMADAS, r)
r = leer(asin=ASIN + ",", ); check("B5b ASIN con separadores/ruido no se cuela", leer(asin=ASIN + ",B0TESTBBBB")[0] == "blocked" and leer(asin="")[0] == "blocked" and leer()[0] == "blocked" and not LLAMADAS)
for op in ("orders", "inventory", "finance_events", "finance_groups", "finance_transactions", "reports_list", "report_document", "report_download", "catalog_search", "participations"):
    r = leer(op, asin=ASIN); check("B6 operación %s fuera del alcance cloud ⇒ Blocked sin petición" % op, r[0] == "blocked" and not LLAMADAS, r)
reset(AMAZON_PRO_CONNECTORS="sp-api", AMAZON_PRO_LIVE_SPAPI="1", AMAZON_PRO_SPAPI_OWN_ASINS=ASIN + "," + OTRO)
r = leer(asin=ASIN, marketplaceIds="A1PA6795UKMFR9", includedData="attributes,relationships,salesRanks", locale="de_DE", pageSize="50")
u = urllib.parse.urlparse(LLAMADAS[0]) if LLAMADAS else None; qs = urllib.parse.parse_qs(u.query) if u else {}
check("B7 ASIN autorizado ⇒ UNA petición GET ficticia al host UE y a getCatalogItem", r[0] == "ok" and len(LLAMADAS) == 1 and u.hostname == H and u.path == "/catalog/2022-04-01/items/" + ASIN, (r, LLAMADAS))
check("B8 el cliente NO puede elegir mercado ni datos: marketplace forzado a España y includedData=summaries", qs == {"marketplaceIds": [server.SPAPI_ES_MARKETPLACE], "includedData": ["summaries"]}, qs)
check("B9 el mercado forzado es Amazon España (A1RKKUPIHCS9HS)", server.SPAPI_ES_MARKETPLACE == "A1RKKUPIHCS9HS")
check("B10 una sola operación expuesta en cloud: catalog_item", server.CLOUD_SPAPI_READS == frozenset({"catalog_item"}))
check("B11 ningún intento tocó la red real", not RED)
# ---------------------------------------------------------------- C. otros servicios fuera de alcance
reset(AMAZON_PRO_CONNECTORS="sp-api,ads,keepa", AMAZON_PRO_LIVE_SPAPI="1", AMAZON_PRO_LIVE_ADS="1", AMAZON_PRO_ADS_CLIENT_ID="x", AMAZON_PRO_ADS_CLIENT_SECRET="x", AMAZON_PRO_ADS_REFRESH_TOKEN="x")
check("C1 Ads no figura entre conectores habilitados en cloud aunque se configure por error", "ads" not in server.enabled_connectors())
try: server.amazon_leer("ads", "profiles", {}); ok_ = False
except server.Blocked: ok_ = True
check("C2 amazon_leer('ads') ⇒ Blocked", ok_ and not LLAMADAS)
check("C3 la prueba de conexión de SP-API y Ads en cloud no hace red ('SIN_PRUEBA')", server.run_test("sp-api") == (False, "SIN_PRUEBA") and server.run_test("ads") == (False, "SIN_PRUEBA"))
check("C4 Keepa no se activa por este plan (servicio fuera de alcance: no figura en SP-API ni se llama)", not any("keepa" in u_ for u_ in LLAMADAS))
# ---------------------------------------------------------------- D. fugas: mensajes de error y salida sin secretos
reset(AMAZON_PRO_CONNECTORS="sp-api", AMAZON_PRO_LIVE_SPAPI="1", AMAZON_PRO_SPAPI_OWN_ASINS=ASIN)
def boom_transport(url, hdr): raise C.ConectorError("HTTP 403 token=" + "fake-refresh")
server._amz_transport = boom_transport
st_, msg = leer(asin=ASIN)
ok_run, cod = server.run_test("sp-api")
check("D1 run_test devuelve códigos fijos (nunca texto de excepción)", re.fullmatch(r"[A-Z_0-9]+", cod) is not None)
server._amz_transport = fake_transport; reset(AMAZON_PRO_CONNECTORS="sp-api", AMAZON_PRO_LIVE_SPAPI="1", AMAZON_PRO_SPAPI_OWN_ASINS=ASIN)
r = leer(asin=ASIN); txt = json.dumps(r[1], default=str)
check("D2 la respuesta de lectura no contiene credenciales ni access_token", r[0] == "ok" and not re.search(r"fake-secret|fake-refresh|FAKE-ACCESS|client_secret|refresh_token", txt))
check("D3 el estado público de conectores no expone valores de credenciales", not re.search(r"fake-secret|fake-refresh|fake-id", json.dumps(server.status(), default=str)))
_out.write("%d/%d OK\n" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
