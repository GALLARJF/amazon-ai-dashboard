"""Comprobación ANTES y DESPUÉS de un despliegue manual (no despliega ni contacta con ningún proveedor; solo lee ficheros y compara cadenas).

La plantilla fija la RAMA (autoDeploy desactivado) pero no el commit: un despliegue manual toma la cabeza de la rama en ese instante. Por eso:
  ANTES  (inmediatamente antes de desplegar):
    python tools/comprobar_despliegue.py antes --plantilla F.yaml --sha <40 hex aprobado> --rama R --cabeza-rama <40 hex de git ls-remote> --leido-en <ISO-8601 UTC del ls-remote> [--max-segundos 300]
    OK solo si la cabeza leída HACE POCO coincide con el SHA aprobado y la plantilla supera la validación ESTRUCTURAL.
  DESPUÉS (con el SHA que el proveedor declara realmente desplegado):
    python tools/comprobar_despliegue.py despues --sha <aprobado> --sha-desplegado <40 hex>
La plantilla se analiza con un analizador ESTRICTO de un subconjunto de YAML (sin dependencias): rechaza claves duplicadas, anclas/alias/etiquetas/fusiones, colecciones en línea,
varios documentos y cualquier construcción fuera del subconjunto; no interpreta valores por magia (solo texto, entero, booleano, entre comillas = texto)."""
import argparse, datetime, json, re, sys

HEX40 = re.compile(r"^[0-9a-f]{40}$")


class YamlNoAdmitido(ValueError): pass


def _escalar(t, n):
    t = t.strip()
    if t == "": raise YamlNoAdmitido("línea %d: valor vacío sin comillas" % n)
    if t[0] in "&*!|>@`%{[": raise YamlNoAdmitido("línea %d: construcción YAML no admitida (%s)" % (n, t[0]))
    if t[0] == '"':
        m = re.match(r'^"((?:[^"\\]|\\.)*)"\s*(?:#.*)?$', t)
        if not m: raise YamlNoAdmitido("línea %d: cadena entre comillas mal formada" % n)
        return m.group(1).replace('\\"', '"').replace("\\\\", "\\")
    if t[0] == "'":
        m = re.match(r"^'((?:[^']|'')*)'\s*(?:#.*)?$", t)
        if not m: raise YamlNoAdmitido("línea %d: cadena entre comillas mal formada" % n)
        return m.group(1).replace("''", "'")
    t = re.sub(r"\s+#.*$", "", t).strip()
    if t in ("true", "false"): return t == "true"
    if t in ("null", "~", "yes", "no", "on", "off", "True", "False", "TRUE", "FALSE", "Yes", "No"): raise YamlNoAdmitido("línea %d: valor ambiguo '%s' (usa true/false o comillas)" % (n, t))
    if re.fullmatch(r"-?\d+", t): return int(t)
    if ": " in t or t.endswith(":"): raise YamlNoAdmitido("línea %d: ':' sin comillas dentro de un valor" % n)
    return t


def analizar(texto):
    """Subconjunto: mapeos por sangría, listas '- ' de mapeos o escalares, escalares. Devuelve dict/list/valores. ValueError ante cualquier otra cosa."""
    if "\t" in texto: raise YamlNoAdmitido("tabuladores no admitidos")
    lineas = []
    for n, raw in enumerate(texto.splitlines(), 1):
        if raw.strip() == "" or raw.lstrip().startswith("#"): continue
        if raw.startswith("---") or raw.startswith("..."): raise YamlNoAdmitido("línea %d: documentos múltiples/marcadores no admitidos" % n)
        lineas.append((n, len(raw) - len(raw.lstrip(" ")), raw.strip()))
    pos = [0]

    def bloque(ind):
        n, i, t = lineas[pos[0]]
        if i != ind: raise YamlNoAdmitido("línea %d: sangría inesperada" % n)
        return lista(ind) if t.startswith("- ") or t == "-" else mapa(ind)

    def par(n, t):
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_.-]*):(?:\s+(.*))?$", t)
        if not m: raise YamlNoAdmitido("línea %d: se esperaba 'clave: valor'" % n)
        if m.group(1) == "<<": raise YamlNoAdmitido("línea %d: fusión '<<' no admitida" % n)
        return m.group(1), m.group(2)

    def mapa(ind, primero=None):
        d = {}
        pend = primero
        while True:
            if pend is None:
                if pos[0] >= len(lineas): break
                n, i, t = lineas[pos[0]]
                if i < ind: break
                if i > ind: raise YamlNoAdmitido("línea %d: sangría inesperada" % n)
                if t.startswith("- "): break
                pos[0] += 1
            else: n, t = pend; pend = None
            k, v = par(n, t)
            if k in d: raise YamlNoAdmitido("línea %d: clave duplicada '%s'" % (n, k))
            if v is None or v.startswith("#"):
                if pos[0] < len(lineas) and (lineas[pos[0]][1] > ind or (lineas[pos[0]][1] == ind and lineas[pos[0]][2].startswith("- "))):
                    d[k] = bloque(lineas[pos[0]][1])
                else: raise YamlNoAdmitido("línea %d: '%s' sin valor" % (n, k))
            else: d[k] = _escalar(v, n)
        return d

    def lista(ind):
        out = []
        while pos[0] < len(lineas):
            n, i, t = lineas[pos[0]]
            if i != ind or not t.startswith("- "): break
            pos[0] += 1; cuerpo = t[2:].strip()
            if re.match(r"^[A-Za-z_][A-Za-z0-9_.-]*:(\s|$)", cuerpo): out.append(mapa(ind + 2, (n, cuerpo)))
            else: out.append(_escalar(cuerpo, n))
        return out

    if not lineas: raise YamlNoAdmitido("documento vacío")
    r = bloque(lineas[0][1])
    if pos[0] != len(lineas): raise YamlNoAdmitido("línea %d: contenido no analizable" % lineas[pos[0]][0])
    return r


