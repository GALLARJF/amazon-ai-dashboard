#!/usr/bin/env python3
"""Amazon Pro Intelligence V0.3 — servidor local endurecido (hereda las garantías de V0.2 y añade API autenticada).

Garantías (verificadas en tests/security_test.py):
  * Escucha SOLO en 127.0.0.1.
  * Sirve únicamente una lista blanca de archivos estáticos (index.html, styles.css, js/*.js).
  * Conectores externos DESHABILITADOS por defecto. Se habilitan explícitamente con
    AMAZON_PRO_CONNECTORS="keepa,sp-api,ads" (lista). Sin eso no se hace ninguna llamada de red.
  * La prueba de un conector es POST + cabecera X-Admin-Token + Origin/Host locales + JSON + límite de frecuencia.
  * Ninguna respuesta contiene secretos: solo se informa de qué variables FALTAN (nombres, nunca valores).
  * Toda llamada saliente pasa por guarded_request(): lista blanca de operaciones de SOLO LECTURA.
    No existe código para cambiar precios, campañas ni publicaciones.
Uso: python3 server.py [puerto]
"""
import csv, hashlib, hmac, io, json, os, re, secrets, sys, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backend import bench7 as B7, api_k4 as API4K, api6 as API6, api7 as API7, api_comercial as API8, ai as AI, coworkers as COW, engine as ENG, pilot as PILOT, synthetic as SY, envfile as ENVF, keepa as KP, activcore as AC, eu as EU, eu_director as EUD, catalog as CT, discovery as DSC, k3 as K3M, k3_service as K3S
from backend.director import Director
from backend.auth_policy import load_factors
from backend.login_limit import LoginLimit
from backend import security_monitor as MON
from backend.store import Store, Forbidden
from backend import conectores100 as C
from backend import identidad as ID

ROOT = os.path.dirname(os.path.abspath(__file__))
HOST = os.environ.get("AMAZON_PRO_BIND", "127.0.0.1")   # V1.0 cloud: 0.0.0.0 detrás del proxy HTTPS del proveedor
PUBLIC_HOST = (os.environ.get("AMAZON_PRO_PUBLIC_HOST") or os.environ.get("RENDER_EXTERNAL_HOSTNAME") or "").strip().lower()   # p. ej. mi-app.onrender.com (sin esquema)
CLOUD = bool(PUBLIC_HOST)
STAGING = MON.staging_declared()   # entorno de auditoría: datos sintéticos, SOLO LECTURA, sin servicios de pago
STAGING_LABEL = "STAGING · DATOS SINTÉTICOS · NO USAR PARA DECISIONES REALES"
FORBIDDEN_ENV = ("KEEPA_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AMAZON_PRO_AI_API_KEY",
                 "AMAZON_PRO_SPAPI_CLIENT_ID", "AMAZON_PRO_SPAPI_CLIENT_SECRET", "AMAZON_PRO_SPAPI_REFRESH_TOKEN",
                 "AMAZON_PRO_ADS_CLIENT_ID", "AMAZON_PRO_ADS_CLIENT_SECRET", "AMAZON_PRO_ADS_REFRESH_TOKEN",
                 "AMAZON_PRO_LIVE_SPAPI", "AMAZON_PRO_LIVE_ADS", "H10_API_KEY")   # convención ÚNICA de variables de Amazon (Corrección 4.1)


def staging_guard():
    """STAGING no arranca si hay claves de servicios de pago, y fuerza IA/Keepa/trabajador desactivados. Devuelve las variables prohibidas encontradas (solo nombres)."""
    bad = [k for k in FORBIDDEN_ENV if os.environ.get(k)]
    if bad:
        return bad
    os.environ["AMAZON_PRO_AI_ENABLE"] = "0"; os.environ["AMAZON_PRO_KEEPA_ENABLE"] = "0"; os.environ["AMAZON_PRO_NO_WORKER"] = "1"
    return []


if "amazon-pro-intelligence-staging-7cna.onrender.com" in (
    PUBLIC_HOST, os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip().lower()
) and not STAGING:
    sys.exit("Este servicio requiere AMAZON_PRO_STAGING=1.")
if os.environ.get("AMAZON_PRO_SIMULATION") not in (None, ""):   # 013: el modo SIMULACIÓN es del laboratorio (CLI/tests), NUNCA un servicio con sesiones: este servidor se niega a arrancar
    sys.exit("AMAZON_PRO_SIMULATION está definida: el modo simulación no es compatible con el servicio web (usa «python -m backend.simlab»).")
if STAGING:
    forbidden = staging_guard()
    if forbidden:
        sys.exit("STAGING: variables prohibidas: " + ", ".join(forbidden))

CONNECTORS = {
    "sp-api": {"label": "Amazon SP-API", "env": ["AMAZON_PRO_SPAPI_CLIENT_ID", "AMAZON_PRO_SPAPI_CLIENT_SECRET", "AMAZON_PRO_SPAPI_REFRESH_TOKEN"], "live": "AMAZON_PRO_LIVE_SPAPI",
               "note": "Lectura: token LWA + marketplaceParticipations (EU). Doble activación: AMAZON_PRO_CONNECTORS y AMAZON_PRO_LIVE_SPAPI=1."},
    "ads": {"label": "Amazon Ads API", "env": ["AMAZON_PRO_ADS_CLIENT_ID", "AMAZON_PRO_ADS_CLIENT_SECRET", "AMAZON_PRO_ADS_REFRESH_TOKEN"], "live": "AMAZON_PRO_LIVE_ADS",
            "note": "Lectura: token LWA + GET /v2/profiles (EU). Doble activación: AMAZON_PRO_CONNECTORS y AMAZON_PRO_LIVE_ADS=1."},
    "keepa": {"label": "Keepa", "env": ["KEEPA_API_KEY"], "note": "Prueba de solo lectura: GET /token."},
    "helium10": {"label": "Helium 10", "env": ["H10_API_KEY"], "note": "Sin API pública verificada: usar importación CSV."},
}
TESTABLE = {"sp-api", "ads", "keepa"}

# ---- Única vía de salida a Internet: lista blanca de operaciones de SOLO LECTURA ----------------
# (La única operación POST es el intercambio del refresh_token por un access_token LWA: no modifica nada comercial.)
READ_ONLY_ALLOW = [
    ("GET", "api.keepa.com", "/token"),
    ("POST", "api.amazon.com", "/auth/o2/token"),
]
# Amazon: las rutas de lectura salen de la lista blanca del adaptador (backend/conectores100.py): una única fuente de verdad. Solo GET.
for _svc in C.SERVICIOS.values():
    for _h in _svc["hosts"]:
        for _rx in _svc["rutas"]:
            READ_ONLY_ALLOW.append(("GET", _h, re.compile(_rx)))
READ_ONLY_ALLOW.append(("GET", C.DL_HOST, re.compile(r"^/.*$")))   # descarga de informes SP-API ya generados (URL prefirmada de S3)


DASH_LINES = {"all", "phivital", "cosm", "home", "agri", "tech"}
DASH_SUBS = {"all", "sup", "dep"}
DASH_REGIONS = {"all": {"all", "ES", "DE", "FR", "IT", "US"}, "eu": {"all", "ES", "DE", "FR", "IT"}, "am": {"all", "US"}}
DASH_PERIODS = {"dia", "semana", "mes", "anio"}


def validate_dash_context(c, allowed_products=None, server_scope=None, server_mode="demo"):
    """Contexto de filtros del dashboard enviado al Director IA: lista blanca estricta, sin texto libre.
    014: TODOS los valores deben ser cadenas (un JSON hostil —listas, objetos, números, null— da 400, nunca 500); fechas de CALENDARIO reales y rango ≤ 400 días;
    el producto no demo debe pertenecer al catálogo AUTORIZADO de la sesión (`allowed_products`), los ids demo-* solo en modo demo; `scope` y `mode` los DERIVA EL SERVIDOR
    (`server_scope`, `server_mode`): lo que envíe el cliente se valida como texto pero se descarta."""
    import re as _re, datetime as _dt
    keys = {"line", "sub", "region", "country", "period", "product", "from", "to", "gran", "scope", "mode", "channel"}
    if not isinstance(c, dict) or set(c) - keys: return None, "campos no permitidos"
    if any(not isinstance(v, str) for v in c.values()): return None, "los valores deben ser texto"
    o = {"line": c.get("line", "all"), "sub": c.get("sub", "all"), "region": c.get("region", "all"), "country": c.get("country", "all"), "period": c.get("period", "mes")}
    if o["line"] not in DASH_LINES or o["sub"] not in DASH_SUBS or o["region"] not in DASH_REGIONS: return None, "valor fuera de catálogo"
    if o["period"] not in DASH_PERIODS and o["period"] != "custom": return None, "valor fuera de catálogo"
    if o["country"] not in DASH_REGIONS[o["region"]]: return None, "país incompatible con la región"
    if o["sub"] != "all" and o["line"] != "phivital": return None, "subdivisión solo para PHIVITAL"
    prod = c.get("product", "all")   # identificador estable (nunca texto libre)
    if not _re.fullmatch(r"all|[A-Za-z0-9_.:-]{1,64}", prod): return None, "producto no válido"
    if prod.startswith("demo-"):
        if not _re.fullmatch(r"demo-[a-z]+-[1-9]", prod): return None, "producto no válido"
        if server_mode != "demo": return None, "producto de demostración fuera del modo demo"
        if o["line"] not in ("all", prod.split("-")[1]): return None, "producto incompatible con la división"
    elif prod != "all" and (allowed_products is None or prod not in allowed_products): return None, "producto no autorizado"
    o["product"] = prod
    ch = c.get("channel", CH18.CANAL_DEFECTO)   # PRO-018: canal contextual; por defecto Amazon (alcance original); lista blanca de la taxonomía
    if ch not in CH18.taxonomia(): return None, "canal fuera de taxonomía"
    o["channel"] = ch
    d = {}
    for k in ("from", "to"):
        v = c.get(k, "")
        if v != "":
            if not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", v): return None, "fecha no válida"
            try: d[k] = _dt.date.fromisoformat(v)
            except ValueError: return None, "fecha inexistente en el calendario"
            if not (_dt.date(2000, 1, 1) <= d[k] <= _dt.date(2100, 12, 31)): return None, "fecha fuera de rango"
        o[k] = v
    if o["period"] == "custom":
        if "from" not in d or "to" not in d: return None, "el rango personalizado necesita desde y hasta"
        if d["from"] > d["to"]: return None, "rango de fechas incoherente"
        if (d["to"] - d["from"]).days > 400: return None, "rango demasiado largo (máx. 400 días)"
    if c.get("gran", "dia") not in ("dia", "semana", "mes"): return None, "granularidad no válida"
    o["gran"] = c.get("gran", "dia")
    if len(c.get("scope", "")) > 200 or c.get("mode", "demo") not in ("demo", "real"): return None, "ámbito o modo no válido"
    o["mode"] = server_mode if server_mode in ("demo", "real") else "demo"
    o["scope"] = str(server_scope or "")[:80]
    return o, None


import json as _json18, datetime as _datetime
from backend import canales018 as CH18
_CH18_REG = [None]


def _registro_canales():
    """PRO-018: registro de fuentes de canal. FAIL-CLOSED: solo con AMAZON_PRO_CANALES_MOCK=1 (y fuera del modo real) hay fuente mock sintética; todo lo demás es NoConectada."""
    if os.environ.get("AMAZON_PRO_CANALES_MOCK") != "1" or not STAGING: return None
    if _CH18_REG[0] is None:
        fx = _json18.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "contratos", "canales_v1_fixture_sintetico.json"), encoding="utf-8"))["registros"]
        reg = CH18.Registro()
        for ch in ("amazon", "web-propia", "distribucion-b2b"):
            reg.alta(ch, CH18.FuenteMock([x for x in fx if x["channel"] == ch], habilitada=True))
        _CH18_REG[0] = reg
    return _CH18_REG[0]


from backend import inventario019 as INV19, crm019 as CRM19
_P19 = [None]


