#!/usr/bin/env python3
"""Verificador de la configuración GUARDADA en el Dashboard de Render (harness EXTERNO; no toca Render ni el candidato). Solo stdlib. Pensado para Windows (portapapeles + DPAPI); la lógica de validación es pura y multiplataforma.
FLUJO: José copia desde el Dashboard («Environment» → editar como .env) al PORTAPAPELES; este script lo lee, lo compara EN MEMORIA con (a) la configuración original y (b) las credenciales DEMO nuevas, ambas cifradas con DPAPI, y limpia el portapapeles SIEMPRE (también ante fallo).
NUNCA imprime valores, longitudes ni huellas de secretos: solo nombres de variable y códigos PASS/FAIL. No escribe ficheros en claro. No usa red.
Uso (PowerShell, estación del titular):
  python verificar_config_guardada_windows.py --original ORIGINAL.dpapi --nuevo NUEVO.dpapi [--host HOST_PUBLICO_ESPERADO] [--raiz /data/demo-pro020]
Contenedores DPAPI (ASUNCIÓN, por confirmar con José): fichero binario producido por CryptProtectData (ámbito usuario actual) cuyo contenido descifrado es texto UTF-8 en formato NOMBRE=valor por línea.
Para pruebas sin Windows la lógica se invoca con diccionarios (ver tests)."""
import argparse, base64, binascii, json, os, re, subprocess, sys

ESPERADAS = ("AMAZON_PRO_STAGING", "AMAZON_PRO_BIND", "AMAZON_PRO_PUBLIC_HOST", "AMAZON_PRO_DB", "AMAZON_PRO_BACKUP_DIR", "AMAZON_PRO_BACKUP_HOURS", "AMAZON_PRO_AI_ENABLE",
             "AMAZON_PRO_KEEPA_ENABLE", "AMAZON_PRO_NO_WORKER", "AMAZON_PRO_ONBOARDING", "AMAZON_PRO_CONNECTORS", "AMAZON_PRO_SPAPI_OWN_ASINS", "AMAZON_PRO_ADMIN_PASSWORD",
             "AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_SEED_KEY", "AMAZON_PRO_INVENTARIO_PERSISTENTE", "AMAZON_PRO_INVENTARIO_DB")   # 17 nombres
SECRETAS = ("AMAZON_PRO_ADMIN_PASSWORD", "AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_SEED_KEY")
PRESERVAR = ("AMAZON_PRO_BACKUP_HOURS", "AMAZON_PRO_SPAPI_OWN_ASINS", "AMAZON_PRO_BIND")   # deben coincidir con la configuración ANTERIOR
RAIZ_POR_DEFECTO = "/data/demo-pro020"
NOMBRE = re.compile(r"^[A-Z][A-Z0-9_]*$")


class ErrorFormato(ValueError): pass