# ---- Reglas estructurales ----
SERVICIO_CLAVES = {"type", "name", "runtime", "region", "plan", "branch", "autoDeploy", "healthCheckPath", "disk", "envVars"}
DISCO = {"name", "mountPath", "sizeGB"}
# clave de entorno -> ("sin_valor",) | ("valor", valor exacto esperado)
ENV_ESPERADO = {
    "AMAZON_PRO_BIND": ("valor", "0.0.0.0"), "AMAZON_PRO_DB": ("valor", "/data/amazon_pro.db"), "AMAZON_PRO_BACKUP_DIR": ("valor", "/data/backups"),
    "AMAZON_PRO_BACKUP_HOURS": ("valor", "24"), "AMAZON_PRO_SEED_USERS": ("valor", "sergio:approver"),
    "AMAZON_PRO_PUBLIC_HOST": ("sin_valor",), "AMAZON_PRO_MFA_CONFIG": ("sin_valor",), "AMAZON_PRO_ADMIN_PASSWORD": ("sin_valor",), "AMAZON_PRO_PASSWORD_SERGIO": ("sin_valor",),
    "AMAZON_PRO_CONNECTORS": ("valor", ""), "AMAZON_PRO_AI_ENABLE": ("valor", "0"), "AMAZON_PRO_KEEPA_ENABLE": ("valor", "0"),
    "AMAZON_PRO_LIVE_SPAPI": ("valor", "0"), "AMAZON_PRO_LIVE_ADS": ("valor", "0"), "AMAZON_PRO_SPAPI_OWN_ASINS": ("valor", ""),
}