def _estado_pro19():
    """PRO-019: inventario + CRM mock. FAIL-CLOSED: solo con AMAZON_PRO_INVENTARIO_MOCK=1 y STAGING; si no ⇒ None (403). Datos 100 % sintéticos, en memoria, sin red."""
    if os.environ.get("AMAZON_PRO_INVENTARIO_MOCK") != "1" or not STAGING: return None
    if _P19[0] is None:
        cta = os.environ.get("AMAZON_PRO_INVENTARIO_CUENTA", "catalogo-aht")   # cuenta a la que pertenecen los datos SINTÉTICOS (el resto de cuentas no ve nada: aislamiento)
        if not re.fullmatch(r"[A-Za-z0-9_.:\-]{1,64}", cta): cta = "catalogo-aht"
        L, ventas, cfg = INV19.escenario_sintetico(cta, variante="alerta" if os.environ.get("AMAZON_PRO_INVENTARIO_ESCENARIO") == "alerta" else "base"); crm = CRM19.CRMMock(habilitado=True)
        for r in CRM19.crm_escenario(cta): crm.ingerir(r)
        _P19[0] = {"ledger": L, "ventas": ventas, "cfg": cfg, "crm": crm, "corte": "2026-12-28T23:59"}
    return _P19[0]


from backend import persist020 as PER20, ingesta020 as ING20
_P20 = {"ldb": None, "cache": {}}


def _persistente_activo():
    """PRO-020: lectura del inventario PERSISTENTE. FAIL-CLOSED: bandera + STAGING + ruta de BD explícita. El servidor HTTP NUNCA escribe (ingesta solo por herramienta autorizada)."""
    return os.environ.get("AMAZON_PRO_INVENTARIO_PERSISTENTE") == "1" and STAGING and bool(os.environ.get("AMAZON_PRO_INVENTARIO_DB"))


def _ldb20():
    if _P20["ldb"] is None: _P20["ldb"] = PER20.LedgerDB(os.environ["AMAZON_PRO_INVENTARIO_DB"], solo_lectura=True)
    return _P20["ldb"]


def _estado_pro20(acct):
    """Estado de lectura de UNA cuenta desde la BD persistente (cacheado por la última secuencia de eventos/registros). Devuelve None si la BD no está migrada."""
    ldb = _ldb20(); cx = ldb.cx()
    try:
        if cx.execute("SELECT COUNT(*) FROM mig020").fetchone()[0] < 2: return None
        k = (acct, cx.execute("SELECT COALESCE(MAX(seq),0) FROM inv_event WHERE account=?", (acct,)).fetchone()[0], cx.execute("SELECT COALESCE(MAX(seq),0) FROM ing_registro WHERE account=?", (acct,)).fetchone()[0],
             cx.execute("SELECT COUNT(*) FROM cat_item WHERE account=?", (acct,)).fetchone()[0])
    except Exception: return None
    c = _P20["cache"].get(acct)
    if c is None or c["k"] != k:
        ing = ING20.Ingestor(ldb, permitida=False); crm = ing.libro_cuenta(acct); ult = ldb.ultimo(acct)
        corte = (os.environ.get("AMAZON_PRO_INVENTARIO_CORTE") or ((ult["ts"][:10] + "T23:59") if ult else _datetime.date.today().isoformat() + "T23:59"))
        c = _P20["cache"][acct] = {"k": k, "ledger": ldb.ledger(acct), "ventas": list(crm.libro.reg.values()), "cfg": ldb.catalogo_cfg(acct), "crm": crm, "corte": corte, "persistente": True, "ing": ing}
    return c


def _fuente_resumen(e19, acct):
    """Frescura y estado de las fuentes para la tarjeta (sin ids de origen ni payloads)."""
    ef = e19["ing"].estado_fuentes(acct); ult = _ldb20().ultimo(acct); fs = [f for f in ef["fuentes"] if f["estado"] != "no_conectada"]
    peor = "sin_datos" if not fs else ("desfasada" if any(f["estado"] in ("desfasada", "sin_datos", "deshabilitada") for f in fs) else "al_dia")
    return {"modo": "persistente (SIMULACIÓN: datos sintéticos)", "estado": peor, "frescura_horas": max([f["frescura_horas"] for f in fs if f["frescura_horas"] is not None], default=None),
            "ultimo_evento": None if not ult else ult["ts"], "conflictos_abiertos": ef["conflictos_abiertos"], "no_conectadas": [f["source"] for f in ef["fuentes"] if f["estado"] == "no_conectada"]}


class Blocked(Exception):
    pass


def _open(req, timeout):  # punto de sustitución en tests (sin red)
    return urllib.request.urlopen(req, timeout=timeout)


CLOUD_CLOSED_CONNECTORS = frozenset({"ads"})   # Amazon Ads no está autorizado en cloud: cerrado en 5 puntos (habilitación, lectura, prueba, catálogo de operaciones y transporte)
_ADS_HOSTS = frozenset(h for h in C.SERVICIOS["ads"]["hosts"])
_SPAPI_CLOUD_PATH = re.compile(r"^/catalog/2022-04-01/items/[A-Z0-9]{10}$")


def _cloud_denied(u):
    """Defensa en profundidad en el transporte: en cloud ni Ads ni ninguna ruta SP-API distinta de getCatalogItem, aunque otra capa fallase."""
    if not CLOUD: return False
    if u.hostname in _ADS_HOSTS: return True
    if u.hostname in C.SERVICIOS["spapi"]["hosts"] and not _SPAPI_CLOUD_PATH.match(u.path): return True
    return False


def _allowed(method, u):
    if _cloud_denied(u): return False
    for m, h, p in READ_ONLY_ALLOW:
        if method != m: continue
        hok = h.match(u.hostname or "") if hasattr(h, "match") else u.hostname == h
        pok = p.match(u.path) if hasattr(p, "match") else u.path == p
        if hok and pok: return True
    return False


def guarded_request(method, url, data=None, headers=None, timeout=15, raw=False):
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or not _allowed(method, u):
        raise Blocked("operación no permitida (solo lectura)")
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with _open(req, timeout) as r:
        return r.status, (r.read(C.MAX_DL_BYTES + 1) if raw else r.read().decode("utf-8", "replace"))


# ---- Capa de servicio de lectura de Amazon (usa el adaptador; TODA salida pasa por guarded_request) ----
AMZ = {"sp-api": "spapi", "ads": "ads"}
CLOUD_SPAPI_READS = frozenset({"catalog_item"})
SPAPI_ES_MARKETPLACE = "A1RKKUPIHCS9HS"
def _amz_transport(url, hdr): return json.loads(guarded_request("GET", url, headers=hdr)[1])
def _amz_post(url, data, hdr): return json.loads(guarded_request("POST", url, data, hdr)[1])
def _amz_download(url): return guarded_request("GET", url, raw=True, timeout=30)[1]


def amazon_leer(conn, op, params, max_pages=None):
    """Única función con la que la aplicación lee de Amazon: doble activación (AMAZON_PRO_CONNECTORS + AMAZON_PRO_LIVE_*) y solo operaciones de lectura declaradas."""
    if CLOUD and conn in CLOUD_CLOSED_CONNECTORS:
        raise Blocked("servicio fuera del alcance cloud")
    if CLOUD and conn == "sp-api":
        if op not in CLOUD_SPAPI_READS:
            raise Blocked("operación fuera del alcance SP-API cloud")
        allowed_asins = {
            entry.strip()
            for entry in os.environ.get("AMAZON_PRO_SPAPI_OWN_ASINS", "").split(",")
            if entry.strip()
        }
        asin = params.get("asin")
        if not isinstance(asin, str) or asin not in allowed_asins:
            raise Blocked("ASIN fuera del catálogo autorizado")
        params = {"asin": asin, "marketplaceIds": SPAPI_ES_MARKETPLACE, "includedData": "summaries"}
    svc = C.Conector(AMZ[conn], os.environ)
    return svc.leer(op, params, modo="REAL", habilitado=conn in enabled_connectors(), transport=_amz_transport, post=_amz_post, download=_amz_download, max_pages=max_pages or C.MAX_PAGES_DEFAULT)


def run_test(name):
    """Devuelve (ok, código_fijo). NUNCA devuelve texto de excepciones (podrían contener secretos)."""
    try:
        if name == "keepa":
            s, t = guarded_request("GET", "https://api.keepa.com/token?key=" + urllib.parse.quote(os.environ.get("KEEPA_API_KEY") or os.environ.get("KEEPA_KEY") or ""))
            return s == 200 and "tokensLeft" in t, "KEEPA_HTTP_%d" % s
        if name in AMZ:
            if CLOUD and name in CLOUD_CLOSED_CONNECTORS | {"sp-api"}:
                return False, "SIN_PRUEBA"
            amazon_leer(name, "participations" if name == "sp-api" else "profiles", {})
            return True, ("SPAPI" if name == "sp-api" else "ADS") + "_HTTP_200"
        return False, "SIN_PRUEBA"
    except Blocked:
        return False, "BLOQUEADO_SOLO_LECTURA"
    except C.ConectorError as e:
        return False, ("HTTP_%d" % e.http) if e.http else ("BLOQUEADO_SOLO_LECTURA" if "Blocked" in str(e) else "ERROR_DE_RED_O_RESPUESTA")
    except urllib.error.HTTPError as e:
        return False, "HTTP_%d" % e.code
    except Exception:  # noqa — deliberadamente sin detalle
        return False, "ERROR_DE_RED_O_RESPUESTA"


# ---- Estado --------------------------------------------------------------------------------------
LAST = {}
STATE = {"admin_token": None, "recent": [], "cool": {}}


def enabled_connectors():
    if STAGING: return set()   # staging: ningún conector activo, pase lo que pase con las variables
    en = {x.strip() for x in os.environ.get("AMAZON_PRO_CONNECTORS", "").split(",") if x.strip()} & set(CONNECTORS)
    return en - CLOUD_CLOSED_CONNECTORS if CLOUD else en   # Ads: cerrado por defecto en cloud aunque figure por error en AMAZON_PRO_CONNECTORS


def status():
    en = enabled_connectors(); out = []
    for k, c in CONNECTORS.items():
        missing = [e for e in c["env"] if not os.environ.get(e)]
        if k == "helium10":
            st = "SIN API VERIFICADA"
        elif k not in en:
            st = "DESHABILITADO (por defecto)"
        elif missing:
            st = "HABILITADO · SIN CREDENCIALES"
        elif c.get("live") and os.environ.get(c["live"]) != "1":
            st = "HABILITADO · LECTURA REAL DESACTIVADA (%s)" % c["live"]
        elif k in LAST:
            st = "CONECTADO (prueba real OK)" if LAST[k]["ok"] else "ERROR EN PRUEBA"
        else:
            st = "HABILITADO · SIN PROBAR"
        out.append({"id": k, "label": c["label"], "enabled": k in en, "status": st, "missing": missing if k in en else [e for e in c["env"]],
                    "note": c["note"], "testable": k in TESTABLE and k in en and not missing and (not c.get("live") or os.environ.get(c["live"]) == "1"), "live": (os.environ.get(c["live"]) == "1") if c.get("live") else None, "last_test": LAST.get(k)})
    return {"connectors": out, "write_actions": "NO IMPLEMENTADAS (solo lectura)", "default": "conectores deshabilitados"}


# ---- Estado V0.3 ---------------------------------------------------------------------------------
APP = {"store": None, "director": None, "cfg_fn": AI.config}
CSV_FIELDS = ["name", "asin", "priceGross", "shipping", "packUnits", "contentValue", "source", "date", "rating", "reviews"]
MAX_BODY = 1_500_000
KIND_WRITE = {"dossier"}


def parse_competitors_csv(text):
    """CSV de competidores → (filas, avisos). Acepta ',' o ';'. Nunca inventa: celdas vacías → None y el motor las excluirá con motivo."""
    text = text.lstrip("﻿")
    first = text.splitlines()[0] if text.strip() else ""
    delim = ";" if first.count(";") > first.count(",") else ","
    rd = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = {(c or "").strip(): c for c in (rd.fieldnames or [])}
    warns = []
    missing = [c for c in ("name", "priceGross", "packUnits", "contentValue", "source", "date") if c not in cols]
    if missing:
        return [], ["Faltan columnas obligatorias: " + ", ".join(missing)]
    rows = []
    for ln, r in enumerate(rd, start=2):
        if len(rows) >= 500:
            warns.append("Límite de 500 filas: resto ignorado"); break
        def f(k):
            v = (r.get(cols.get(k, k)) or "").strip()
            if v == "":
                return None
            try:
                return float(v.replace(",", ".")) if (delim == ";" or v.count(",") == 1 and "." not in v) else float(v)
            except ValueError:
                warns.append(f"Línea {ln}: «{k}» no numérico ({v[:20]}) → vacío"); return None
        row = {"name": (r.get(cols["name"]) or "").strip()[:120], "asin": (r.get(cols.get("asin", "asin")) or "").strip()[:20], "priceGross": f("priceGross"), "shipping": f("shipping") if "shipping" in cols else 0,
               "packUnits": f("packUnits"), "contentValue": f("contentValue"), "source": (r.get(cols["source"]) or "").strip()[:120], "date": (r.get(cols["date"]) or "").strip()[:10]}
        for k in ("rating", "reviews"):
            if k in cols:
                row[k] = f(k)
        rows.append(row)
    return rows, warns


