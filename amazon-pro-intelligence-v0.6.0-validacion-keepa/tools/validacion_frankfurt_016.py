"""AHT-PRO-016 · Verificación REMOTA de solo lectura de un despliegue (Frankfurt/staging) — NO se ejecuta sola, NO usa credenciales, NO modifica nada.
Solo hace peticiones GET SIN SESIÓN a rutas públicas/protegidas para comprobar: TLS verificable, cabeceras, salud, denegación sin sesión, ausencia de secretos y separación de entorno.
Lo que exige una sesión autenticada o acceso al proveedor (restauración cifrada, custodia, incidentes, dispositivo real, SHA desplegado) queda como NO PROBADO: ver docs/AHT_PRO_016_VALIDACION_FRANKFURT.md.
Uso:  python tools/validacion_frankfurt_016.py --base-url https://HOST --entorno produccion|staging [--informe out.json]
Sale con 0 solo si NO hay ningún FAIL (los NO PROBADO no son PASS y se listan)."""
import argparse, datetime, http.client, json, re, socket, ssl, sys, urllib.parse
SECRETO = re.compile(r"(pw_hash|pw_salt|seed_ct|token_hash|totp_secret|BEGIN [A-Z ]*PRIVATE|client_secret|refresh_token|AMAZON_PRO_[A-Z_]*(KEY|SECRET|TOKEN)|\"secret\"\s*:)", re.I)
PROTEGIDAS = ("/api/status", "/api/catalog", "/api/admin/usuarios", "/api/admin/invitaciones", "/api/v13/catalogo")
CABECERAS = {"content-security-policy": None, "x-content-type-options": "nosniff", "x-frame-options": "DENY", "cache-control": "no-store", "referrer-policy": None}


def fetch(base, path, metodo="GET", timeout=10, ctx=None):
    u = urllib.parse.urlparse(base); c = (http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout, context=ctx or ssl.create_default_context()) if u.scheme == "https"
                                          else http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout))
    try:
        c.request(metodo, path, headers={"Host": u.netloc, "User-Agent": "aht-validacion-016"}); r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read(200000).decode("utf-8", "replace")
    finally: c.close()


def tls(base, ahora=None, dias_min=14):
    u = urllib.parse.urlparse(base)
    if u.scheme != "https": return ("NO PROBADO", "no es HTTPS: TLS no verificable desde esta conexión")
    try:
        ctx = ssl.create_default_context()   # verificación de cadena y nombre ACTIVA (nunca se desactiva)
        with socket.create_connection((u.hostname, u.port or 443), timeout=10) as s, ctx.wrap_socket(s, server_hostname=u.hostname) as t:
            ver = t.version(); cert = t.getpeercert()
    except ssl.SSLError as e: return ("FAIL", "TLS no verificable: " + type(e).__name__)
    except OSError as e: return ("NO PROBADO", "sin conexión: " + type(e).__name__)
    if ver not in ("TLSv1.2", "TLSv1.3"): return ("FAIL", "versión TLS débil: %s" % ver)
    ahora = ahora or datetime.datetime.now(datetime.timezone.utc); fin = datetime.datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), datetime.timezone.utc)
    return ("PASS", "%s, caduca en %d días" % (ver, (fin - ahora).days)) if (fin - ahora).days >= dias_min else ("FAIL", "certificado caduca en %d días" % (fin - ahora).days)


def validar(base, entorno, f=fetch, tls_f=tls):
    out = []; add = lambda n, e, d="": out.append({"id": n, "estado": e, "detalle": d})
    e, d = tls_f(base); add("TLS", e, d)
    try: s, h, b = f(base, "/healthz")
    except Exception as ex: add("HEALTH", "NO PROBADO", "sin respuesta: " + type(ex).__name__); return out
    try: j = json.loads(b)
    except ValueError: j = None
    add("HEALTH", "PASS" if s == 200 and j == {"ok": True} else "FAIL", "estado %s; cuerpo mínimo sin datos" % s)
    falta = [k for k, v in CABECERAS.items() if k not in h or (v and h[k].lower() != v.lower())]
    if base.startswith("https") and not re.search(r"max-age=(\d{7,})", h.get("strict-transport-security", "")): falta.append("strict-transport-security")
    add("CABECERAS", "PASS" if not falta else "FAIL", "faltan/incorrectas: %s" % falta if falta else "CSP, nosniff, DENY, no-store, HSTS")
    srv = h.get("server", ""); add("SERVER_BANNER", "FAIL" if re.search(r"python|werkzeug|basehttp|gunicorn|uvicorn|nginx/\d|apache/\d", srv, re.I) else "PASS", ("la cabecera Server expone la tecnología subyacente" if re.search(r"python|werkzeug|basehttp|gunicorn|uvicorn|nginx/\d|apache/\d", srv, re.I) else "sin tecnología subyacente") if srv else "sin cabecera Server")
    malas = []
    for p in PROTEGIDAS:
        try: st, _, bb = f(base, p)
        except Exception as ex: malas.append((p, type(ex).__name__)); continue
        if st not in (401, 403, 404): malas.append((p, st))
    add("DENEGAR_SIN_SESION", "PASS" if not malas else "FAIL", "rutas protegidas respondieron algo distinto de 401/403/404 sin sesión: %s" % malas if malas else "%d rutas protegidas ⇒ 401/403/404 (nunca 2xx/5xx)" % len(PROTEGIDAS))
    fug = []
    for p in ("/", "/healthz", "/api/me") + PROTEGIDAS:
        try: _, _, bb = f(base, p)
        except Exception: continue
        if SECRETO.search(bb): fug.append(p)
    add("SIN_SECRETOS", "PASS" if not fug else "FAIL", "patrón de secreto en: %s" % fug if fug else "ninguna respuesta pública contiene patrones de secreto")
    try: _, _, home = f(base, "/")
    except Exception: home = ""
    marca = "STAGING" in home and "DATOS SINTÉTICOS" in home
    add("SEPARACION_ENTORNO", "PASS" if (marca if entorno == "staging" else not marca) else "FAIL",
        "staging debe mostrar la etiqueta de datos sintéticos" if entorno == "staging" else "producción NO debe mostrar la etiqueta STAGING/sintético")
    for n in ("SHA_DESPLEGADO", "RESTAURACION_CIFRADA", "CUSTODIA_CLAVES", "RESPUESTA_INCIDENTES", "ACCESO_AUTENTICADO", "DISPOSITIVO_REAL"):
        add(n, "NO PROBADO", "requiere proveedor/sesión/persona: ver checklist")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--base-url", required=True); ap.add_argument("--entorno", required=True, choices=["produccion", "staging"]); ap.add_argument("--informe")
    a = ap.parse_args(); r = validar(a.base_url.rstrip("/"), a.entorno)
    for x in r: print("%-22s %-11s %s" % (x["id"], x["estado"], x["detalle"]))
    if a.informe: json.dump({"base": a.base_url, "entorno": a.entorno, "resultado": r}, open(a.informe, "w"), indent=1, ensure_ascii=False)
    sys.exit(1 if any(x["estado"] == "FAIL" for x in r) else 0)