def validar_estructura(texto, rama_esperada=None):
    p = []
    try: doc = analizar(texto)
    except ValueError as e: return ["YAML no admitido: %s" % e]
    if not isinstance(doc, dict) or set(doc) != {"services"}: return ["la raíz solo puede contener 'services' (no se admiten bases de datos, grupos de variables ni otras secciones)"]
    sv = doc["services"]
    if not isinstance(sv, list) or len(sv) != 1: return ["debe haber exactamente UN servicio (hay %s): servicios adicionales no autorizados" % (len(sv) if isinstance(sv, list) else "no lista")]
    s = sv[0]
    if not isinstance(s, dict): return ["servicio mal formado"]
    for k in sorted(set(s) - SERVICIO_CLAVES): p.append("clave de servicio no autorizada: %s%s" % (k, " (comando de arranque alternativo)" if k in ("startCommand", "dockerCommand", "buildCommand", "preDeployCommand") else ""))
    for k in sorted(SERVICIO_CLAVES - set(s)): p.append("falta la clave de servicio %s" % k)
    esperado = {"type": "web", "runtime": "docker", "region": "frankfurt", "autoDeploy": False, "healthCheckPath": "/healthz", "name": "amazon-pro-intelligence-fra"}
    for k, v in esperado.items():
        if k in s and s[k] != v: p.append("%s debe ser %r y es %r" % (k, v, s[k]))
    if s.get("plan") is not None and not isinstance(s.get("plan"), str): p.append("plan inválido")
    rama = s.get("branch")
    if not isinstance(rama, str) or not rama or re.search(r"<[A-Z_]+>", rama): p.append("la rama no está rellenada")
    elif rama_esperada is not None and rama != rama_esperada: p.append("la rama de la plantilla (%s) no coincide con la rama aprobada (%s)" % (rama, rama_esperada))
    d = s.get("disk")
    if not isinstance(d, dict) or set(d) != DISCO or d.get("mountPath") != "/data": p.append("disco: debe ser {name, mountPath: /data, sizeGB}")
    ev = s.get("envVars")
    if not isinstance(ev, list): return p + ["envVars ausente o mal formado"]
    vistas = {}
    for e in ev:
        if not isinstance(e, dict) or "key" not in e: p.append("entrada de envVars sin 'key'"); continue
        k = e["key"]
        if k in vistas: p.append("variable duplicada o contradictoria: %s" % k); continue
        vistas[k] = e
        if k not in ENV_ESPERADO: p.append("variable no autorizada: %s" % k); continue
        regla = ENV_ESPERADO[k]; extra = set(e) - {"key", "value", "sync"}
        if extra: p.append("%s: claves no autorizadas %s" % (k, sorted(extra)))
        if regla[0] == "sin_valor":
            if "value" in e or "sync" not in e or e.get("sync") is not False: p.append("%s: secreto con valor incorporado o sin 'sync: false'" % k)
        else:
            if "sync" in e or "value" not in e: p.append("%s: debe llevar 'value' fijo" % k)
            elif e["value"] != regla[1] or not isinstance(e["value"], str): p.append("%s: valor efectivo %r distinto del esperado %r" % (k, e["value"], regla[1]))
    for k in sorted(set(ENV_ESPERADO) - set(vistas)): p.append("falta la variable %s" % k)
    # conectores/IA/SP-API/Ads: cerrados (valores efectivos ya comprobados arriba; refuerzo explícito)
    for k in ("AMAZON_PRO_CONNECTORS", "AMAZON_PRO_SPAPI_OWN_ASINS"):
        if k in vistas and vistas[k].get("value") != "": p.append("%s habilita conectores/ASIN: debe estar vacío" % k)
    if re.search(r"\b[A-Z2-7]{32}\b|BEGIN [A-Z ]*KEY|sk-[A-Za-z0-9]{10}|AKIA[0-9A-Z]{12}", texto): p.append("posible secreto en el texto de la plantilla")
    return p


def comprobar_antes(plantilla, sha, rama, cabeza_rama, leido_en=None, max_segundos=300, ahora=None):
    p = []
    if not HEX40.match(sha or ""): p.append("el SHA aprobado no es un SHA completo de 40 caracteres")
    if not HEX40.match(cabeza_rama or ""): p.append("la cabeza de rama aportada no es un SHA completo")
    if HEX40.match(sha or "") and HEX40.match(cabeza_rama or "") and sha != cabeza_rama:
        p.append("la cabeza de la rama NO es el commit aprobado: un despliegue manual desplegaría otro código (la plantilla no fija el commit)")
    ahora = ahora or datetime.datetime.now(datetime.timezone.utc)
    try:
        t = datetime.datetime.fromisoformat((leido_en or "").replace("Z", "+00:00"))
        if t.tzinfo is None: raise ValueError
        edad = (ahora - t).total_seconds()
        if edad < -5: p.append("la lectura de la rama es del futuro: reloj o dato incorrecto")
        elif edad > max_segundos: p.append("la lectura de la cabeza de rama es antigua (%d s > %d s): repetir git ls-remote inmediatamente antes de desplegar" % (edad, max_segundos))
    except ValueError: p.append("falta o es inválida la hora UTC de la lectura (--leido-en ISO-8601 con zona)")
    p += validar_estructura(plantilla, rama)
    return p


def comprobar_despues(sha_aprobado, sha_desplegado):
    p = []
    for n, v in (("aprobado", sha_aprobado), ("desplegado", sha_desplegado)):
        if not HEX40.match(v or ""): p.append("el SHA %s no es un SHA completo de 40 caracteres" % n)
    if not p and sha_aprobado != sha_desplegado: p.append("el SHA realmente desplegado NO es el aprobado: tratar como incidente (retirar/revertir) y no abrir al público")
    return p


def main(argv):
    a = argparse.ArgumentParser(); sp = a.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("antes"); b.add_argument("--plantilla", required=True); b.add_argument("--sha", required=True); b.add_argument("--rama", required=True)
    b.add_argument("--cabeza-rama", required=True); b.add_argument("--leido-en", required=True); b.add_argument("--max-segundos", type=int, default=300)
    c = sp.add_parser("despues"); c.add_argument("--sha", required=True); c.add_argument("--sha-desplegado", required=True)
    x = a.parse_args(argv)
    p = comprobar_antes(open(x.plantilla, encoding="utf-8").read(), x.sha, x.rama, x.cabeza_rama, x.leido_en, x.max_segundos) if x.cmd == "antes" else comprobar_despues(x.sha, x.sha_desplegado)
    print(json.dumps({"ok": not p, "problemas": p}, ensure_ascii=False, indent=1)); return 0 if not p else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