# ---- HTTP ----------------------------------------------------------------------------------------
STATIC_OK = re.compile(r"^/(js/[a-z0-9_\-]+\.js)$")
JS_PUBLICOS = frozenset({"js/acceso.js", "js/alta.js"})   # ONBOARDING-010: únicos scripts servidos sin sesión (formularios; sin datos)
PAGINAS = {"/alta": "alta.html"}   # ONBOARDING-004: página pública de alta (sin datos; el token viaja en el fragmento #, nunca en la ruta)
# Perfil ejecutivo (VIEWER): lista CERRADA de lecturas; cualquier otra ruta se deniega por el servidor (no se usa el rol administrador efectivo)
VIEWER_GET = frozenset({"/api/me", "/api/accounts", "/api/ai/status", "/api/amazon/ops", "/api/catalog", "/api/discovery/last", "/api/news", "/api/status",
                        "/api/eu/overview", "/api/eu/economics", "/api/eu/benchmark", "/api/eu/k3", "/api/eu/k3/consultas"})
VIEWER_PROD = os.environ.get("AMAZON_PRO_VIEWER_PRODUCCION") == "1"   # lectura ejecutiva en producción: apagada por defecto
VIEWER_GET_PREFIX = ("/api/eu/k3/", "/api/v13/", "/api/v06/", "/api/v07/", "/api/v08/", "/api/k4/", "/api/bench7/")   # paneles de lectura del producto; los handlers siguen exigiendo rol (p. ej. admin) en lo sensible
VIEWER_GET_DENY = ("/api/v07/respaldo", "/api/v06/ai/calls", "/api/keepa/")   # respaldo (hashes/sesiones), llamadas IA y Keepa: nunca para el visor
ALTA_POST = frozenset({"/api/alta/canjear", "/api/alta/contrasena", "/api/alta/confirmar"})
ADMIN_POST = frozenset({"/api/admin/reauth", "/api/admin/invitar", "/api/admin/invitacion/revocar", "/api/admin/invitacion/reemitir", "/api/admin/usuario/suspender", "/api/admin/usuario/reactivar",
                        "/api/admin/usuario/sesiones", "/api/admin/usuario/recuperar"})
ADMIN_GET = frozenset({"/api/admin/usuarios", "/api/admin/invitaciones", "/api/admin/auditoria"})
if STAGING: READ_ONLY_ALLOW = []   # staging: ninguna salida a Internet
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
         ".png": "image/png", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json"}
# Iconos/manifest AHT PRO: lista CERRADA de rutas (ninguna ruta derivada de la petición), públicos (sin datos), sin service worker ni caché de datos autenticados
ICONOS = {"/favicon.ico": "assets/icons/favicon.ico", "/icons/favicon-32.png": "assets/icons/favicon-32.png", "/icons/apple-touch-icon.png": "assets/icons/apple-touch-icon.png",
          "/icons/icon-192.png": "assets/icons/icon-192.png", "/icons/icon-512.png": "assets/icons/icon-512.png", "/icons/icon-maskable-512.png": "assets/icons/icon-maskable-512.png",
          "/manifest.webmanifest": "assets/icons/manifest.webmanifest"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
SEC = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
       "Cross-Origin-Resource-Policy": "same-origin", "Cache-Control": "no-store"}
if CLOUD: SEC["Strict-Transport-Security"] = "max-age=31536000"
COOKIE = "apisid"


