#!/usr/bin/env python3
"""Preflight del STAGING FRANKFURT EXISTENTE para la aceptación DEMO (harness EXTERNO al candidato: no modifica ni forma parte del SHA congelado).
Solo stdlib. No contacta con ningún proveedor ni abre ninguna BD. Entrada y salida SANITIZADAS: nombres de variable, valores NO secretos, "SET"/"UNSET", PASS/FAIL. Nunca valores ni huellas de secretos.
Subcomandos:
  metadatos   --env FICHERO.env --salida META.json        Convierte un .env LOCAL (copia del panel, fuera de GitHub) en metadatos sanitizados.
  verificar   --servicio S.json --anterior A.json --demo D.json --sha SHA --cabeza-rama SHA --leido-en ISO [--max-segundos 300] [--raiz-demo /data/demo-pro020]   → P1..P4 + reglas DEMO; rc≠0 si FAIL.
  comparar-factor --nombre VARIABLE                       Pide DOS valores (getpass) y dice solo IGUAL/DISTINTO (nada se guarda ni se imprime).
S.json (lo anota el operador desde el panel): {"nombre","region","autoDeploy","rootDir","rama","sha_desplegado","disco":{"mountPath","sizeGB"},"workers":0,"cron":0,"dominio_publico"}"""
import argparse, datetime, getpass, json, posixpath, re, sys

HEX40 = re.compile(r"^[0-9a-f]{40}$")
NO_SECRETAS_OK = {  # variables cuyo VALOR puede viajar en claro (no secretas)
    "AMAZON_PRO_STAGING", "AMAZON_PRO_BIND", "AMAZON_PRO_DB", "AMAZON_PRO_BACKUP_DIR", "AMAZON_PRO_AI_ENABLE", "AMAZON_PRO_KEEPA_ENABLE", "AMAZON_PRO_NO_WORKER",
    "AMAZON_PRO_ONBOARDING", "AMAZON_PRO_INVENTARIO_PERSISTENTE", "AMAZON_PRO_INVENTARIO_DB", "AMAZON_PRO_INGESTA_MOCK", "AMAZON_PRO_CANALES_MOCK", "AMAZON_PRO_INVENTARIO_MOCK",
    "AMAZON_PRO_LIVE_SPAPI", "AMAZON_PRO_LIVE_ADS", "AMAZON_PRO_CONNECTORS", "AMAZON_PRO_VIEWER_PRODUCCION", "AMAZON_PRO_PUBLIC_HOST"}
SECRETAS = ("PASSWORD", "KEY", "TOKEN", "SECRET", "MFA_CONFIG", "SEED_USERS", "SEED_VIEWERS", "ROTATE", "RECOVER")
PROHIBIDAS = ("KEEPA_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AMAZON_PRO_AI_API_KEY", "AMAZON_PRO_SPAPI_CLIENT_ID", "AMAZON_PRO_SPAPI_CLIENT_SECRET", "AMAZON_PRO_SPAPI_REFRESH_TOKEN",
              "AMAZON_PRO_ADS_CLIENT_ID", "AMAZON_PRO_ADS_CLIENT_SECRET", "AMAZON_PRO_ADS_REFRESH_TOKEN", "H10_API_KEY", "AMAZON_PRO_CRM_URL", "AMAZON_PRO_CRM_TOKEN")
NOMBRE_SERVICIO = "amazon-pro-intelligence-staging-fra"


def _n(p): return posixpath.normpath(p.replace("\\", "/")) if p else ""
def _dentro(a, b): return a == b or a.startswith(b.rstrip("/") + "/")
def _set(e, k): return str(e.get(k) or "") not in ("", "UNSET")


def sanitizar_env(texto):
    """.env local → {VARIABLE: valor no secreto | 'SET' | 'UNSET'}. Cualquier variable fuera de la lista blanca o con pinta de secreto se reduce a SET/UNSET."""
    out = {}
    for linea in texto.splitlines():
        l = linea.strip()
        if not l or l.startswith("#") or "=" not in l: continue
        k, v = l.split("=", 1); k = k.strip(); v = v.strip().strip('"').strip("'")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k): continue
        out[k] = v if (k in NO_SECRETAS_OK and not any(s in k for s in SECRETAS)) else ("SET" if v else "UNSET")
    return out


RAIZ_DEMO_POR_DEFECTO = "/data/demo-pro020"


