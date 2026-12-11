"""Comprobación PREVIA a un despliegue manual (no despliega ni contacta con ningún proveedor; solo lee ficheros y compara cadenas).
La plantilla de Render fija la RAMA (autoDeploy desactivado) pero NO fija por sí sola el commit: un despliegue manual toma la cabeza de la rama en ese momento.
Por eso el procedimiento exige que el operador aporte (1) el SHA aprobado y (2) la cabeza REAL de la rama (git ls-remote origin refs/heads/<rama>) y esta herramienta
solo da OK si coinciden y la plantilla rellenada cumple los cierres. Uso:
  python tools/comprobar_despliegue.py --plantilla RENDER_RELLENADA.yaml --sha <40 hex aprobado> --rama <rama> --cabeza-rama <40 hex de ls-remote>"""
import argparse, json, re, sys
HEX40 = re.compile(r"^[0-9a-f]{40}$")
OBLIGATORIAS_SIN_VALOR = ("AMAZON_PRO_PUBLIC_HOST", "AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_ADMIN_PASSWORD", "AMAZON_PRO_PASSWORD_SERGIO")
CERRADAS = {"AMAZON_PRO_AI_ENABLE": '"0"', "AMAZON_PRO_KEEPA_ENABLE": '"0"', "AMAZON_PRO_LIVE_SPAPI": '"0"', "AMAZON_PRO_LIVE_ADS": '"0"', "AMAZON_PRO_CONNECTORS": '""', "AMAZON_PRO_SPAPI_OWN_ASINS": '""'}


def comprobar(plantilla, sha, rama, cabeza_rama):
    p = []
    cuerpo = "\n".join(l for l in plantilla.splitlines() if not l.lstrip().startswith("#"))
    if not HEX40.match(sha or ""): p.append("el SHA aprobado no es un SHA completo de 40 caracteres")
    if not HEX40.match(cabeza_rama or ""): p.append("la cabeza de rama aportada no es un SHA completo")
    if HEX40.match(sha or "") and HEX40.match(cabeza_rama or "") and sha != cabeza_rama:
        p.append("la cabeza de la rama NO es el commit aprobado: un despliegue manual desplegaría otro código (la plantilla no fija el commit)")
    if re.search(r"<[A-Z_]+>", cuerpo): p.append("quedan marcadores <...> sin rellenar")
    m = re.search(r"^\s+branch:\s*(\S+)", cuerpo, re.M)
    if not m or m.group(1) != rama: p.append("la rama de la plantilla no coincide con la rama aprobada")
    if not re.search(r"^\s+region:\s*frankfurt\b", cuerpo, re.M): p.append("la región no es Frankfurt")
    if not re.search(r"^\s+autoDeploy:\s*false\b", cuerpo, re.M): p.append("autoDeploy no está desactivado")
    for k in OBLIGATORIAS_SIN_VALOR:
        if not re.search(r"- key: %s\s*(?:#[^\n]*)?\n\s+sync: false" % k, cuerpo): p.append("%s debe ser sync: false (sin valor en el fichero)" % k)
    for k, v in CERRADAS.items():
        if not re.search(r"- key: %s\s*(?:#[^\n]*)?\n\s+value: %s" % (k, re.escape(v)), cuerpo): p.append("%s no está cerrado en la plantilla" % k)
    if re.search(r"startCommand|dockerCommand", cuerpo): p.append("la plantilla redefine el comando de arranque: se omitiría el entrypoint con controles fail-closed")
    if re.search(r"\b[A-Z2-7]{32}\b|BEGIN [A-Z ]*KEY|sk-[A-Za-z0-9]{10}", plantilla): p.append("posible secreto en la plantilla")
    return p


def main(argv):
    a = argparse.ArgumentParser(); a.add_argument("--plantilla", required=True); a.add_argument("--sha", required=True); a.add_argument("--rama", required=True); a.add_argument("--cabeza-rama", required=True)
    x = a.parse_args(argv); p = comprobar(open(x.plantilla, encoding="utf-8").read(), x.sha, x.rama, x.cabeza_rama)
    print(json.dumps({"ok": not p, "problemas": p}, ensure_ascii=False, indent=1)); return 0 if not p else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