class H(BaseHTTPRequestHandler):
    server_version = "AmazonPro/0.3"
    sys_version = ""

    def _send(self, code, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        for k, v in {**SEC, **({"X-Env": "staging"} if STAGING else {}), **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code=200, extra=None):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode(), extra=extra)

    def _local_origin_ok(self):
        port = self.server.server_address[1]
        allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if CLOUD:   # solo el nombre público configurado, por HTTPS (el proxy del proveedor termina TLS)
            if (self.headers.get("Host") or "").lower() != PUBLIC_HOST or self.headers.get("X-Forwarded-Proto") != "https":
                return False
            o = self.headers.get("Origin")
            return o is None or o == "https://" + PUBLIC_HOST
        if (self.headers.get("Host") or "") not in allowed_hosts:   # protege contra DNS rebinding
            return False
        o = self.headers.get("Origin")
        return o is None or o in {f"http://{h}" for h in allowed_hosts}

    def _token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    def _sess(self, write=False, logout=False):
        s = APP["store"].session(self._token())
        if not s:
            self._json({"error": "sesión requerida"}, 401); return None
        if s["role"] == "viewer":   # SOLO LECTURA: nunca escribe; para leer se comporta como administrador (sin secretos: el admin tampoco los ve)
            if write and not logout:
                return self._viewer_denied()
            if write:   # cerrar su propia sesión: permitido, con CSRF
                if not hmac.compare_digest(self.headers.get("X-CSRF-Token") or "", s["csrf"]):
                    self._json({"error": "CSRF inválido"}, 403); return None
                return s
            path = urllib.parse.urlsplit(self.path).path
            if CLOUD and not (STAGING or VIEWER_PROD):   # producción: denegado salvo habilitación explícita
                return self._viewer_denied()
            if path.startswith(VIEWER_GET_DENY) or not (path in VIEWER_GET or path.startswith(VIEWER_GET_PREFIX)):   # lista cerrada de rutas de lectura
                return self._viewer_denied()
            accs = s["accounts"] or [r["id"] for r in APP["store"].db.execute("SELECT id FROM accounts").fetchall()]
            return {**s, "viewer": True, "accounts": accs}   # el rol sigue siendo viewer: ya NO se eleva a administrador
        if write and not hmac.compare_digest(self.headers.get("X-CSRF-Token") or "", s["csrf"]):
            self._json({"error": "CSRF inválido"}, 403); return None
        return s

    # -------- ONBOARDING-004: identidad --------
    def _ident(self):
        ident = APP.get("ident")
        if not ident:
            self._json({"error": "no encontrado"}, 404)
        return ident

    def _admin_session(self, write):
        """Sesión REAL de administrador (nunca el viewer elevado); en escritura exige CSRF."""
        s = APP["store"].session(self._token())
        if not s:
            self._json({"error": "sesión requerida"}, 401); return None
        if s["role"] != "admin":
            try: APP["store"].audit(None, s["username"], "admin.denied", {"path": urllib.parse.urlsplit(self.path).path})
            except Exception: pass
            self._json({"error": "solo administrador"}, 403); return None
        if write and not hmac.compare_digest(self.headers.get("X-CSRF-Token") or "", s["csrf"]):
            self._json({"error": "CSRF inválido"}, 403); return None
        return s

    def _admin_get(self, path):
        ident = self._ident()
        if not ident: return
        s = self._admin_session(False)
        if not s: return
        with ident.lock:
            if path == "/api/admin/usuarios": return self._json({"users": ident.users(), "roles": list(ID.INVITATION_ROLES)})
            if path == "/api/admin/invitaciones": return self._json({"invitations": ident.list_invitations()})
            return self._json({"audit": ident.audit_view()})

    def _ident_post(self, path):
        ident = self._ident()
        if not ident: return
        try:
            if path in ALTA_POST: return self._alta_post(ident, path)
            if path == "/api/me/password": return self._me_password(ident)
            return self._admin_post(ident, path)
        except ID.IdentityError as e:
            return self._json({"error": str(e)}, 400)

    def _alta_post(self, ident, path):
        b = self._body(max_bytes=4096)
        if b is None: return
        lim = APP["alta_limit"]
        if not lim.acquire(self.client_address[0]):
            return self._json({"error": "demasiados intentos; espera"}, 429, {"Retry-After": "60"})
        try:
            if path == "/api/alta/canjear":
                return self._json(ident.redeem2(b.get("token"), b.get("resume")))
            enroll = b.get("enroll")
            if path == "/api/alta/contrasena":
                uri, secret = ident.set_password(enroll, b.get("password"))
                try: svg = ID.qr_svg(uri)
                except Exception: raise ID.IdentityError("no se pudo generar el QR en el servidor")   # fail-closed: nunca se recurre a un servicio externo
                return self._json({"qr_svg": svg, "clave_manual": secret, "otpauth_uri": uri})   # uri: solo para "abrir en esta app" en el mismo móvil; misma sensibilidad que la clave manual; nunca por correo
            user, role = ident.confirm(enroll, b.get("code"))
            return self._json({"ok": True, "username": user, "role": role})
        finally:
            lim.release()

    def _me_password(self, ident):
        s = APP["store"].session(self._token())
        if not s: return self._json({"error": "sesión requerida"}, 401)
        if not hmac.compare_digest(self.headers.get("X-CSRF-Token") or "", s["csrf"]):
            return self._json({"error": "CSRF inválido"}, 403)
        b = self._body(max_bytes=4096)
        if b is None: return
        lim = APP["login_limit"]
        if not lim.acquire(s["username"].casefold()):
            return self._json({"error": "demasiados intentos; espera"}, 429, {"Retry-After": "60"})
        try: ident.change_password(s["username"], b.get("current"), b.get("otp"), b.get("new"))
        finally: lim.release()
        return self._json({"ok": True, "nota": "contraseña cambiada; todas tus sesiones se han cerrado: inicia sesión de nuevo"}, extra={"Set-Cookie": f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0" + ("; Secure" if CLOUD else "")})

    def _admin_post(self, ident, path):
        s = self._admin_session(True)
        if not s: return
        b = self._body(max_bytes=4096)
        if b is None: return
        tok = self._token(); adm = s["username"]
        if path == "/api/admin/reauth":
            lim = APP["login_limit"]
            if not lim.acquire(adm.casefold()):
                return self._json({"error": "demasiados intentos; espera"}, 429, {"Retry-After": "60"})
            try: ok = ident.reauth(tok, adm, b.get("password"), b.get("otp"))
            finally: lim.release()
            if not ok: return self._json({"error": "reautenticación fallida"}, 401)
            return self._json({"ok": True, "valida_segundos": ID.REAUTH_TTL})
        if not ident.recently_reauthed(tok):   # operaciones sensibles: contraseña + TOTP recientes
            return self._json({"error": "reautenticación requerida", "reauth": True}, 403)
        if path == "/api/admin/invitar":
            kind = "recuperacion" if b.get("kind") == "recuperacion" else "alta"
            token = ident.invite(adm, b.get("username"), b.get("role"), b.get("accounts") if b.get("accounts") is not None else [], b.get("ttl_hours", ID.DEFAULT_TTL_H), kind)
            host = PUBLIC_HOST if CLOUD else (self.headers.get("Host") or "")
            return self._json({"enlace": ("https://" if CLOUD else "http://") + host + "/alta#" + token, "nota": "se muestra UNA sola vez; envíalo por un canal privado"})
        if path == "/api/admin/invitacion/reemitir":   # ONBOARDING-013: invitación nueva (token nuevo) para un alta caducada/interrumpida/revocada; requiere reautenticación reciente como el resto
            token = ident.reissue(adm, int(b.get("id")) if str(b.get("id", "")).isdigit() else -1)
            host = PUBLIC_HOST if CLOUD else (self.headers.get("Host") or "")
            return self._json({"enlace": ("https://" if CLOUD else "http://") + host + "/alta#" + token, "nota": "se muestra UNA sola vez; envíalo por un canal privado"})
        if path == "/api/admin/invitacion/revocar":
            ident.revoke_invitation(adm, int(b.get("id")) if str(b.get("id", "")).isdigit() else -1); return self._json({"ok": True})
        if path == "/api/admin/usuario/recuperar":
            u = ident.st.db.execute("SELECT 1 FROM users WHERE username=?", (b.get("username"),)).fetchone()
            if not u: raise ID.IdentityError("usuario inexistente")
            token = ident.invite(adm, b.get("username"), None, [], b.get("ttl_hours", 24), "recuperacion")
            host = PUBLIC_HOST if CLOUD else (self.headers.get("Host") or "")
            return self._json({"enlace": ("https://" if CLOUD else "http://") + host + "/alta#" + token, "nota": "se muestra UNA sola vez; el titular fija contraseña y segundo factor nuevos"})
        user = b.get("username")
        if not isinstance(user, str): raise ID.IdentityError("usuario inválido")
        if path == "/api/admin/usuario/suspender": ident.set_active(adm, user, False); return self._json({"ok": True})
        if path == "/api/admin/usuario/reactivar": ident.set_active(adm, user, True); return self._json({"ok": True})
        return self._json({"ok": True, "sesiones_cerradas": ident.revoke_user_sessions(adm, user)})

    def _staging_denied(self):
        try:
            _s = APP["store"].session(self._token()); _v = bool(_s and _s["role"] == "viewer")
            APP["store"].audit(None, "viewer" if _v else "staging", "viewer.write_blocked" if _v else "staging.write_blocked", {"method": self.command})
        except Exception: pass
        return self._json({"error": "staging de solo lectura: ningún rol puede modificar ni ejecutar nada"}, 403) and None

    def _viewer_denied(self):
        read = self.command in ("GET", "HEAD")
        try: APP["store"].audit(None, "viewer", "viewer.read_blocked" if read else "viewer.write_blocked", {"method": self.command})
        except Exception: pass
        message = "lectura no permitida para el visor" if read else "solo lectura: el rol viewer no puede modificar ni ejecutar nada"
        return self._json({"error": message}, 403)

    def _body(self, max_bytes=MAX_BODY):
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            self._json({"error": "se requiere application/json"}, 415); return None
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0:
                raise ValueError
            if n > max_bytes:
                self._json({"error": "cuerpo demasiado grande"}, 413); return None
            b = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(b, dict):
                raise ValueError
            return b
        except Exception:
            self._json({"error": "JSON inválido"}, 400); return None

    def _acct(self, s, aid):
        if not isinstance(aid, str) or not APP["store"].can_access(s, aid):
            self._json({"error": "cuenta no permitida"}, 403); return None
        return aid

    # -------- GET --------
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); path = u.path; q = urllib.parse.parse_qs(u.query)
        if path == "/healthz":   # sin datos: solo para la comprobación de salud del proveedor
            return self._json({"ok": True})
        if not self._local_origin_ok():
            return self._json({"error": "origen no permitido"}, 403)
        if path == "/api/status":
            if CLOUD:   # exposición pública ≠ acceso sin autenticar: el estado de conectores (nombres de variables ausentes) exige sesión; fuera de staging, administrador
                _s = APP["store"].session(self._token())
                if not _s:
                    return self._json({"error": "sesión requerida"}, 401)
                if not STAGING and _s["role"] != "admin":
                    return self._json({"error": "solo administrador"}, 403)
            return self._json(status())
        if path in ADMIN_GET and APP.get("ident"):
            return self._admin_get(path)
        if path.startswith("/api/"):
            return self._api_get(path, q)
        if path in PAGINAS and APP.get("ident"):
            f = PAGINAS[path]
        elif path in ("/", "/index.html"):
            f = "index.html"
            if CLOUD and not APP["store"].session(self._token()):   # ONBOARDING-010: sin sesión válida SOLO la pantalla de acceso (ni dashboard, ni navegación, ni datos sintéticos)
                f = "acceso.html"
        elif path in ("/styles.css", "/styles7.css"):
            f = path[1:]
        elif path in ICONOS:
            f = ICONOS[path]
        else:
            m = STATIC_OK.match(path)
            f = m.group(1) if m else None
            if f and CLOUD and f not in JS_PUBLICOS and not APP["store"].session(self._token()):   # los scripts de la aplicación contienen datos de demostración: solo con sesión
                return self._json({"error": "sesión requerida"}, 401)
        if not f or not os.path.isfile(os.path.join(ROOT, f)):
            return self._json({"error": "no encontrado"}, 404)
        with open(os.path.join(ROOT, f), "rb") as fh:
            body = fh.read()
        if STAGING and f in ("index.html", "acceso.html"):   # etiqueta permanente, incrustada en el HTML (visible incluso antes de iniciar sesión)
            body = body.replace(b"<!--ENV-BANNER-->", ('<div id="envBanner" class="envbanner" role="status">' + STAGING_LABEL + '</div>').encode()).replace(b"<body>", b'<body class="staging">', 1)
        self._send(200, body, TYPES[os.path.splitext(f)[1]])

    do_HEAD = do_GET

    def _v06(self, method, path, q, b, s):
        if s.get("viewer") and method != "GET":   # segunda barrera
            return self._json({"error": "solo lectura"}, 403)
        try:
            r = (B7 if path.startswith("/api/bench7/") else API8 if path.startswith("/api/v08/") else API7 if path.startswith("/api/v07/") else API4K if path.startswith("/api/k4/") else API6).handle(APP, s, method, path, q, b)
        except PermissionError as e:
            return self._json({"error": str(e) or "no permitido"}, 403)
        except LookupError:
            return self._json({"error": "no encontrado"}, 404)
        except (ValueError, TypeError, KeyError) as e:
            return self._json({"error": str(e)[:240] or "petición inválida"}, 400)
        except Exception:
            return self._json({"error": "error interno"}, 500)
        if isinstance(r, tuple) and r and r[0] == "raw":
            return self._send(200, r[1], r[2], r[3])
        return self._json(r)

    def _amazon_get(self, path, q):
        """Lectura de Amazon (SP-API / Ads) SOLO LECTURA: GET interno que usa el adaptador. Sin conector habilitado y con LIVE=1 no hay ninguna salida de red."""
        s = self._sess()
        if not s: return
        if path == "/api/amazon/ops":
            ops = C.catalogo_ops()
            if CLOUD:
                ops["spapi"] = {name: ops["spapi"][name] for name in sorted(CLOUD_SPAPI_READS)}
                for closed in CLOUD_CLOSED_CONNECTORS: ops.pop(closed, None)
            return self._json({"solo_lectura": True, "operaciones": ops, "escritura": "NO IMPLEMENTADA"})
        if STAGING or (CLOUD and s["role"] != "admin"):
            return self._json({"error": "lectura externa no permitida"}, 403)
        one = lambda k: (q.get(k) or [""])[0]
        conn, op = one("service"), one("op")
        if conn not in AMZ: return self._json({"error": "servicio no válido (sp-api | ads)"}, 400)
        if conn not in enabled_connectors(): return self._json({"error": "conector deshabilitado (AMAZON_PRO_CONNECTORS)"}, 403)
        now = time.time(); STATE["amz"] = [t for t in STATE.get("amz", []) if now - t < 60]
        if len(STATE["amz"]) >= 20: return self._json({"error": "demasiadas lecturas; espera"}, 429, {"Retry-After": "30"})
        STATE["amz"].append(now)
        try: mp = int(one("max_pages") or C.MAX_PAGES_DEFAULT)
        except ValueError: mp = C.MAX_PAGES_DEFAULT
        params = {k: v[0] for k, v in q.items() if k not in ("service", "op", "max_pages") and v}
        try: out = amazon_leer(conn, op, params, mp)
        except C.ConectorError as e:
            gate = any(x in str(e) for x in ("desactivada", "no habilitado", "faltan credenciales"))
            return self._json({"error": str(e)[:200]}, 403 if gate else (e.http if e.http in (429, 403, 404) else 400))
        except Blocked: return self._json({"error": "operación no permitida (solo lectura)"}, 403)
        try: APP["store"].audit(None, s["username"], "amazon.read", {"service": conn, "op": op, "pages": out["paginas"]})
        except Exception: pass
        return self._json(out)

    def _api_get(self, path, q):
        st = APP["store"]
        if path == "/api/security/alerts":
            session = st.session(self._token())
            if not session:
                return self._json({"error": "sesión requerida"}, 401)
            if session["role"] != "admin":
                return self._json({"error": "solo administrador"}, 403)
            with st.lock:
                alerts = MON.summary(st.db)
            st.audit(None, session["username"], "security.alerts.view", {})
            return self._json({"deliveries": alerts})
        if path == "/api/security/channel-failures":
            session = st.session(self._token())
            if not session:
                return self._json({"error": "sesión requerida"}, 401)
            if session["role"] != "admin":
                return self._json({"error": "solo administrador"}, 403)
            with st.lock:
                failures = MON.channel_failures(st.db)
                health = MON.channel_health(st.db)
            st.audit(None, session["username"], "security.channel_failures.view", {})
            return self._json({"failures": failures, "health": health})
        if path == "/api/v13/catalogo":   # ONBOARDING-013: catálogo AUTORIZADO para los filtros División → Producto (solo lectura, ID estable = id de catálogo; sin SKU/ASIN en la respuesta)
            s = self._sess()
            if not s:
                return
            acct = (q.get("account") or [None])[0]
            if not acct or not st.can_access(s, acct):
                return self._json({"error": "cuenta no autorizada"}, 403)
            DIV = {"COSMETICA": "cosm", "SUPLEMENTOS": "phivital"}   # categoría de catálogo → división del dashboard (mapa explícito; lo no mapeado solo aparece bajo «Todos»)
            prods = []
            if s["role"] == "admin" or st.can_access(s, "catalogo-aht"):   # el catálogo es global de AHT: solo con ACL sobre «catalogo-aht» (o admin); sin asignación producto↔cuenta no se amplía ningún alcance
                prods = [{"id": p["id"], "name": p.get("name") or p["id"], "division": DIV.get(p.get("category"), "sin-division")} for p in APP["catalog"].list(include_archived=False)]
            return self._json({"account": acct, "products": prods, "scope": "catalogo-aht" if prods else "sin-catalogo-autorizado"})
        if path in ("/api/v18/canales", "/api/v18/kpi", "/api/v18/export", "/api/v18/caso"):   # PRO-018: multicanal, SOLO mock sintético, solo lectura, deshabilitado por defecto
            s = self._sess()
            if not s:
                return
            reg = _registro_canales()
            if reg is None:
                return self._json({"error": "multicanal no habilitado (mock desactivado)"}, 403)
            acct = (q.get("account") or [None])[0]
            if not acct or not st.can_access(s, acct):
                return self._json({"error": "cuenta no autorizada"}, 403)
            auth = None if s["role"] == "admin" else list(s.get("accounts") or [])
            ch = (q.get("channel") or [CH18.CANAL_DEFECTO])[0]
            if ch not in CH18.taxonomia():
                return self._json({"error": "canal fuera de taxonomía"}, 400)
            if path == "/api/v18/canales":
                return self._json({"default": CH18.CANAL_DEFECTO, "canales": {k: {"l": v["l"], "tipo": v["tipo"], "sub": v["sub"], "estado": reg.fuente(k).estado} for k, v in CH18.taxonomia().items()}, "crm": "no_conectado"})
            flt = {"channel": ch, "account": acct}
            for k in ("subchannel", "division", "brand", "sku", "country", "currency", "from", "to"):
                v = (q.get(k) or [None])[0]
                if v is not None:
                    if not isinstance(v, str) or len(v) > 64: return self._json({"error": "filtro no válido"}, 400)
                    flt[k] = v
            if path == "/api/v18/kpi": return self._json(CH18.kpi(reg, flt, auth))
            if path == "/api/v18/export":   # ámbito EXPLÍCITO: la cuenta seleccionada (por defecto) o «consolidado» de las cuentas autorizadas; filtros siempre respetados
                return self._json(CH18.exportar_agregado(reg, ch, auth, filtros=flt, consolidado=(q.get("scope") or [""])[0] == "consolidado"))
            return self._json(CH18.caso_coworker(reg, flt, cuentas_autorizadas=auth))
        if path in ("/api/v19/inventario", "/api/v19/inventario/detalle", "/api/v19/plan", "/api/v19/crm/kpi", "/api/v19/crm/estados", "/api/v19/crm/dimensiones", "/api/v20/fuentes", "/api/v20/conflictos", "/api/v20/conciliacion"):   # PRO-019: inventario + CRM mock, SOLO lectura, sintético, deshabilitado por defecto
            s = self._sess()
            if not s:
                return
            e19 = _estado_pro19() if not _persistente_activo() else {"persistente_pendiente": True}
            if e19 is None:
                return self._json({"error": "inventario/CRM no habilitados (mock desactivado)"}, 403)
            acct = (q.get("account") or [None])[0]
            if not acct or not st.can_access(s, acct):
                return self._json({"error": "cuenta no autorizada"}, 403)
            auth = [acct] if s["role"] == "admin" else [a for a in (s.get("accounts") or []) if a == acct]   # ACL: SOLO la cuenta consultada (nunca el consolidado de otras cuentas)
            if _persistente_activo():
                e19 = _estado_pro20(acct)
                if e19 is None: return self._json({"error": "persistencia de inventario no inicializada"}, 503)
            g19 = {}
            for k in ("product", "channel", "region", "provincia", "localidad", "vendedor_ref", "cliente_ref", "estado", "subchannel", "division", "country", "from", "to", "location", "lot"):
                v = (q.get(k) or [None])[0]
                if v is not None:
                    if not isinstance(v, str) or len(v) > 64 or not re.fullmatch(r"[A-Za-z0-9_.:\-]*", v): return self._json({"error": "filtro no válido"}, 400)
                    g19[k] = v
            corte = (q.get("cutoff") or [e19["corte"]])[0]
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?", corte or ""): return self._json({"error": "fecha de corte no válida"}, 400)
            try: _datetime.date.fromisoformat(corte[:10])
            except ValueError: return self._json({"error": "fecha de corte no válida"}, 400)
            skus = list(e19["cfg"]["skus"])
            if path.startswith("/api/v20/"):                                                    # PRO-020: solo con persistencia activa; solo lectura; sin payloads ni ids de origen
                if not e19.get("persistente"): return self._json({"error": "persistencia de inventario no habilitada"}, 403)
                if path == "/api/v20/fuentes": return self._json(dict(e19["ing"].estado_fuentes(acct), solo_lectura=True, etiqueta_demo="SIMULACIÓN"))
                if path == "/api/v20/conflictos":
                    cs = [{k: c[k] for k in ("id", "source", "kind", "detail", "state", "created_at")} for c in _ldb20().conflictos(acct, "todos")]
                    return self._json({"conflictos": cs, "abiertos": sum(1 for c in cs if c["state"] == "abierto"), "solo_lectura": True})
                return self._json(dict(e19["ing"].conciliar(acct, corte), solo_lectura=True))
            if path == "/api/v19/inventario":
                cat = sorted(set(skus) | ({p["id"] for p in APP["catalog"].list(include_archived=False)} if (s["role"] == "admin" or st.can_access(s, "catalogo-aht")) else set()))
                t = INV19.tarjeta_unidades(e19["ledger"], corte, auth, g19.get("product"), cat)
                t["solo_lectura"] = True; t["etiqueta_demo"] = "SIMULACIÓN"
                if e19.get("persistente"): t["fuente"] = _fuente_resumen(e19, acct)
                return self._json(t)
            if path == "/api/v19/inventario/detalle":
                r = e19["ledger"].saldo(corte, auth, item=g19.get("product"), ubicacion=g19.get("location"), lote=g19.get("lot"))
                r["detalle"] = [x for x in r["detalle"] if x["item"] in skus]; return self._json({"corte": corte, "detalle": r["detalle"], "solo_lectura": True})
            if path == "/api/v19/plan":
                return self._json({"plan": INV19.planificar(e19["ledger"], e19["ventas"], e19["cfg"], corte, auth), "solo_lectura": True, "accion_automatica": False})
            if path == "/api/v19/crm/dimensiones":
                ch = g19.get("channel", "web-propia")
                if ch not in CRM19.CANALES_CRM: return self._json({"error": "canal no alimentado por el CRM"}, 400)
                return self._json(e19["crm"].dimensiones(ch, auth))
            if path == "/api/v19/crm/estados":
                cnt = {}
                for v in e19["crm"].estados(auth).values(): cnt[v] = cnt.get(v, 0) + 1   # solo recuentos por estado (sin ids de origen)
                return self._json({"cadenas_por_estado": cnt, "solo_lectura": True})
            ch = g19.pop("channel", "web-propia")
            if ch not in CH18.taxonomia(): return self._json({"error": "canal fuera de taxonomía"}, 400)
            g19.pop("product", None); f19 = {"channel": ch, "account": acct}; f19.update({k: v for k, v in g19.items()})
            return self._json(CRM19.consultar(e19["crm"], f19, auth))
        if path.startswith(("/api/v06/", "/api/v07/", "/api/v08/", "/api/k4/", "/api/bench7/")):
            s = self._sess()
            if not s:
                return
            return self._v06("GET", path, q, None, s)
        if path.startswith(("/api/eu/", "/api/keepa/", "/api/catalog", "/api/discovery")):
            return self._eu_get(path, q)
        if path in ("/api/amazon/ops", "/api/amazon/read"):
            return self._amazon_get(path, q)
        if path not in ("/api/me", "/api/accounts", "/api/ai/status", "/api/ai/usage", "/api/ai/calls", "/api/coworkers/status", "/api/records", "/api/audit", "/api/news"):
            return self._json({"error": "no encontrado"}, 404)
        if path == "/api/me":
            s = st.session(self._token())
            return self._json({"user": s["username"], "role": s["role"], "csrf": s["csrf"]} if s else {"user": None})
        s = self._sess()
        if not s:
            return
        g = lambda k: (q.get(k) or [None])[0]
        if path == "/api/accounts":
            return self._json({"accounts": st.accounts_for(s)})
        if path == "/api/ai/usage":
            if s["role"] != "admin":
                return self._json({"error": "solo administrador"}, 403)
            u = APP["store"].ai_usage(); c = APP["cfg_fn"](); u["monthly_budget"] = c["monthly_budget"]; u["currency"] = c["currency"]
            u["pending_reconcile"] = u["uncertain_calls"]; u["remaining"] = None if c["monthly_budget"] is None else round(c["monthly_budget"] - u["real_cost"], 8)
            return self._json(u)
        if path == "/api/ai/calls":  # registro mínimo de llamadas: estado, duración, tokens, coste estimado (sin secretos ni textos)
            if s["role"] != "admin":
                return self._json({"error": "solo administrador"}, 403)
            return self._json({"calls": APP["store"].ai_calls(50)})
        if path == "/api/ai/status":
            return self._json(AI.public_status(APP["cfg_fn"]()))
        if path in ("/api/coworkers/status", "/api/records", "/api/audit", "/api/news"):
            aid = self._acct(s, g("account"))
            if not aid:
                return
            if path == "/api/coworkers/status":
                return self._json({**APP["director"].coworker_status(aid), "defs": {c: {"name": COW.NAMES[c], "depends_on": COW.DEPS[c]} for c in COW.ORDER}})
            if path == "/api/audit":
                return self._json({"audit": st.audit_list(aid, 200), "chain": dict(zip(("ok", "entries", "broken_at"), st.verify_audit()))})
            if path == "/api/news":  # SOLO noticias verificadas: con fuente+URL+fecha y verificadas por un aprobador
                items = [r for r in st.list(aid, "news", 100) if r["data"].get("status") == "verificada" and r["data"].get("url") and r["data"].get("source") and r["data"].get("date")]
                return self._json({"news": items, "rule": "Solo se muestran noticias con fuente, URL y fecha verificadas por un aprobador"})
            kind = g("kind")
            if kind not in {"brand", "product", "dossier", "dataset", "evidence", "task", "ai_run", "query", "approval", "news", "cost_doc", "plan"}:
                return self._json({"error": "tipo inválido"}, 400)
            if kind == "ai_run":  # no se devuelve el texto completo en listados largos
                pass
            return self._json({"records": st.list(aid, kind, min(int(g("limit") or 100), 300))})
        return self._json({"error": "no encontrado"}, 404)

    # -------- V0.4.0: inteligencia europea ACTIVCORE + Keepa --------
    def _eu_get(self, path, q):
        s = self._sess()
        if not s:
            return
        g = lambda k: (q.get(k) or [None])[0]; svc, kp = APP["eu"], APP["keepa"]
        if path.startswith("/api/keepa/"):
            if s["role"] != "admin":
                return self._json({"error": "solo administrador"}, 403)
            if path == "/api/keepa/status":
                return self._json({**KP.public_status(KP.config(APP["keepa_env"]())), "tokens": {k: v for k, v in kp.tokens.items() if k != "at"}})
            if path == "/api/keepa/ledger":
                return self._json({"ledger": kp.ledger(100)})
            if path == "/api/keepa/export":
                c = (g("country") or "").upper() or None
                if g("fmt") == "json":
                    return self._send(200, kp.export_json(c).encode(), "application/json", {"Content-Disposition": "attachment; filename=keepa_cache.json"})
                return self._send(200, kp.export_csv(c).encode("utf-8-sig"), "text/csv; charset=utf-8", {"Content-Disposition": "attachment; filename=keepa_cache.csv"})
            return self._json({"error": "no encontrado"}, 404)
        if path.startswith("/api/catalog"):
            return self._catalog_get(path, g, s)
        if path.startswith("/api/discovery"):
            return self._disc_get(path, g, s)
        try:
            svc = svc_for(g("product"))
        except ValueError as e:
            return self._json({"error": str(e)}, 404)
        if not self._acct(s, svc.account):
            return
        if path == "/api/eu/overview":
            return self._json({"product": svc.product, "card": svc.card, "product_id": svc.pid, "category_checklist": svc.category, "norm_unit": "100 mL" if svc.norm == "ml" else "100 unidades", "settings": svc.settings(), "ranking": svc.ranking(), "coworkers": svc.coworker_panel(), "presets": EU.PRESETS,
                               "criteria": {k: {"name": EU.CRIT_NAME[k], "formula": EU.FORMULAS[k]} for k in EU.CRITERIA},
                               "keepa": KP.public_status(KP.config(APP["keepa_env"]())), "claims": [{"claim": c[0], "state": c[1], "why": c[2], "evidence": c[3]} for c in svc.claims], "usable_claims": AC.USABLE if svc.legacy else [],
                               "checklist": [{"id": i, "text": t, "ref": r} for i, t, r in svc.items], "compliance": svc.compliance(), "names": EU.NAMES, "market": EU.MARKET, "account": svc.account,
                               "discovery": APP["disc"].last_run(svc.pid), "completeness": APP["catalog"].completeness(svc.card or APP["catalog"].get(svc.pid)), "pvp_scenarios": svc.pvps})
        if path == "/api/eu/economics":
            c = (g("country") or "ES").upper(); a = svc.assumptions()
            if c not in a:
                return self._json({"error": "país desconocido"}, 400)
            try:
                pvp = float(g("pvp") or svc.settings()["pvp_ref"] or 0)
            except ValueError:
                return self._json({"error": "pvp inválido"}, 400)
            return self._json({"country": c, "assumptions": a[c], "scenarios": svc.economics_table()[c], "sensitivity": EU.sensitivity(a[c], pvp, svc.settings()["acos_target"]) if c not in EU.CURRENCY and pvp > 0 else {"status": "NO CALCULABLE", "missing": ["tipo de cambio" if pvp > 0 else "PVP de referencia"]}, "labels": EU.LABEL})
        if path == "/api/eu/benchmark":
            c = (g("country") or "DE").upper(); s_ = svc.settings(); recs = svc.scoped_records(c)
            return self._json({"country": c, "keepa_supported": c in KP.DOMAINS, "benchmark": EU.benchmark(recs, svc.registry().get(c, {}), include_suggested=s_["include_suggested"], norm=svc.norm) if recs else None,
                               "note": None if c in KP.DOMAINS else "Keepa no cubre este marketplace: NO EVALUABLE por esta vía"})
        if path.startswith("/api/eu/k3"):
            if not K3S.disponible(svc):
                return self._json({"disponible": False, "motivo": "Este producto no tiene perfil de segmentación K3 (hoy: cosmética capilar / cuero cabelludo)."})
            k3s = K3S.K3Service(APP["store"], svc)
            if path == "/api/eu/k3":
                return self._json(k3s.resumen({k: g(k) for k in ("segmento", "subgrupo", "origen", "country", "activo", "min_ml", "max_ml", "aplicacion")}))
            if path == "/api/eu/k3/explicar":
                key = str(g("key") or "").upper() if not str(g("key") or "").startswith("INF:") else g("key")
                row = next((r for r in k3s.rows()[0] if r["key"] == key), None)
                return self._json({"key": key, "explicacion": K3M.explain(row), "fila": row} if row else {"error": "producto no encontrado"}, 200 if row else 404)
            if path == "/api/eu/k3/consultas":
                return self._json(K3M.plan_consultas(k3s.seg.cfg))
            return self._json({"error": "no encontrado"}, 404)
        if path == "/api/eu/export":
            what = g("what"); fn = {"benchmark": svc.csv_benchmark, "economics": svc.csv_economics, "ranking": svc.csv_ranking}.get(what)
            if not fn:
                return self._json({"error": "exportación desconocida"}, 400)
            return self._send(200, fn().encode("utf-8-sig"), "text/csv; charset=utf-8", {"Content-Disposition": "attachment; filename=%s_%s_EU.csv" % (svc.pid, what.upper())})
        return self._json({"error": "no encontrado"}, 404)

    def _keepa_granted(self, kp, b, fn):
        """K1: con aprobación obligatoria, la aprobación (approved_tokens ≤ tope) es un permiso VERIFICABLE a nivel de llamada; sin ella no sale nada."""
        at = b.get("approved_tokens")
        if kp.cfg_fn()["require_approval"] and not (isinstance(at, int) and not isinstance(at, bool) and at >= 1):
            raise KP.KeepaError("KEEPA_SIN_APROBACION")
        if isinstance(at, int) and not isinstance(at, bool) and at >= 1:
            with kp.grant(at): return fn()
        return fn()

    def _eu_post(self, path, b, s):
        kp, role, actor = APP["keepa"], s["role"], s["username"]
        if path.startswith("/api/keepa/"):
            if role != "admin":
                return self._json({"error": "solo administrador"}, 403)
            try:
                if path == "/api/keepa/test":
                    return self._json({"ok": True, **kp.token_status()})
                items = [(str(i.get("country")), str(i.get("asin"))) for i in (b.get("items") or []) if isinstance(i, dict)][:200]
                if path == "/api/keepa/plan":
                    return self._json(kp.plan(items, history=b.get("history") is not False, rating=b.get("rating") is True))
                if path == "/api/keepa/fetch":
                    return self._json(self._keepa_granted(kp, b, lambda: kp.fetch(items, history=b.get("history") is not False, rating=b.get("rating") is True, approved_tokens=b.get("approved_tokens"))))
                if path == "/api/keepa/search":
                    return self._json(self._keepa_granted(kp, b, lambda: kp.search(str(b.get("country")), str(b.get("term")), approved_tokens=b.get("approved_tokens"))))
                if path == "/api/keepa/importar-evidencia":
                    from backend import keepa_k1 as K1
                    pid_ = str(b.get("product") or "PRD-ACTIVCORE-V2"); svc_ = APP["eu"]; r = K1.importar_evidencia(kp, pid_, APP["catalog"].get(pid_), register=lambda c, a, n, sc, why, src: svc_.register_candidate(c, a, n, sc, why, src, actor)); APP["store"].audit(None, actor, "keepa.import_evidence", {"product": b.get("product"), "n": r.get("importados")}); return self._json(r)
            except KP.KeepaError as e:
                return self._json({"ok": False, "error": e.code, "explanation": KP.explain(e.code)}, 200)
            return self._json({"error": "no encontrado"}, 404)
        if path.startswith("/api/catalog"):
            return self._catalog_post(path, b, s)
        if path.startswith("/api/discovery"):
            return self._disc_post(path, b, s)
        try:
            svc = svc_for(b.get("product"))
        except ValueError as e:
            return self._json({"error": str(e)}, 404)
        if not self._acct(s, svc.account):
            return
        if path == "/api/eu/director":
            if not isinstance(b.get("question"), str) or not b["question"].strip() or len(b["question"]) > 1000:
                return self._json({"error": "pregunta requerida (≤1000 caracteres)"}, 400)
            return self._json(EUD.EUDirector(APP["store"], svc, APP["cfg_fn"]).ask(actor, b["question"], confirm=b.get("confirm"), dry_run=b.get("dry_run") is True, use_ai=b.get("use_ai") is not False and role in ("approver", "admin")))
        if role not in ("approver", "admin"):
            return self._json({"error": "solo aprobador/administrador"}, 403)
        if path == "/api/eu/assumption":
            return self._json({"ok": True, "assumption": svc.set_assumption(b.get("country"), b.get("field"), b.get("value"), b.get("status"), b.get("source"), actor)})
        if path == "/api/eu/hypotheses":
            cs = [str(c).upper() for c in (b.get("countries") or [])]; vals = b.get("values") if isinstance(b.get("values"), dict) else EU.HYPOTHESIS_EXAMPLE
            svc.load_hypotheses(cs, vals, actor); return self._json({"ok": True, "label": "Valores cargados como HIPÓTESIS (no verificadas)"})
        if path == "/api/eu/settings":
            return self._json({"ok": True, "settings": svc.set_settings(b, actor)})
        if path == "/api/eu/k3/revision":
            if not K3S.disponible(svc):
                return self._json({"error": "producto sin perfil K3"}, 400)
            try:
                return self._json({"ok": True, "revision": K3S.K3Service(APP["store"], svc).review(b.get("key"), b.get("decision"), b.get("segmento"), b.get("motivo"), actor)})
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
        if path == "/api/eu/competitor":
            return self._json({"ok": True, "competitor": svc.set_competitor(b.get("country"), b.get("asin"), b.get("comparability"), actor, b.get("note") or "")})
        if path == "/api/eu/compliance":
            return self._json({"ok": True, "item": svc.set_compliance(b.get("country"), b.get("item"), b.get("state"), b.get("evidence"), actor)})
        return self._json({"error": "no encontrado"}, 404)

    # -------- V0.5.0: catálogo y descubrimiento --------
    @staticmethod
    def _scope_dossiers(p, s):
        """PRO-015-F1: el catálogo es compartido, pero los vínculos a expedientes de OTRAS cuentas (id y etiqueta) no se muestran a quien no es admin ni tiene esa cuenta (misma regla que accounts_for)."""
        if not isinstance(p, dict) or not isinstance(p.get("dossiers"), list) or (s or {}).get("role") == "admin": return p
        own = set((s or {}).get("accounts") or [])
        return {**p, "dossiers": [d for d in p["dossiers"] if isinstance(d, dict) and d.get("account") in own]}
    def _catalog_get(self, path, g, s):
        cat = APP["catalog"]
        if path == "/api/catalog":
            return self._json({"categories": cat.categories(), "products": [{**self._scope_dossiers(p, s), "missing": cat.completeness(p)} for p in cat.list(include_archived=g("archived") == "1", category=g("category"))], "statuses": list(CT.STATUSES), "languages": list(CT.LANGS), "reg_states": list(CT.REG_STATES), "countries": list(EU.VAT)})
        if path == "/api/catalog/product":
            p = cat.get(g("id"))
            if not p:
                return self._json({"error": "producto inexistente"}, 404)
            return self._json({"product": self._scope_dossiers(p, s), "versions": cat.versions(p["id"]), "missing": cat.completeness(p), "discovery": APP["disc"].last_run(p["id"])})
        return self._json({"error": "no encontrado"}, 404)

    def _catalog_post(self, path, b, s):
        if s["role"] not in ("approver", "admin"):
            return self._json({"error": "solo aprobador/administrador"}, 403)
        cat, actor = APP["catalog"], s["username"]
        if path == "/api/catalog/product":
            prod = cat.create(b, actor)
            try:
                auto = APP["autostart"](prod["id"], actor)  # F4: al registrar un producto arranca solo su expediente comercial (N1)
            except Exception as e:  # noqa: BLE001 — el alta nunca falla por el arranque automático
                auto = {"error": str(e)[:160]}
            return self._json({"ok": True, "product": prod, "autostart": auto})
        if path == "/api/catalog/update":
            return self._json({"ok": True, "product": cat.update(str(b.get("id")), b.get("patch") or {}, actor, b.get("note") or "")})
        if path == "/api/catalog/archive":
            return self._json({"ok": True, "product": cat.archive(str(b.get("id")), b.get("archived") is not False, actor)})
        if path == "/api/catalog/category":
            return self._json({"ok": True, "category": cat.set_category(b.get("id"), b.get("name"), b.get("normalization"), b.get("subcategories"), b.get("checklist") or "GENERICA", actor)})
        return self._json({"error": "no encontrado"}, 404)

    def _disc_get(self, path, g, s):
        try:
            if path == "/api/discovery/plan":
                cs = [c for c in (g("countries") or "").upper().split(",") if c] or None
                return self._json(APP["disc"].plan(g("product"), cs, g("depth") or "normal", int(g("max") or 20)))
            if path == "/api/discovery/last":
                return self._json({"last": APP["disc"].last_run(g("product"))})
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        return self._json({"error": "no encontrado"}, 404)

    def _disc_post(self, path, b, s):
        if s["role"] != "admin":
            return self._json({"error": "solo administrador (consume tokens de Keepa)"}, 403)
        try:
            if path == "/api/discovery/run":
                cs = [str(c).upper() for c in (b.get("countries") or [])] or None
                return self._json(APP["disc"].run(str(b.get("product")), s["username"], cs, b.get("depth") or "normal", int(b.get("max") or 20), b.get("approved_tokens")))
            if path == "/api/discovery/manual":
                return self._json({"ok": True, **APP["disc"].manual(str(b.get("product")), b.get("country"), [str(a) for a in (b.get("asins") or [])], s["username"], b.get("approved_tokens"))})
        except KP.KeepaError as e:
            return self._json({"ok": False, "error": e.code, "explanation": KP.explain(e.code)})
        return self._json({"error": "no encontrado"}, 404)

    # -------- POST --------
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not self._local_origin_ok():
            return self._json({"error": "origen no permitido"}, 403)
        if APP.get("ident") and (path in ALTA_POST or path in ADMIN_POST or path == "/api/me/password"):   # ONBOARDING-004: identidad (alta por invitación, administración de usuarios, cambio de contraseña)
            return self._ident_post(path)
        if STAGING and path not in ("/api/login", "/api/logout"):   # STAGING: ningún rol (ni admin ni approver) puede escribir; solo login y logout
            return self._staging_denied()
        if path not in ("/api/login", "/api/logout"):   # BLOQUEO CENTRAL (denegación por defecto): cualquier POST de un viewer, sea cual sea la ruta
            _v = APP["store"].session(self._token())
            if _v and _v["role"] == "viewer":
                return self._viewer_denied()
        if path == "/api/connectors/test":
            return self._connector_test()
        if path == "/api/login":
            b = self._body(max_bytes=8192)
            if b is None:
                return
            username, password = b.get("username"), b.get("password")
            if not isinstance(username, str) or not username.isidentifier() or len(username) > 128:
                return self._json({"error": "credenciales inválidas"}, 401)
            if not isinstance(password, str) or not password or len(password) > 1024:
                return self._json({"error": "credenciales inválidas"}, 401)
            limit = APP["login_limit"]
            if not limit.acquire(username.casefold()):
                return self._json({"error": "demasiados intentos; espera"}, 429, {"Retry-After": "60"})
            try:
                r = APP["store"].login(username, password, b.get("otp"))
            finally:
                limit.release()
            if not r:
                return self._json({"error": "acceso denegado. Verifica usuario, contraseña y código si corresponde."}, 401)
            s = APP["store"].session(r["token"])
            return self._json({"user": s["username"], "role": s["role"], "csrf": r["csrf"]}, extra={"Set-Cookie": f"{COOKIE}={r['token']}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800" + ("; Secure" if CLOUD else "")})
        if not path.startswith("/api/"):
            return self._json({"error": "no encontrado"}, 404)
        s = self._sess(write=True, logout=(path == "/api/logout"))
        if not s:
            return
        if path == "/api/logout":
            APP["store"].logout(self._token())
            return self._json({"ok": True}, extra={"Set-Cookie": f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0" + ("; Secure" if CLOUD else "")})
        b = self._body()
        if b is None:
            return
        try:
            return self._api_post(path, b, s)
        except Forbidden:
            return self._json({"error": "prohibido"}, 403)
        except ValueError as e:
            return self._json({"error": str(e)[:200]}, 400)
        except Exception:
            return self._json({"error": "error interno"}, 500)

    def _api_post(self, path, b, s):
        st, dr = APP["store"], APP["director"]
        role = s["role"]
        if path.startswith(("/api/v06/", "/api/v07/", "/api/v08/", "/api/k4/", "/api/bench7/")):
            return self._v06("POST", path, {}, b, s)
        if path.startswith(("/api/eu/", "/api/keepa/", "/api/catalog", "/api/discovery")):
            return self._eu_post(path, b, s)
        if path == "/api/accounts":
            if role != "admin":
                return self._json({"error": "solo administrador"}, 403)
            if not all(isinstance(b.get(k), str) and b[k].strip() for k in ("id", "name", "legal_entity")) or not re.fullmatch(r"[a-z0-9\-]{3,40}", b["id"]):
                return self._json({"error": "id (a-z0-9-), name y legal_entity obligatorios"}, 400)
            st.create_account(b["id"], b["name"][:80], b["legal_entity"][:120], (b.get("seller_central_ref") or None), b.get("marketplaces") or ["amazon.es"], actor=s["username"])
            return self._json({"ok": True})
        if path == "/api/ai/reconcile":  # el admin fija el coste REAL (del panel de OpenAI) de una reserva incierta
            if role != "admin":
                return self._json({"error": "solo administrador"}, 403)
            try:
                st.reconcile(str(b.get("id") or ""), b.get("actual_cost"), actor=s["username"])
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True, "usage": st.ai_usage()})
        aid = self._acct(s, b.get("account"))
        if not aid:
            return
        actor = s["username"]
        if path == "/api/dossiers":
            d = b.get("dossier")
            if not isinstance(d, dict) or "econ" not in d or "product" not in d:
                return self._json({"error": "expediente inválido"}, 400)
            full = ENG.create_empty(d["product"].get("regType", "cosmetico"), (d.get("logistics") or {}).get("mode", "FBA"))
            for k in ("product", "econ", "competitors", "keywords", "claims", "regulatory", "content", "logistics", "listing", "pvpScenarios", "cvrPct", "adBudgetMonth", "ownRating", "costDocs", "notes"):
                if k in d:
                    full[k] = d[k]
            full["econ"] = {**ENG.DEFAULTS, **full["econ"]}
            origin = PILOT.derive_origin(full, b.get("origin") if b.get("origin") in ("USUARIO", "DEMO", "PRUEBA") else "USUARIO")
            i = st.put(aid, "dossier", {"name": str(b.get("name") or full["product"].get("name") or "Expediente")[:100], "origin": origin, "brand": b.get("brand"), "pilot": ((st.get(aid, b["id"]) or {}).get("data") or {}).get("pilot") if b.get("id") else None, "dossier": full}, id_=b.get("id"), key=str(b.get("name") or "")[:100] or None, actor=actor)
            return self._json({"id": i})
        if path == "/api/pilot/phivital/init":
            ex = [r for r in st.list(aid, "dossier", 50) if r["data"].get("pilot") == "phivital-magnesio"]
            if ex:
                return self._json({"id": ex[0]["id"], "existing": True})
            i = st.put(aid, "dossier", {"name": "PHIVITAL Magnesio · piloto", "origin": "INCOMPLETO", "pilot": "phivital-magnesio", "dossier": PILOT.template()}, key="phivital-magnesio", actor=actor)
            return self._json({"id": i, "existing": False})
        if path == "/api/dossiers/evaluate":
            rec = st.get(aid, str(b.get("id")))
            if not rec or rec["kind"] != "dossier":
                return self._json({"error": "expediente inexistente"}, 404)
            ev = PILOT.assess(rec["data"]["dossier"], b.get("today") or time.strftime("%Y-%m-%d", time.gmtime()))
            dd = rec["data"]["dossier"]; prices = {round(float(x), 2) for x in (dd.get("pvpScenarios") or []) if isinstance(x, (int, float))}
            if isinstance(dd["econ"].get("price"), (int, float)): prices.add(round(dd["econ"]["price"], 2))
            mp_ = (ev["sections"].get("minPrice") or {}).get("commercial")
            if mp_: prices.add(mp_)
            ev["scenarios"] = ENG.scenarios(dd["econ"], sorted(prices)) if len(prices) < 15 else []
            st.audit(aid, actor, "dossier.evaluate", {"id": rec["id"], "decision": ev["decision"], "counts": ev["counts"]})
            return self._json({"evaluation": ev})
        if path == "/api/competitors/import":
            rec = st.get(aid, str(b.get("dossier")))
            if not rec or rec["kind"] != "dossier":
                return self._json({"error": "expediente inexistente"}, 404)
            csv_text = b.get("csv")
            if not isinstance(csv_text, str) or len(csv_text) > 1_000_000:
                return self._json({"error": "csv requerido (≤1 MB)"}, 400)
            rows, warns = parse_competitors_csv(csv_text)
            if not rows:
                return self._json({"error": "CSV sin filas válidas", "warnings": warns}, 400)
            data = rec["data"]; data["dossier"]["competitors"] = rows
            h = hashlib.sha256(csv_text.encode()).hexdigest()
            did = st.put(aid, "dataset", {"type": "competidores_csv", "rows": len(rows), "sha256": h, "dossier": rec["id"], "warnings": warns, "filename": str(b.get("filename") or "")[:100]}, actor=actor, key=h[:16])
            st.put(aid, "evidence", {"type": "csv_competidores", "dataset": did, "sha256": h, "source": "importación CSV del usuario", "at": time.strftime("%Y-%m-%d", time.gmtime())}, actor=actor)
            st.put(aid, "dossier", data, id_=rec["id"], actor=actor)
            return self._json({"imported": len(rows), "warnings": warns, "dataset": did, "evaluation_preview": ENG.benchmark(data["dossier"], time.strftime("%Y-%m-%d", time.gmtime()))["n"]})
        if path == "/api/director/ask":
            if not isinstance(b.get("question"), str) or not b["question"].strip() or len(b["question"]) > 1000:
                return self._json({"error": "pregunta requerida (≤1000 caracteres)"}, 400)
            ctx = None
            if b.get("context") is not None:
                _ok = bool(st.can_access(s, "catalogo-aht") or role == "admin")
                allowed = {p["id"] for p in APP["catalog"].list(include_archived=False)} if _ok else set()
                ctx, cerr = validate_dash_context(b.get("context"), allowed, "cuenta %s · %s" % (str(aid)[:40], role), "demo" if STAGING else "real")
                if cerr:
                    return self._json({"error": "contexto de filtros inválido: " + cerr}, 400)
            r = dr.analyze(aid, str(b.get("dossier")), actor, b["question"], b.get("coworkers") if isinstance(b.get("coworkers"), list) else None, confirm=b.get("confirm"))
            if ctx and isinstance(r, dict) and "answer" in r:
                r["context"] = ctx   # contrato validado: el servidor devuelve el contexto que ha aceptado (no cambia el cálculo determinista)
            return self._json(r)
        if path == "/api/approvals":
            rec = st.get(aid, str(b.get("dossier")))
            if not rec:
                return self._json({"error": "expediente inexistente"}, 404)
            ev = PILOT.assess(rec["data"]["dossier"], time.strftime("%Y-%m-%d", time.gmtime()))
            i = st.put(aid, "approval", {"dossier": rec["id"], "status": "pendiente", "requested_by": actor, "decision_at_request": ev["decision"], "note": str(b.get("note") or "")[:300], "scope": "Solicitud de lanzamiento (NO ejecuta ninguna acción en Amazon)"}, actor=actor)
            return self._json({"id": i, "decision": ev["decision"]})
        if path == "/api/approvals/decide":
            if role not in ("approver", "admin"):
                return self._json({"error": "solo aprobador/administrador"}, 403)
            a = st.get(aid, str(b.get("id")))
            if not a or a["kind"] != "approval" or a["data"]["status"] != "pendiente":
                return self._json({"error": "aprobación inexistente o ya resuelta"}, 404)
            dec = b.get("decision")
            if dec not in ("aprobada", "rechazada"):
                return self._json({"error": "decision inválida"}, 400)
            rec = st.get(aid, a["data"]["dossier"])
            cur = PILOT.assess(rec["data"]["dossier"], time.strftime("%Y-%m-%d", time.gmtime()))["decision"]
            if dec == "aprobada" and cur != "GO":
                return self._json({"error": f"no se puede aprobar: la evaluación actual es {cur}"}, 409)
            if a["data"]["requested_by"] == actor and dec == "aprobada":
                return self._json({"error": "el solicitante no puede aprobar su propia solicitud"}, 409)
            a["data"].update({"status": dec, "decided_by": actor, "decision_now": cur, "reason": str(b.get("reason") or "")[:300]})
            st.put(aid, "approval", a["data"], id_=a["id"], actor=actor)
            return self._json({"ok": True, "status": dec})
        if path == "/api/news":
            for k in ("title", "url", "source", "date"):
                if not isinstance(b.get(k), str) or not b[k].strip():
                    return self._json({"error": f"{k} obligatorio"}, 400)
            if not re.fullmatch(r"https://[^\s]{4,300}", b["url"]) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", b["date"]):
                return self._json({"error": "url https y fecha AAAA-MM-DD obligatorias"}, 400)
            i = st.put(aid, "news", {"title": b["title"][:200], "url": b["url"], "source": b["source"][:100], "date": b["date"], "status": "pendiente", "added_by": actor}, actor=actor)
            return self._json({"id": i, "status": "pendiente (requiere verificación de un aprobador)"})
        if path == "/api/news/verify":
            if role not in ("approver", "admin"):
                return self._json({"error": "solo aprobador/administrador"}, 403)
            n = st.get(aid, str(b.get("id")))
            if not n or n["kind"] != "news":
                return self._json({"error": "noticia inexistente"}, 404)
            n["data"].update({"status": "verificada", "verified_by": actor}); st.put(aid, "news", n["data"], id_=n["id"], actor=actor)
            return self._json({"ok": True})
        return self._json({"error": "no encontrado"}, 404)

    def _connector_test(self):
        if CLOUD:
            session = self._sess(write=True)
            if not session:
                return
            if session["role"] != "admin":
                return self._json({"error": "solo administrador"}, 403)
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return self._json({"error": "se requiere application/json"}, 415)
        if not CLOUD and not hmac.compare_digest(self.headers.get("X-Admin-Token") or "", STATE["admin_token"] or "\0"):
            return self._json({"error": "token de administrador requerido"}, 401)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2048:
                return self._json({"error": "cuerpo demasiado grande"}, 413)
            name = json.loads(self.rfile.read(n) or b"{}").get("name")
        except Exception:
            return self._json({"error": "JSON inválido"}, 400)
        if name not in TESTABLE or (CLOUD and name in CLOUD_CLOSED_CONNECTORS):
            return self._json({"error": "conector no probable"}, 404)
        if name not in enabled_connectors():
            return self._json({"error": "conector deshabilitado (AMAZON_PRO_CONNECTORS)"}, 403)
        missing = [e for e in CONNECTORS[name]["env"] if not os.environ.get(e)]
        if missing:
            return self._json({"ok": False, "detail": "FALTAN_CREDENCIALES", "missing": missing})
        lv = CONNECTORS[name].get("live")
        if lv and os.environ.get(lv) != "1":
            return self._json({"error": "lectura real desactivada (%s != 1)" % lv}, 403)
        now = time.time()
        STATE["recent"] = [t for t in STATE["recent"] if now - t < 60]
        if len(STATE["recent"]) >= 6 or now - STATE["cool"].get(name, 0) < 15:
            return self._json({"error": "demasiadas pruebas; espera"}, 429, {"Retry-After": "15"})
        STATE["recent"].append(now); STATE["cool"][name] = now
        ok, code = run_test(name)
        LAST[name] = {"ok": ok, "detail": code, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        self._json(LAST[name])

    def do_PUT(self):
        if STAGING: return self._staging_denied()
        v = APP["store"].session(self._token()) if self._local_origin_ok() else None
        if v and v["role"] == "viewer": return self._viewer_denied()
        self._json({"error": "método no permitido"}, 405)
    do_DELETE = do_PATCH = do_PUT
    do_DELETE = do_PATCH = do_PUT

    def log_request(self, code="-", size="-"):
        if CLOUD:
            method = self.command if self.command in {"GET", "HEAD", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"} else "OTHER"
            print(json.dumps({"event": "http.request", "method": method, "status": code}), flush=True)

    def log_message(self, fmt, *args):
        pass


def bootstrap(store, admin_password=None):
    """Primer arranque: crea usuario admin y una cuenta por defecto con titular POR CONFIRMAR (no se asume titularidad)."""
    created = None
    SY.ensure(store)  # el ÚNICO expediente sintético para la primera llamada real (idempotente)
    if not store.db.execute("SELECT 1 FROM users").fetchone():
        created = admin_password or os.environ.get("AMAZON_PRO_ADMIN_PASSWORD") or secrets.token_urlsafe(14)
        store.create_user("admin", created, "admin", [])
        store.create_account("phivital-pendiente", "PhiVital · Amazon.es", "POR CONFIRMAR (titular legal del Seller Central)", None, ["amazon.es"], actor="system")
    return created


def seed_users(store):
    """V1.0 cloud: crea usuarios adicionales SIN contraseñas en el chat. AMAZON_PRO_SEED_USERS="sergio:approver,ana:analyst"; la contraseña de cada uno va en la variable
    secreta AMAZON_PRO_PASSWORD_<NOMBRE> del panel del proveedor. Idempotente: nunca sobrescribe un usuario existente. Devuelve los nombres creados (sin contraseñas)."""
    from backend.catalog import ACCOUNT_ID as _AID
    out = []
    for item in (os.environ.get("AMAZON_PRO_SEED_USERS") or "").split(","):
        name, _, role = item.strip().partition(":")
        if not name or not name.isidentifier() or role not in ("analyst", "approver"): continue   # nunca se crean administradores por esta vía
        if store.db.execute("SELECT 1 FROM users WHERE username=?", (name,)).fetchone(): continue
        pw = os.environ.get("AMAZON_PRO_PASSWORD_" + name.upper()) or ""
        if len(pw) < 12: continue   # sin contraseña segura no se crea
        store.create_user(name, pw, role, [_AID]); out.append(name)
    return out


def seed_viewers(store):
    """Usuarios SOLO LECTURA: AMAZON_PRO_SEED_VIEWERS="auditor"; la contraseña va en el secreto AMAZON_PRO_PASSWORD_<NOMBRE> (≥12). Idempotente; nunca sobrescribe."""
    out = []
    for name in [x.strip() for x in (os.environ.get("AMAZON_PRO_SEED_VIEWERS") or "").split(",")]:
        if not name or not name.isidentifier(): continue
        row = store.db.execute("SELECT role FROM users WHERE username=?", (name,)).fetchone()
        if row:
            if STAGING and row[0] != "viewer":   # staging: un usuario de auditoría NUNCA puede ser admin/approver
                store.db.execute("UPDATE users SET role='viewer' WHERE username=?", (name,)); store.db.commit()
            continue
        pw = os.environ.get("AMAZON_PRO_PASSWORD_" + name.upper()) or ""
        if len(pw) < 12: continue
        store.create_user(name, pw, "viewer", []); out.append(name)
    return out


def rotate_credentials(store):
    """V1.0 cloud: recuperación del administrador y rotación de contraseñas SIN chat. El propietario cambia el secreto en el panel del proveedor y pone AMAZON_PRO_ROTATE="admin,sergio";
    al arrancar se aplican (mín. 12 caracteres), se cierran las sesiones de esos usuarios y se audita sin contraseñas. Después conviene quitar AMAZON_PRO_ROTATE (reaplicarlo es inofensivo)."""
    hechos = []
    recovery_users = {name.strip() for name in (os.environ.get("AMAZON_PRO_RECOVER_USERS") or "").split(",")}
    for name in [x.strip() for x in (os.environ.get("AMAZON_PRO_ROTATE") or "").split(",") if x.strip()]:
        var = "AMAZON_PRO_ADMIN_PASSWORD" if name == "admin" else "AMAZON_PRO_PASSWORD_" + name.upper()
        try: store.rotate_password(name, os.environ.get(var) or "", recovery=name in recovery_users); hechos.append(name)
        except (ValueError, LookupError) as e: print("rotación omitida para", name, "-", type(e).__name__, flush=True)
    return hechos


def backup_loop(db_path, every_h=24, keep=7):
    from backend import respaldo100 as RB
    d = os.environ.get("AMAZON_PRO_BACKUP_DIR") or os.path.join(os.path.dirname(db_path), "backups")
    while True:
        try:
            r = RB.respaldar(db_path, d); print("respaldo creado:", os.path.basename(r["fichero"]), r["sha256"][:12], flush=True)
            APP["store"].audit(None, "system", "backup.ok", {"bytes": r["bytes"]})
            olds = sorted(f for f in os.listdir(d) if f.endswith(".db"))
            for f in olds[:-keep]:
                for x in (f, f + ".sha256"):
                    try: os.remove(os.path.join(d, x))
                    except OSError: pass
        except Exception as e:  # noqa: BLE001
            print("respaldo FALLÓ:", type(e).__name__, flush=True)
            APP["store"].audit(None, "system", "backup.fail", {})
        time.sleep(every_h * 3600)


def monitor_loop(store, sender, max_backup_age):
    started = time.time()
    last_health = 0.0
    while True:
        try:
            with store.lock:
                health = MON.channel_health(store.db)
            if time.time() - last_health >= (3600 if health["ok"] else 300):
                last_health = time.time()
                print(json.dumps({"event": "security.channel_health", **health}), flush=True)
            cutoff = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - max_backup_age))
            with store.lock:
                latest = store.db.execute("SELECT MAX(ts) FROM audit WHERE action='backup.ok'").fetchone()[0]
                already = store.db.execute("SELECT MAX(ts) FROM audit WHERE action='backup.stale'").fetchone()[0]
                if ((latest and latest <= cutoff and (not already or already < latest))
                        or (not latest and not already and time.time() - started > max_backup_age)):
                    store.audit(None, "system", "backup.stale", {})
            if sender is not None:
                MON.drain(store, sender)
        except Exception:
            print('{"event":"security.monitor_error"}', flush=True)
        time.sleep(30)


def svc_for(pid):
    """Servicio europeo del producto (contexto del catálogo). Se reconstruye en cada petición: una edición de la ficha se aplica de inmediato."""
    ctx = APP["catalog"].ctx(pid or "PRD-ACTIVCORE-V2")
    if ctx is None:
        raise ValueError("producto inexistente")
    return AC.EUService(APP["store"], APP["keepa"], ctx)


def make_server(port=8765, admin_token=None, db_path=None, cfg_fn=None, admin_password=None, keepa_env_fn=None, keepa_get=None):
    STATE["admin_token"] = admin_token or os.environ.get("AMAZON_PRO_ADMIN_TOKEN") or secrets.token_urlsafe(24)
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    _dbp = db_path or os.environ.get("AMAZON_PRO_DB") or os.path.join(ROOT, "data", "amazon_pro.db")
    restored = False
    if _dbp != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(_dbp)), mode=0o700, exist_ok=True)   # ONBOARDING-009: una BD de demo en su PROPIO subdirectorio del disco compartido se crea (privado) en el primer arranque; si ya existe no cambia nada
        from backend import respaldo100 as _RB
        _res = _RB.aplicar_pendiente(_dbp)
        restored = bool(_res and _res.get("restaurado"))
        if _res: print("restauración pendiente:", "APLICADA" if _res.get("restaurado") else "RECHAZADA (" + str(_res.get("motivo"))[:120] + ")", flush=True)
        _RB.abrir_seguro(_dbp)   # V1.0: una BD dañada detiene el arranque con mensaje claro y SIN tocarla
    factors = load_factors(os.environ.get("AMAZON_PRO_MFA_CONFIG"))
    onboarding = os.environ.get("AMAZON_PRO_ONBOARDING") == "1"
    require_mfa = CLOUD and (not STAGING or bool(factors) or onboarding)
    APP["store"] = Store(_dbp, factors=factors, require_mfa=require_mfa)
    APP["ident"] = None; APP["alta_limit"] = LoginLimit(); APP["alta_limit"].per_account = 20; APP["alta_limit"].per_process = 60
    if onboarding:   # fail-closed: sin clave maestra válida NO se abre el puerto
        APP["ident"] = ID.Identity(APP["store"], ID.KeyRing(os.environ.get("AMAZON_PRO_SEED_KEY")))
        APP["store"].ident = APP["ident"]
    if CLOUD or restored:
        APP["store"].revoke_sessions()
    if restored:
        APP["store"].protect_restored_factors()
    APP["cfg_fn"] = cfg_fn or AI.config
    APP["director"] = Director(APP["store"], APP["cfg_fn"])
    APP["keepa_env"] = keepa_env_fn or (lambda: None)  # None → os.environ (cargado desde keepa.env al arrancar)
    APP["keepa"] = KP.Keepa(APP["store"], lambda: KP.config(APP["keepa_env"]()), get_fn=keepa_get)
    AC.ensure(APP["store"])
    APP["catalog"] = CT.Catalog(APP["store"]); APP["catalog"].ensure()
    APP["eu"] = AC.EUService(APP["store"], APP["keepa"]); APP["eudir"] = EUD.EUDirector(APP["store"], APP["eu"], APP["cfg_fn"])  # ACTIVCORE heredado (V0.4.0)
    APP["disc"] = DSC.Discovery(APP["store"], APP["keepa"], APP["catalog"], svc_for)
    APP["_svc"] = svc_for
    API6.setup(APP, svc_for)
    APP["login_limit"] = LoginLimit()
    srv = ThreadingHTTPServer((HOST, port), H)
    srv.initial_admin_password = bootstrap(APP["store"], admin_password)
    srv.seeded_users = seed_users(APP["store"]) + seed_viewers(APP["store"])
    srv.rotated_users = rotate_credentials(APP["store"])
    return srv