def verificar(servicio, ant, dem, sha, cabeza, leido_en, max_s=300, ahora=None, raiz=RAIZ_DEMO_POR_DEFECTO):
    r = []  # (id, estado, detalle)
    def add(i, ok, d): r.append((i, "PASS" if ok else "FAIL", d))
    # P1 · SHA aprobado = cabeza remota leída hace poco
    ahora = ahora or datetime.datetime.now(datetime.timezone.utc)
    ok = bool(HEX40.match(sha or "")) and sha == cabeza
    try:
        t = datetime.datetime.fromisoformat((leido_en or "").replace("Z", "+00:00")); edad = (ahora - t).total_seconds()
        fresco = t.tzinfo is not None and -5 <= edad <= max_s
    except ValueError: fresco = False
    add("P1.sha_aprobado_igual_cabeza_remota", ok, "SHA aprobado %s…" % (sha or "")[:12] if ok else "la cabeza de la rama no es el SHA aprobado (o SHA inválido)")
    add("P1.lectura_reciente", fresco, "lectura de ls-remote ≤ %d s" % max_s if fresco else "falta/obsoleta la hora UTC de ls-remote: repetir inmediatamente antes de desplegar")
    # P2 se comprueba con check-runs (fuera de este script): se declara explícitamente
    r.append(("P2.ci_4_de_4", "EXTERNO", "comprobar con la API de check-runs del SHA exacto"))
    # P3 · servicio EXISTENTE (no la plantilla de producción)
    s = servicio
    add("P3.servicio_nombre", s.get("nombre") == NOMBRE_SERVICIO, "nombre lógico %r" % s.get("nombre"))
    add("P3.region_frankfurt", str(s.get("region", "")).lower() == "frankfurt", "región %r" % s.get("region"))
    add("P3.autodeploy_off", s.get("autoDeploy") is False, "autoDeploy=%r" % s.get("autoDeploy"))
    add("P3.rootDir_correcto", s.get("rootDir") == "amazon-pro-intelligence-v0.6.0-validacion-keepa", "rootDir=%r" % s.get("rootDir"))
    d = s.get("disco") or {}
    add("P3.disco_data_1gb", d.get("mountPath") == "/data" and d.get("sizeGB") == 1, "disco %r" % d)
    add("P3.sin_workers_ni_cron", not s.get("workers") and not s.get("cron"), "workers=%r cron=%r" % (s.get("workers"), s.get("cron")))
    add("P3.sin_servicios_extra", int(s.get("servicios_en_workspace_nuevos", 0)) == 0, "no se crean servicios ni dominios nuevos (sin coste)")
    # P3 · modo DEMO/STAGING del entorno
    add("P3.STAGING_1", dem.get("AMAZON_PRO_STAGING") == "1", "STAGING=1 ⇒ POST denegado, sin salida a Internet, conectores cerrados")
    add("P3.integraciones_off", dem.get("AMAZON_PRO_AI_ENABLE") == "0" and dem.get("AMAZON_PRO_KEEPA_ENABLE") == "0" and not _set(dem, "AMAZON_PRO_CONNECTORS")
        and dem.get("AMAZON_PRO_LIVE_SPAPI") in (None, "0", "UNSET") and dem.get("AMAZON_PRO_LIVE_ADS") in (None, "0", "UNSET"), "IA, Keepa, conectores, SP-API y Ads cerrados")
    add("P3.workers_off", dem.get("AMAZON_PRO_NO_WORKER") == "1", "NO_WORKER=1")
    ban = [k for k in PROHIBIDAS if _set(dem, k)]
    add("P3.sin_credenciales_externas", not ban, "variables prohibidas presentes: %s" % ", ".join(ban) if ban else "ninguna credencial de SP-API/Ads/Keepa/IA/CRM")
    add("P3.viewer_coherente", not _set(dem, "AMAZON_PRO_SEED_VIEWERS") and not _set(dem, "AMAZON_PRO_SEED_USERS") and not any(k.startswith("AMAZON_PRO_PASSWORD_") and _set(dem, k) for k in dem),
        "sin SEED_VIEWERS/SEED_USERS/PASSWORD_* heredados: el viewer DEMO se crea nuevo (alta por invitación) y es solo lectura; el viewer antiguo no se reutiliza")
    add("P3.sin_viewer_produccion", dem.get("AMAZON_PRO_VIEWER_PRODUCCION") not in ("1", "true"), "VIEWER_PRODUCCION no activa")
    # P4 · aislamiento: RAÍZ NUEVA e independiente de la raíz REAL anterior (no se asume: se deriva de las rutas declaradas del entorno anterior)
    raiz = _n(raiz)
    db = _n(dem.get("AMAZON_PRO_DB")); bk = _n(dem.get("AMAZON_PRO_BACKUP_DIR")); inv = _n(dem.get("AMAZON_PRO_INVENTARIO_DB"))
    adb = _n(ant.get("AMAZON_PRO_DB")); abk = _n(ant.get("AMAZON_PRO_BACKUP_DIR")); ainv = _n(ant.get("AMAZON_PRO_INVENTARIO_DB"))
    add("P4.rutas_anteriores_declaradas_rollback_exacto", bool(adb) and bool(abk), "anterior: DB=%s BACKUP_DIR=%s (deben venir declaradas del entorno real; sin ellas el rollback no es exacto)" % (adb or "NO DECLARADA", abk or "NO DECLARADO"))
    prev = [x for x in (adb, abk, ainv, posixpath.dirname(adb) if adb else "") if x]
    add("P4.raiz_valida", raiz.startswith("/data/") and raiz != "/data" and ".." not in raiz, "raíz DEMO %s (bajo /data, nunca /data)" % raiz)
    add("P4.raiz_independiente_de_anterior_real", bool(prev) and not any(_dentro(x, raiz) or _dentro(raiz, x) for x in prev), "la raíz nueva ni contiene ni está contenida en ninguna ruta real anterior (%s)" % ", ".join(prev) if prev else "sin rutas anteriores")
    for etiqueta, ruta in (("DB", db), ("BACKUP_DIR", bk), ("INVENTARIO_DB", inv)):
        add("P4.%s_bajo_raiz_nueva" % etiqueta, bool(ruta) and _dentro(ruta, raiz) and ruta != raiz, "%s=%s (debe vivir bajo %s)" % (etiqueta, ruta or "SIN DEFINIR", raiz))
    add("P4.BD_distinta_de_la_anterior", bool(db) and db != adb, "BD DEMO ≠ BD anterior (%s)" % adb)
    add("P4.copias_no_compartidas", bool(bk) and bool(abk) and not (_dentro(bk, abk) or _dentro(abk, bk)), "la rotación de copias de DEMO no puede borrar las de la BD anterior")
    add("P4.restore_pendiente_separado", bool(db) and bool(adb) and posixpath.dirname(db) != posixpath.dirname(adb), "restore/pendiente.db de DEMO distinto del de la configuración anterior")
    for k in ("AMAZON_PRO_ADMIN_PASSWORD", "AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_SEED_KEY"):
        add("P4.%s_presente" % k, _set(dem, k), "definido (SET); que sea NUEVO se confirma con `comparar-factor`, nunca por hash")
    add("P4.ONBOARDING_1", dem.get("AMAZON_PRO_ONBOARDING") == "1", "alta por invitación (únicas escrituras admitidas con STAGING=1: login/logout y endpoints de identidad; el resto POST → 403)")
    ok_all = all(e in ("PASS", "EXTERNO") for _, e, _ in r)
    return ok_all, r