def parsear_env(texto):
    """→ (dict, [códigos de error]). Los errores NUNCA incluyen valores. Acepta CRLF, comillas simples/dobles envolventes, comentarios y líneas vacías."""
    d, err, vistos = {}, [], set()
    for n, linea in enumerate((texto or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        l = linea.strip()
        if not l or l.startswith("#"): continue
        if l.startswith("export "): l = l[7:].lstrip()
        if "=" not in l: err.append("LINEA_%d_SIN_IGUAL" % n); continue
        k, v = l.split("=", 1); k = k.strip(); v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'": v = v[1:-1]
        if not NOMBRE.match(k): err.append("LINEA_%d_NOMBRE_INVALIDO" % n); continue
        if k in vistos: err.append("DUPLICADA_%s" % k); continue
        vistos.add(k); d[k] = v
    return d, err


def _seed_valida(v):
    try:
        partes = v.split(","); vers = set()
        for p in partes:
            m = re.fullmatch(r"v(\d+):([A-Za-z0-9+/]+={0,2})", p.strip())
            if not m or m.group(1) in vers or len(base64.b64decode(m.group(2), validate=True)) != 32: return False
            vers.add(m.group(1))
        return True
    except (binascii.Error, ValueError): return False


def _mfa_valida(v):
    try:
        d = json.loads(v)
        return isinstance(d, dict) and bool(d) and all(isinstance(k, str) and k.isidentifier() and isinstance(x, str) and re.fullmatch(r"[A-Z2-7]{32}", x) for k, x in d.items()) and len(set(d.values())) == len(d)
    except ValueError: return False


def verificar(guardada, errores_parseo, original, nuevo, host=None, raiz=RAIZ_POR_DEFECTO):
    """Devuelve lista de (id, 'PASS'|'FAIL'|'PENDIENTE', detalle sin valores)."""
    r = []
    def add(i, ok, d): r.append((i, "PASS" if ok else "FAIL", d))
    add("formato.sin_errores_de_parseo", not errores_parseo, "; ".join(errores_parseo) if errores_parseo else "líneas NOMBRE=valor válidas, sin duplicadas")
    faltan = sorted(set(ESPERADAS) - set(guardada)); sobran = sorted(set(guardada) - set(ESPERADAS))
    add("nombres.17_esperados_sin_faltas", not faltan, "faltan: %s" % ", ".join(faltan) if faltan else "17/17")
    add("nombres.sin_extras", not sobran, "no esperadas: %s" % ", ".join(sobran) if sobran else "ninguna")
    g = guardada
    for k, esperado in (("AMAZON_PRO_STAGING", "1"), ("AMAZON_PRO_ONBOARDING", "1"), ("AMAZON_PRO_AI_ENABLE", "0"), ("AMAZON_PRO_KEEPA_ENABLE", "0"), ("AMAZON_PRO_NO_WORKER", "1"), ("AMAZON_PRO_INVENTARIO_PERSISTENTE", "1")):
        add("flags.%s" % k, g.get(k) == esperado, "debe ser %s" % esperado)
    add("aislamiento.CONNECTORS_vacio_o_ausente", g.get("AMAZON_PRO_CONNECTORS", "") == "", "conectores cerrados")
    raiz = raiz.rstrip("/")
    for k, suf in (("AMAZON_PRO_DB", "/amazon_pro_demo.db"), ("AMAZON_PRO_BACKUP_DIR", "/backups"), ("AMAZON_PRO_INVENTARIO_DB", "/inventario020.db")):
        add("rutas.%s" % k, g.get(k) == raiz + suf, "debe ser %s" % (raiz + suf))
    hst = g.get("AMAZON_PRO_PUBLIC_HOST", "")
    add("host.PUBLIC_HOST_valido", bool(re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", hst)) and (host is None or hst == host), "coincide con el host esperado" if host else "formato de host válido (pasar --host para cotejarlo)")
    if host is None and original.get("AMAZON_PRO_PUBLIC_HOST"): add("host.igual_que_original", hst == original.get("AMAZON_PRO_PUBLIC_HOST"), "PUBLIC_HOST igual al de la configuración anterior")
    for k in PRESERVAR:
        if k in original: add("preservar.%s" % k, g.get(k) == original.get(k), "igual que la configuración anterior")
        else: r.append(("preservar.%s" % k, "PENDIENTE", "no consta en la configuración original"))
    rutas_antiguas = [v for v in (original.get("AMAZON_PRO_DB"), original.get("AMAZON_PRO_BACKUP_DIR"), os.path.dirname((original.get("AMAZON_PRO_DB") or "").replace("\\", "/"))) if v and v != "/"]
    usa_antigua = [k for k in ("AMAZON_PRO_DB", "AMAZON_PRO_BACKUP_DIR", "AMAZON_PRO_INVENTARIO_DB") if any((g.get(k) or "").rstrip("/") == a.rstrip("/") or (g.get(k) or "").startswith(a.rstrip("/") + "/") for a in rutas_antiguas)]
    add("rutas.ninguna_ruta_antigua", not usa_antigua, "usa ruta antigua: %s" % ", ".join(usa_antigua) if usa_antigua else "ninguna ruta de la configuración anterior")
    # Secretos: formato, igualdad con las credenciales NUEVAS y diferencia con las ORIGINALES (sin imprimir nada)
    add("secretos.MFA_CONFIG_formato", _mfa_valida(g.get("AMAZON_PRO_MFA_CONFIG", "")), "JSON {usuario: Base32 de 32}")
    add("secretos.SEED_KEY_formato", _seed_valida(g.get("AMAZON_PRO_SEED_KEY", "")), "v<N>:<base64 de 32 bytes>")
    for k in SECRETAS:
        if k not in nuevo: r.append(("secretos.%s_igual_a_nuevo" % k, "PENDIENTE", "no consta en las credenciales nuevas (DPAPI)")); continue
        add("secretos.%s_igual_a_nuevo" % k, g.get(k) == nuevo[k] and g.get(k, "") != "", "la guardada coincide exactamente con la credencial DEMO nueva")
        if k in original: add("secretos.%s_distinto_de_original" % k, g.get(k) != original[k], "distinta de la configuración anterior")
        else: r.append(("secretos.%s_distinto_de_original" % k, "PENDIENTE", "no consta en la configuración original"))
    return r


def _rc(cmd, **kw): return subprocess.run(cmd, capture_output=True, **kw)


def leer_portapapeles():
    p = _rc(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"])
    if p.returncode != 0: raise RuntimeError("PORTAPAPELES_NO_LEGIBLE")
    return p.stdout.decode("utf-8", "replace")


def limpiar_portapapeles():
    try: return _rc(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $null"]).returncode == 0
    except OSError: return False


def leer_dpapi(ruta):
    """Descifra en memoria un contenedor DPAPI (CryptProtectData, usuario actual). Solo Windows. Devuelve texto; nada se escribe en disco."""
    import ctypes
    from ctypes import wintypes
    class BLOB(ctypes.Structure): _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
    datos = open(ruta, "rb").read(); ent = BLOB(len(datos), ctypes.cast(ctypes.create_string_buffer(datos, len(datos)), ctypes.POINTER(ctypes.c_char))); sal = BLOB()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(ent), None, None, None, None, 0, ctypes.byref(sal)): raise RuntimeError("DPAPI_NO_DESCIFRA")
    try: return ctypes.string_at(sal.pbData, sal.cbData).decode("utf-8")
    finally: ctypes.windll.kernel32.LocalFree(sal.pbData)


def ejecutar(ruta_original, ruta_nuevo, host, raiz, lector_portapapeles=leer_portapapeles, limpiador=limpiar_portapapeles, lector_dpapi=leer_dpapi):
    """Devuelve (ok, resultados, limpieza_ok). El portapapeles se limpia en `finally` (éxito o fallo)."""
    limpieza = False
    try:
        try:
            original, _ = parsear_env(lector_dpapi(ruta_original)); nuevo, _ = parsear_env(lector_dpapi(ruta_nuevo))
            guardada, err = parsear_env(lector_portapapeles())
        except Exception as e:   # sin detalle del contenido: solo el tipo
            return False, [("entrada.lectura", "FAIL", "no se pudo leer (%s)" % type(e).__name__)], None
        res = verificar(guardada, err, original, nuevo, host, raiz)
    finally:
        limpieza = limpiador()
    res.append(("portapapeles.limpiado", "PASS" if limpieza else "FAIL", "portapapeles vaciado al terminar"))
    return all(e in ("PASS", "PENDIENTE") for _, e, _ in res) and not any(e == "PENDIENTE" for _, e, _ in res), res, limpieza


def main(argv):
    a = argparse.ArgumentParser(description=__doc__.split("Uso")[0]); a.add_argument("--original", required=True); a.add_argument("--nuevo", required=True)
    a.add_argument("--host"); a.add_argument("--raiz", default=RAIZ_POR_DEFECTO); x = a.parse_args(argv)
    if os.name != "nt": print(json.dumps({"ok": False, "error": "solo Windows (portapapeles y DPAPI)"})); return 2
    ok, res, _ = ejecutar(x.original, x.nuevo, x.host, x.raiz)
    print(json.dumps({"ok": ok, "comprobaciones": [{"id": i, "estado": e, "detalle": d} for i, e, d in res]}, ensure_ascii=False, indent=1)); return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
