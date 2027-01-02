#!/usr/bin/env python3
"""Verificador de la configuración GUARDADA en el Dashboard de Render (harness EXTERNO; no toca Render ni el candidato). Solo stdlib. Pensado para Windows (portapapeles + PowerShell SecureString); la lógica de validación es pura y multiplataforma.
FLUJO: José copia desde el Dashboard («Environment» → editar como .env) al PORTAPAPELES; este script lo lee, lo compara EN MEMORIA con (a) la instantánea ORIGINAL validada y (b) las credenciales DEMO nuevas, y sobrescribe el portapapeles SIEMPRE (también ante fallo), comprobando la sobrescritura.
NUNCA imprime valores, longitudes, huellas ni nombres arbitrarios derivados de entradas malformadas: solo nombres de la lista cerrada de 17 y códigos PASS/FAIL. No escribe ficheros en claro. No usa red.
FORMATOS REALES (confirmados por la revisión de ChatGPT, 2 ene): los .dpapi NO son blobs crudos de CryptProtectData; son texto de `ConvertFrom-SecureString` (protegido por DPAPI del usuario Windows actual) guardado con Set-Content. Lectura: ConvertTo-SecureString (Get-Content -Raw).Trim() + NetworkCredential.Password, solo en memoria.
  · ORIGINAL: %LOCALAPPDATA%\\AHT-Seguridad\\Configuracion-Local\\Frankfurt-*.dpapi, exportación .env de 14 variables. Se exige RUTA EXPLÍCITA de la instantánea validada (sin comodines ni carpetas; opcional --original-sha256 del fichero cifrado).
  · NUEVO: PRO020-Credenciales.dpapi en ese mismo directorio; JSON con propiedades `password`, `mfa`, `seed` (NO es .env). `mfa` puede ser el secreto Base32 de `admin` o ya el JSON {admin: Base32}; se compara SEMÁNTICAMENTE con MFA_CONFIG.
Uso (PowerShell, estación del titular):
  python verificar_config_guardada_windows.py --original RUTA\\Frankfurt-XXXX.dpapi --nuevo RUTA\\PRO020-Credenciales.dpapi --host HOST_PUBLICO_AUTORIZADO [--raiz /data/demo-pro020] [--original-sha256 HEX] [--seed-anterior RUTA.dpapi]
  --seed-anterior: contenedor JSON con la seed EXPUESTA (misma forma que el nuevo); exige seed distinta y password/mfa iguales (rotación SOLO de la seed).
Windows real: NO PROBADO en este entorno (solo mocks y, en Windows, el test opcional con datos ficticios)."""
import argparse, base64, binascii, hashlib, json, os, re, subprocess, sys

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
        if k in vistos: err.append("DUPLICADA_%s" % (k if k in ESPERADAS else "NO_RECONOCIDA")); continue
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
    if not isinstance(v, str): return False
    try:
        d = json.loads(v)
        return isinstance(d, dict) and bool(d) and all(isinstance(k, str) and k.isidentifier() and isinstance(x, str) and re.fullmatch(r"[A-Z2-7]{32}", x) for k, x in d.items()) and len(set(d.values())) == len(d)
    except ValueError: return False


def _mfa_dict_seguro(v):
    try: return json.loads(v) if _mfa_valida(v) else None
    except (ValueError, TypeError): return None


