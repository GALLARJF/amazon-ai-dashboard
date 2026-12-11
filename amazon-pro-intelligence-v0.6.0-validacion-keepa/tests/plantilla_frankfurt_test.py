"""La plantilla de Frankfurt cumple los requisitos y no contiene valores secretos; los blueprints vigentes (Oregón) no han cambiado de región ni se han tocado."""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from backend import arranque as ARR
R = []
def check(n, c, x=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + str(x) if x and not c else ""))
T = open(os.path.join(ROOT, "deploy/frankfurt/render.frankfurt.template.yaml"), encoding="utf-8").read()
lines = [l for l in T.splitlines() if not l.lstrip().startswith("#")]
body = "\n".join(lines)
def env(k):
    m = re.search(r"- key: %s\s*(?:#[^\n]*)?\n\s+(value: [^\n#]*|sync: false)" % k, body); return m.group(1).strip() if m else None
check("región Frankfurt", re.search(r"^\s+region: frankfurt\s*(?:#.*)?$", body, re.M))
check("autoDeploy desactivado (despliegue controlado)", re.search(r"^\s+autoDeploy: false\s*(?:#.*)?$", body, re.M))
check("rama y commit son marcadores sin rellenar (no apunta a ninguna rama existente)", "<RAMA_DE_DESPLIEGUE_APROBADA>" in T and "<SHA_COMPLETO_40_CARACTERES>" in T)
check("el nombre no reutiliza el de los servicios de Oregón", "name: amazon-pro-intelligence-fra" in body and "amazon-pro-intelligence-staging" not in body)
for k in ("AMAZON_PRO_PUBLIC_HOST", "AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_ADMIN_PASSWORD", "AMAZON_PRO_PASSWORD_SERGIO"):
    check("%s sin valor (sync: false)" % k, env(k) == "sync: false", env(k))
check("conectores vacíos (Ads/SP-API/Keepa sin red)", env("AMAZON_PRO_CONNECTORS") == 'value: ""')
check("IA y Keepa desactivadas", env("AMAZON_PRO_AI_ENABLE") == 'value: "0"' and env("AMAZON_PRO_KEEPA_ENABLE") == 'value: "0"')
check("SP-API y Ads live desactivados", env("AMAZON_PRO_LIVE_SPAPI") == 'value: "0"' and env("AMAZON_PRO_LIVE_ADS") == 'value: "0"')
check("lista de ASIN vacía", env("AMAZON_PRO_SPAPI_OWN_ASINS") == 'value: ""')
check("copias en el disco persistente", env("AMAZON_PRO_DB") == "value: /data/amazon_pro.db" and env("AMAZON_PRO_BACKUP_DIR") == "value: /data/backups")
claves = re.findall(r"- key: (\w+)", body)
con_valor = [k for k in claves if (env(k) or "").startswith("value:")]
check("las únicas variables con valor son no secretas", set(con_valor) <= {"AMAZON_PRO_BIND", "AMAZON_PRO_DB", "AMAZON_PRO_BACKUP_DIR", "AMAZON_PRO_BACKUP_HOURS", "AMAZON_PRO_SEED_USERS", "AMAZON_PRO_CONNECTORS", "AMAZON_PRO_AI_ENABLE", "AMAZON_PRO_KEEPA_ENABLE", "AMAZON_PRO_LIVE_SPAPI", "AMAZON_PRO_LIVE_ADS", "AMAZON_PRO_SPAPI_OWN_ASINS"}, con_valor)
check("no hay secretos conocidos (TOTP Base32 de 32, claves sk-/AKIA, PEM, contraseñas)", not re.search(r"\b[A-Z2-7]{32}\b|sk-[A-Za-z0-9]{10}|AKIA[0-9A-Z]{12}|BEGIN [A-Z ]*KEY|amzn1\.", T))
# Fail-closed: con el entorno que impone la plantilla, falta de host/MFA se rechaza, y con ambos presentes se admite
base = {"AMAZON_PRO_BIND": "0.0.0.0", "AMAZON_PRO_ADMIN_PASSWORD": "x" * 12}
check("plantilla sin PUBLIC_HOST ni MFA: el arranque se rechaza", ARR.evaluar(base) != [])
ok = dict(base, AMAZON_PRO_PUBLIC_HOST="amazon-fra.ejemplo.test", AMAZON_PRO_MFA_CONFIG='{"admin":"%s"}' % ("A" * 32))
check("con host válido y MFA con factor admin, el arranque es admisible", ARR.evaluar(ok) == [], ARR.evaluar(ok))
# Oregón intacto
for f in ("render.yaml", "render.staging.yaml"):
    t = open(os.path.join(ROOT, f), encoding="utf-8").read()
    check("%s no menciona Frankfurt (los servicios vigentes no se han modificado de región)" % f, "frankfurt" not in t.lower())

# ---- Entrypoint real y procedimiento manual de despliegue (sin desplegar) ----
sys.path.insert(0, os.path.join(ROOT, "tools"))
import comprobar_despliegue as CD
df = open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
check("el contenedor arranca por el entrypoint real (`python server.py`) sin ENTRYPOINT alternativo", re.search(r'^CMD \["python", "server.py"\]\s*$', df, re.M) and "ENTRYPOINT" not in df)
check("ni la plantilla ni los blueprints vigentes redefinen el comando de arranque", not re.search(r"startCommand|dockerCommand", T + open(os.path.join(ROOT, "render.yaml"), encoding="utf-8").read() + open(os.path.join(ROOT, "render.staging.yaml"), encoding="utf-8").read()))
SHA = "a" * 40; OTRO = "b" * 40
lleno = T.replace("<RAMA_DE_DESPLIEGUE_APROBADA>", "release/aprobada").replace("<SHA_COMPLETO_40_CARACTERES>", SHA)
check("plantilla sin rellenar: el procedimiento la rechaza (marcadores)", any("marcadores" in x for x in CD.comprobar(T, SHA, "release/aprobada", SHA)))
check("plantilla rellenada + cabeza de rama = SHA aprobado: sin problemas", CD.comprobar(lleno, SHA, "release/aprobada", SHA) == [], CD.comprobar(lleno, SHA, "release/aprobada", SHA))
check("la rama avanzó tras la aprobación (cabeza ≠ SHA): RECHAZADO (la plantilla no fija el commit)", any("NO es el commit aprobado" in x for x in CD.comprobar(lleno, SHA, "release/aprobada", OTRO)))
check("rama de la plantilla distinta de la aprobada: rechazado", any("rama de la plantilla" in x for x in CD.comprobar(lleno, SHA, "otra", SHA)))
check("SHA abreviado: rechazado", any("40 caracteres" in x for x in CD.comprobar(lleno, "abc1234", "release/aprobada", SHA)))
check("plantilla con un secreto con valor: rechazada", CD.comprobar(lleno.replace("- key: AMAZON_PRO_MFA_CONFIG\n        sync: false", "- key: AMAZON_PRO_MFA_CONFIG\n        value: x"), SHA, "release/aprobada", SHA) != [])
check("plantilla con IA abierta: rechazada", any("AMAZON_PRO_AI_ENABLE" in x for x in CD.comprobar(lleno.replace('key: AMAZON_PRO_AI_ENABLE              # IA desactivada inicialmente\n        value: "0"', 'key: AMAZON_PRO_AI_ENABLE\n        value: "1"'), SHA, "release/aprobada", SHA)))
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