if __name__ == "__main__":
    os.umask(0o077)
    from backend import arranque as _ARR
    _rechazo = _ARR.exigir(os.environ)   # fail-closed ANTES de crear carpetas, abrir la base o el puerto
    if _rechazo: sys.exit(_rechazo)
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT") or 8765)
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    if CLOUD and len(os.environ.get("AMAZON_PRO_ADMIN_PASSWORD") or "") < 12:
        sys.exit("MODO CLOUD: define el secreto AMAZON_PRO_ADMIN_PASSWORD (mínimo 12 caracteres) en el panel del proveedor. No se arranca sin él (no se imprimen contraseñas en los logs).")
    if CLOUD:   # K1: valores prudentes por defecto en la nube (el propietario puede cambiarlos en el panel; nunca activan Keepa por sí solos)
        os.environ.setdefault("AMAZON_PRO_KEEPA_REQUIRE_APPROVAL", "1"); os.environ.setdefault("AMAZON_PRO_KEEPA_MISSION_CAP", "60")
    if not CLOUD and not STAGING:
        _ef = ENVF.load()
        _kf = ENVF.load(ENVF.keepa_path())
        print("Configuración local de IA:", "encontrada" if _ef["found"] else "no encontrada")
        print("Configuración local de Keepa:", "encontrada" if _kf["found"] else "no encontrada")
    srv = make_server(port)
    print(f"Amazon Pro Intelligence V1.0.0-candidata → " + (f"https://{PUBLIC_HOST} (modo cloud, solo HTTPS, con inicio de sesión)" if CLOUD else f"http://localhost:{port}  (solo 127.0.0.1)"))
    print("Conectores habilitados:", ", ".join(sorted(enabled_connectors())) or "NINGUNO (por defecto)")
    print("IA:", AI.public_status(AI.config())["status"])
    if srv.initial_admin_password and not CLOUD:
        print("PRIMER ARRANQUE · usuario: admin · contraseña (solo se muestra ahora):", srv.initial_admin_password)
    if CLOUD:
        print("usuarios creados desde variables secretas:", ", ".join(srv.seeded_users) or "ninguno nuevo", flush=True)
        if srv.rotated_users: print("contraseñas rotadas para:", ", ".join(srv.rotated_users), "(quita AMAZON_PRO_ROTATE cuando termines)", flush=True)
        _dbp_ = os.environ.get("AMAZON_PRO_DB") or os.path.join(ROOT, "data", "amazon_pro.db")
        backup_hours = float(os.environ.get("AMAZON_PRO_BACKUP_HOURS") or 24)
        sender = MON.start_sender(APP["store"], staging=STAGING)
        threading.Thread(target=backup_loop, args=(_dbp_, backup_hours), daemon=True).start()
        threading.Thread(target=monitor_loop, args=(APP["store"], sender, (backup_hours + 1) * 3600), daemon=True).start()
    if not os.environ.get("AMAZON_PRO_ADMIN_TOKEN") and not CLOUD:
        print("Token de administrador de conectores (solo esta sesión):", STATE["admin_token"])
    if not os.environ.get("AMAZON_PRO_NO_WORKER"):  # trabajador en segundo plano: ejecuta SOLO tareas permitidas (N1/N2); lo demás espera aprobación
        def _worker():
            while True:
                time.sleep(5)
                try:
                    APP["ops"].run_next()
                except Exception:  # noqa: BLE001
                    pass
        threading.Thread(target=_worker, daemon=True).start()
    srv.serve_forever()
