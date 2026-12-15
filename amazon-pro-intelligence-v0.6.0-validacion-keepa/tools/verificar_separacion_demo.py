"""AHT-PRO-ONBOARDING-009 · ¿es aceptable reutilizar el staging existente para una demo? Comprueba la SEPARACIÓN LÓGICA entre la configuración ANTERIOR y la de DEMO a partir de metadatos SANITIZADOS.
Entrada: dos JSON {VARIABLE: "<valor no secreto>"|"SET"|"UNSET"} y opcional "_huella": {VARIABLE: 8 hex de sha256 calculado por el operador} para detectar secretos compartidos sin revelarlos.
Uso: python tools/verificar_separacion_demo.py anterior.json demo.json   → JSON con veredicto; rc≠0 si hay BLOQUEOS. No toca ningún servicio ni abre ninguna BD. Rechaza valores reales de variables secretas."""
import json, os, posixpath, sys

SECRETAS = ("PASSWORD", "KEY", "TOKEN", "SECRET", "MFA_CONFIG")
PROHIBIDAS = ("KEEPA_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AMAZON_PRO_AI_API_KEY", "AMAZON_PRO_SPAPI_CLIENT_ID", "AMAZON_PRO_SPAPI_CLIENT_SECRET", "AMAZON_PRO_SPAPI_REFRESH_TOKEN",
              "AMAZON_PRO_ADS_CLIENT_ID", "AMAZON_PRO_ADS_CLIENT_SECRET", "AMAZON_PRO_ADS_REFRESH_TOKEN", "AMAZON_PRO_LIVE_SPAPI", "AMAZON_PRO_LIVE_ADS", "H10_API_KEY")
COMPARTIDOS = ("AMAZON_PRO_ADMIN_PASSWORD", "AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_SEED_KEY")


def _set(e, k): return (e.get(k) or "") not in ("", "UNSET")
def _n(p): return posixpath.normpath(p.replace("\\", "/")) if p else ""
def _dentro(a, b): return a == b or a.startswith(b.rstrip("/") + "/")   # a está dentro de b (o es b)


def rutas(e):
    db = _n(e.get("AMAZON_PRO_DB") or "/app/data/amazon_pro.db")
    bk = _n(e.get("AMAZON_PRO_BACKUP_DIR") or posixpath.join(posixpath.dirname(db), "backups"))
    return {"db": db, "dir_db": posixpath.dirname(db), "restore": posixpath.join(posixpath.dirname(db), "restore"), "backups": bk}


def evaluar(ant, dem):
    bloqueos, avisos = [], []
    a, d = rutas(ant), rutas(dem)
    # 1. Directorios: la BD de demo vive en SU PROPIO directorio (comparte con la anterior restore/pendiente.db y, por defecto, backups/)
    if d["dir_db"] == a["dir_db"]: bloqueos.append("MISMO_DIRECTORIO_DE_BD: comparten %s/restore/pendiente.db y el directorio de copias por defecto; una restauración pendiente de una se aplicaría a la otra" % a["dir_db"])
    if _dentro(a["dir_db"], d["dir_db"]): bloqueos.append("DIRECTORIO_ANTERIOR_DENTRO_DE_LA_DEMO")
    if d["db"] == a["db"]: bloqueos.append("MISMA_BD")
    # 2. Copias: la rotación (keep=7) BORRA los .db más antiguos de SU directorio
    if d["backups"] == a["backups"] or _dentro(d["backups"], a["backups"]) or _dentro(a["backups"], d["backups"]) or _dentro(d["backups"], a["dir_db"]) and d["backups"] == a["dir_db"]:
        bloqueos.append("COPIAS_COMPARTIDAS: la rotación de copias de la demo borraría copias de la BD anterior")
    if d["backups"] == "/data" or d["backups"] == a["dir_db"]: bloqueos.append("COPIAS_EN_RAIZ_DEL_DISCO_O_DIRECTORIO_ANTERIOR")
    if not _set(dem, "AMAZON_PRO_BACKUP_DIR"): avisos.append("BACKUP_DIR_SIN_DEFINIR: se derivaría %s (aceptable solo si es propio); mejor definirlo" % d["backups"])
    for k in ("AMAZON_PRO_DB",):
        if not _set(dem, k): bloqueos.append("DB_SIN_DEFINIR: sin AMAZON_PRO_DB el servidor usaría /app/data (efímero, no persistente)")
    # 3. Modo
    if dem.get("AMAZON_PRO_STAGING") != "1": bloqueos.append("STAGING_NO_ACTIVO: la demo exige STAGING=1 (bloquea POST, correo simulado, fuerza IA/Keepa apagados y rechaza claves de pago en el entorno)")
    if dem.get("AMAZON_PRO_ONBOARDING") != "1": avisos.append("ONBOARDING_NO_ACTIVO")
    # 4. Usuarios y secretos heredados del entorno anterior
    for k in ("AMAZON_PRO_SEED_USERS", "AMAZON_PRO_SEED_VIEWERS", "AMAZON_PRO_ROTATE", "AMAZON_PRO_RECOVER_USERS"):
        if _set(dem, k): bloqueos.append("%s_HEREDADA: crearía/rotaría usuarios de la cuenta anterior en la BD de demo" % k)
    for k in sorted(dem):
        if k.startswith("AMAZON_PRO_PASSWORD_") and _set(dem, k): bloqueos.append("%s_PRESENTE: contraseña de usuario de la configuración anterior" % k)
    for k in PROHIBIDAS:
        if _set(dem, k): bloqueos.append("CREDENCIAL_PROHIBIDA_%s" % k)
    if _set(dem, "AMAZON_PRO_CONNECTORS"): bloqueos.append("CONECTORES_HABILITADOS")
    if dem.get("AMAZON_PRO_VIEWER_PRODUCCION") in ("1", "true"): bloqueos.append("VIEWER_PRODUCCION_ACTIVA")
    # 5. Factores compartidos (por huella opcional)
    ha, hd = ant.get("_huella") or {}, dem.get("_huella") or {}
    for k in COMPARTIDOS:
        if not _set(dem, k): bloqueos.append("%s_AUSENTE" % k)
        elif k in ha and k in hd and ha[k] == hd[k]: bloqueos.append("%s_COMPARTIDO con la configuración anterior (misma huella)" % k)
        elif not (k in ha and k in hd): avisos.append("%s: sin huellas para comprobar que es NUEVO (el operador debe confirmarlo)" % k)
    # 6. Valores reales de secretos en la entrada
    reales = sorted({k for e in (ant, dem) for k, v in e.items() if not k.startswith("_") and any(x in k for x in SECRETAS) and v not in ("SET", "UNSET", None, "")})
    return {"bloqueos": bloqueos, "avisos": avisos, "rutas_anterior": a, "rutas_demo": d, "veredicto": "SEPARACION_LOGICA_ACEPTABLE (no equivale a aislamiento de infraestructura)" if not bloqueos else "BLOQUEADO", "secretos_recibidos_como_valor": reales}


if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    ant, dem = (json.load(open(p, encoding="utf-8")) for p in sys.argv[1:3])
    r = evaluar(ant, dem)
    if r["secretos_recibidos_como_valor"]: sys.exit("RECHAZADO: valores para variables secretas (%s); usa \"SET\"." % ", ".join(r["secretos_recibidos_como_valor"]))
    print(json.dumps(r, ensure_ascii=False, indent=1)); sys.exit(1 if r["bloqueos"] else 0)