def main(argv):
    a = argparse.ArgumentParser(); sp = a.add_subparsers(dest="c", required=True)
    m = sp.add_parser("metadatos"); m.add_argument("--env", required=True); m.add_argument("--salida", required=True)
    v = sp.add_parser("verificar")
    for k in ("servicio", "anterior", "demo", "sha", "cabeza-rama", "leido-en"): v.add_argument("--" + k, required=True)
    v.add_argument("--max-segundos", type=int, default=300); v.add_argument("--raiz-demo", default=RAIZ_DEMO_POR_DEFECTO)
    f = sp.add_parser("comparar-factor"); f.add_argument("--nombre", required=True)
    x = a.parse_args(argv)
    if x.c == "metadatos":
        meta = sanitizar_env(open(x.env, encoding="utf-8").read()); json.dump(meta, open(x.salida, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print(json.dumps({"variables": len(meta), "secretas_reducidas_a_SET_UNSET": sum(1 for v in meta.values() if v in ("SET", "UNSET"))})); return 0
    if x.c == "comparar-factor":
        a1 = getpass.getpass("Valor ANTERIOR de %s: " % x.nombre); a2 = getpass.getpass("Valor DEMO de %s: " % x.nombre)
        print("IGUAL (FAIL: debe ser distinto)" if a1 == a2 else "DISTINTO (PASS)"); return 0 if a1 != a2 else 1
    L = lambda p: json.load(open(p, encoding="utf-8"))
    ok, r = verificar(L(x.servicio), L(x.anterior), L(x.demo), x.sha, getattr(x, "cabeza_rama"), x.leido_en, x.max_segundos, raiz=x.raiz_demo)
    print(json.dumps({"ok": ok, "comprobaciones": [{"id": i, "estado": e, "detalle": d} for i, e, d in r]}, ensure_ascii=False, indent=1)); return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