def verificar(guardada, errores_parseo, original, nuevo, host=None, raiz=RAIZ_POR_DEFECTO):
    """Devuelve lista de (id, 'PASS'|'FAIL'|'PENDIENTE', detalle sin valores)."""
    r = []
    def add(i, ok, d): r.append((i, "PASS" if ok else "FAIL", d))
    add("formato.sin_errores_de_parseo", not errores_parseo, "; ".join(errores_parseo) if errores_parseo else "líneas NOMBRE=valor válidas, sin duplicadas")
    faltan = sorted(set(ESPERADAS) - set(guardada)); sobran = sorted(set(guardada) - set(ESPERADAS))
    add("nombres.17_esperados_sin_faltas", not faltan, "faltan: %s" % ", ".join(faltan) if faltan else "17/17")
    add("nombres.sin_extras", not sobran, "%d variable(s) no esperada(s) (nombres no mostrados)" % len(sobran) if sobran else "ninguna")
    g = guardada
    for k, esperado in (("AMAZON_PRO_STAGING", "1"), ("AMAZON_PRO_ONBOARDING", "1"), ("AMAZON_PRO_AI_ENABLE", "0"), ("AMAZON_PRO_KEEPA_ENABLE", "0"), ("AMAZON_PRO_NO_WORKER", "1"), ("AMAZON_PRO_INVENTARIO_PERSISTENTE", "1")):
        add("flags.%s" % k, g.get(k) == esperado, "debe ser %s" % esperado)
    add("aislamiento.CONNECTORS_presente_y_vacio", "AMAZON_PRO_CONNECTORS" in g and g["AMAZON_PRO_CONNECTORS"] == "", "la matriz de 17 exige CONNECTORS presente y explícitamente vacío (conectores cerrados)")
    raiz = raiz.rstrip("/")
    for k, suf in (("AMAZON_PRO_DB", "/amazon_pro_demo.db"), ("AMAZON_PRO_BACKUP_DIR", "/backups"), ("AMAZON_PRO_INVENTARIO_DB", "/inventario020.db")):
        add("rutas.%s" % k, g.get(k) == raiz + suf, "debe ser %s" % (raiz + suf))
    hst = g.get("AMAZON_PRO_PUBLIC_HOST", "")
    add("host.PUBLIC_HOST_igual_al_autorizado", bool(host) and bool(re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", hst)) and hst == host, "coincide exactamente con el host autorizado (--host)" if host else "falta --host: variable añadida a las 14 originales, se exige el host exacto autorizado")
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
        if k not in nuevo: r.append(("secretos.%s_igual_a_nuevo" % k, "FAIL", "no consta en las credenciales nuevas")); continue
        if k == "AMAZON_PRO_MFA_CONFIG":
            mg, mn, mo = _mfa_dict_seguro(g.get(k)), _mfa_dict_seguro(nuevo[k]), _mfa_dict_seguro(original.get(k)); igual = mg is not None and mg == mn
            dist = lambda: mg != mo if mo is not None else g.get(k) != original.get(k)
        else: igual = g.get(k, "") != "" and g.get(k) == nuevo[k]; dist = lambda: g.get(k) != original[k]
        add("secretos.%s_igual_a_nuevo" % k, igual, "la guardada coincide (comparación semántica en MFA) con la credencial DEMO nueva")
        if k in original: add("secretos.%s_distinto_de_original" % k, dist(), "distinta de la configuración anterior")
        else: r.append(("secretos.%s_distinto_de_original" % k, "PENDIENTE", "no consta en la configuración original"))
    return r


def validar_original(original, errores):
    """Instantánea original: .env sin errores, exactamente 14 variables, todas de la lista cerrada (sin mostrar nombres ajenos)."""
    ok = not errores and len(original) == 14 and set(original) <= set(ESPERADAS)
    return [("original.formato_14_variables", "PASS" if ok else "FAIL", "exportación .env válida de 14 variables conocidas" if ok else "la instantánea original no es un .env válido de 14 variables conocidas (%d error(es) de parseo, %d variable(s))" % (len(errores), len(original)))]


def _mfa_dict(v):
    """mfa → dict {usuario: Base32} o None. Acepta Base32 de `admin` o JSON."""
    if isinstance(v, str) and re.fullmatch(r"[A-Z2-7]{32}", v.strip()): return {"admin": v.strip()}
    return json.loads(v) if isinstance(v, str) and _mfa_valida(v) else None


def mapear_nuevo(texto):
    """JSON {password, mfa, seed} → ({ADMIN_PASSWORD, MFA_CONFIG(JSON compacto admin), SEED_KEY}, [resultados de formato]). Sin valores en los mensajes."""
    res = []
    def add(i, ok, d): res.append((i, "PASS" if ok else "FAIL", d))
    try: d = json.loads(texto)
    except (ValueError, TypeError): add("nuevo.formato_json", False, "no es JSON válido"); return {}, res
    if not isinstance(d, dict): add("nuevo.formato_json", False, "no es un objeto JSON"); return {}, res
    add("nuevo.formato_json", True, "objeto JSON")
    for k in ("password", "mfa", "seed"): add("nuevo.campo_%s" % k, isinstance(d.get(k), str) and d[k].strip() != "", "presente y no vacío" if isinstance(d.get(k), str) and d[k].strip() else "ausente, vacío o no texto")
    add("nuevo.sin_campos_extra", set(d) <= {"password", "mfa", "seed"}, "solo password, mfa, seed" if set(d) <= {"password", "mfa", "seed"} else "%d campo(s) no esperado(s) (nombres no mostrados)" % len(set(d) - {"password", "mfa", "seed"}))
    out = {}
    if isinstance(d.get("password"), str) and d["password"].strip(): out["AMAZON_PRO_ADMIN_PASSWORD"] = d["password"]
    m = _mfa_dict(d.get("mfa")) if isinstance(d.get("mfa"), str) else None
    add("nuevo.mfa_valido_usuario_admin", m is not None and list(m) == ["admin"], "Base32 de 32 (o JSON) para el usuario admin" if m is not None and list(m) == ["admin"] else "mfa no es Base32 de 32 ni JSON {admin: Base32}")
    if m is not None and list(m) == ["admin"]: out["AMAZON_PRO_MFA_CONFIG"] = json.dumps(m, separators=(",", ":"))
    if isinstance(d.get("seed"), str) and d["seed"].strip():
        add("nuevo.seed_formato", _seed_valida(d["seed"].strip()), "v<N>:<base64 de 32 bytes>")
        out["AMAZON_PRO_SEED_KEY"] = d["seed"].strip()
    return out, res


def comparar_rotacion(nuevo, anterior):
    """Rotación SOLO de la seed: seed distinta de la expuesta; password y MFA idénticos (semántico)."""
    r = []
    def add(i, ok, d): r.append((i, "PASS" if ok else "FAIL", d))
    add("rotacion.seed_distinta_de_la_expuesta", bool(nuevo.get("AMAZON_PRO_SEED_KEY")) and nuevo.get("AMAZON_PRO_SEED_KEY") != anterior.get("AMAZON_PRO_SEED_KEY"), "la seed nueva difiere de la expuesta")
    add("rotacion.password_sin_cambios", nuevo.get("AMAZON_PRO_ADMIN_PASSWORD") is not None and nuevo.get("AMAZON_PRO_ADMIN_PASSWORD") == anterior.get("AMAZON_PRO_ADMIN_PASSWORD"), "admin sin regenerar")
    add("rotacion.mfa_sin_cambios", bool(nuevo.get("AMAZON_PRO_MFA_CONFIG")) and nuevo.get("AMAZON_PRO_MFA_CONFIG") == anterior.get("AMAZON_PRO_MFA_CONFIG"), "MFA sin regenerar")
    return r


def validar_rutas(ruta_original, ruta_nuevo):
    """Comprobación pura de rutas (sin tocar disco): explícitas, sin comodines, nombres y directorio esperados."""
    from pathlib import PureWindowsPath as W
    r = []
    def add(i, ok, d): r.append((i, "PASS" if ok else "FAIL", d))
    def parte(x):
        try: p = W(x)
        except Exception: return None
        return p
    po, pn = parte(ruta_original or ""), parte(ruta_nuevo or "")
    add("rutas_entrada.original_explicita", bool(po) and po.is_absolute() and not any(c in str(ruta_original) for c in "*?[]") and bool(re.fullmatch(r"Frankfurt-[^\\/*?]+\.dpapi", po.name)) and [x.lower() for x in po.parts[-3:-1]] == ["aht-seguridad", "configuracion-local"], "ruta absoluta a Frankfurt-*.dpapi exacta bajo AHT-Seguridad\\Configuracion-Local (sin comodines ni carpeta)")
    add("rutas_entrada.nuevo_explicito", bool(pn) and pn.is_absolute() and pn.name.lower() == "pro020-credenciales.dpapi" and [x.lower() for x in pn.parts[-3:-1]] == ["aht-seguridad", "configuracion-local"], "PRO020-Credenciales.dpapi bajo el mismo directorio")
    add("rutas_entrada.mismo_directorio", bool(po) and bool(pn) and po.parent == pn.parent, "original y nuevo en el mismo directorio")
    return r


def _rc(cmd, **kw): return subprocess.run(cmd, capture_output=True, **kw)


MARCADOR = "Portapapeles limpiado"   # marcador NO secreto: `Set-Clipboard -Value ''` falló en la estación del titular
_PS_LEER_SS = ("$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
               "$s = ConvertTo-SecureString ((Get-Content -LiteralPath $env:AHT_RUTA -Raw).Trim()); "
               "[Console]::Out.Write([System.Net.NetworkCredential]::new('', $s).Password)")


def leer_portapapeles():
    p = _rc(["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"])
    if p.returncode != 0: raise RuntimeError("PORTAPAPELES_NO_LEGIBLE")
    return p.stdout.decode("utf-8", "replace")


def limpiar_portapapeles():
    """Sobrescribe con un marcador no secreto y COMPRUEBA la lectura posterior. No borra el historial de Windows (Win+V)."""
    try:
        if _rc(["powershell", "-NoProfile", "-NonInteractive", "-Command", "Set-Clipboard -Value '%s'" % MARCADOR]).returncode != 0: return False
        return leer_portapapeles().strip() == MARCADOR
    except (OSError, RuntimeError): return False


def leer_dpapi(ruta):
    """Lee en memoria un .dpapi de `ConvertFrom-SecureString` (DPAPI del usuario actual). La ruta viaja por variable de entorno (sin comillas/escapes). Nada se escribe en disco; los errores no llevan contenido."""
    env = dict(os.environ, AHT_RUTA=ruta)
    p = _rc(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_LEER_SS], env=env)
    if p.returncode != 0 or not p.stdout: raise RuntimeError("SECURESTRING_NO_LEGIBLE")
    return p.stdout.decode("utf-8")


def ejecutar(ruta_original, ruta_nuevo, host, raiz, lector_portapapeles=leer_portapapeles, limpiador=limpiar_portapapeles, lector_dpapi=leer_dpapi, ruta_seed_anterior=None, sha_original=None, sha_de=None):
    """Devuelve (ok, resultados, limpieza_ok). El portapapeles se sobrescribe en `finally` (éxito, fallo de lectura o de verificación) y la limpieza se informa SIEMPRE."""
    res = validar_rutas(ruta_original, ruta_nuevo)
    limpieza = False; guardada = None
    try:
        try:
            if sha_original:
                real = sha_de(ruta_original) if sha_de else hashlib.sha256(open(ruta_original, "rb").read()).hexdigest()
                res.append(("original.sha256_fijado", "PASS" if real.lower() == sha_original.lower() else "FAIL", "SHA-256 del fichero cifrado coincide con el fijado" if real.lower() == sha_original.lower() else "SHA-256 del fichero cifrado NO coincide con el fijado"))
            original, e_o = parsear_env(lector_dpapi(ruta_original)); nuevo, r_n = mapear_nuevo(lector_dpapi(ruta_nuevo))
            guardada, err = parsear_env(lector_portapapeles())
            anterior = None
            if ruta_seed_anterior: anterior, r_a = mapear_nuevo(lector_dpapi(ruta_seed_anterior)); res += [("seed_anterior." + i, e, d) for i, e, d in r_a]
        except Exception as e:   # solo el tipo, nunca el contenido
            res.append(("entrada.lectura", "FAIL", "no se pudo leer una entrada (%s)" % type(e).__name__))
            guardada = None
        if guardada is not None:
            res += validar_original(original, e_o) + r_n + verificar(guardada, err, original, nuevo, host, raiz)
            if anterior is not None: res += comparar_rotacion(nuevo, anterior)
    finally:
        limpieza = _limpiar_seguro(limpiador)
    res.append(("portapapeles.limpiado", "PASS" if limpieza else "FAIL", "portapapeles sobrescrito con marcador no secreto y comprobado (el historial Win+V no se borra)" if limpieza else "NO se pudo comprobar la limpieza: vaciar el portapapeles manualmente"))
    return all(e == "PASS" for _, e, _ in res), res, limpieza


def _limpiar_seguro(limpiador):
    try: return bool(limpiador())
    except Exception: return False


def main(argv):
    a = argparse.ArgumentParser(description=__doc__.split("Uso")[0]); a.add_argument("--original", required=True); a.add_argument("--nuevo", required=True)
    a.add_argument("--host", required=True); a.add_argument("--raiz", default=RAIZ_POR_DEFECTO); a.add_argument("--original-sha256"); a.add_argument("--seed-anterior"); x = a.parse_args(argv)
    if os.name != "nt": print(json.dumps({"ok": False, "error": "solo Windows (portapapeles y SecureString)"})); return 2
    ok, res, _ = ejecutar(x.original, x.nuevo, x.host, x.raiz, ruta_seed_anterior=x.seed_anterior, sha_original=x.original_sha256)
    print(json.dumps({"ok": ok, "comprobaciones": [{"id": i, "estado": e, "detalle": d} for i, e, d in res]}, ensure_ascii=False, indent=1)); return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
