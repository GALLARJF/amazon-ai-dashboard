"""Contrasta METADATOS SANITIZADOS de un servicio con lo que el código hará realmente (modo efectivo, MFA, conectores, viabilidad de respaldo/restauración por API).
Entrada: JSON {NOMBRE_DE_VARIABLE: "<valor NO secreto>" | "SET" | "UNSET"}; para secretos basta "SET". NO acepta ni imprime valores secretos y no toca ningún servicio.
Uso: python tools/contrastar_entorno.py metadatos.json   ·   Salida: JSON con el modo efectivo y lo que cambia al activar AMAZON_PRO_ONBOARDING."""
import json, sys

SECRETOS = ("PASSWORD", "KEY", "TOKEN", "SECRET", "MFA_CONFIG")


def _set(env, k):
    v = env.get(k)
    return v is not None and v != "UNSET" and v != ""


def evaluar(env):
    host = (env.get("AMAZON_PRO_PUBLIC_HOST") if _set(env, "AMAZON_PRO_PUBLIC_HOST") else env.get("RENDER_EXTERNAL_HOSTNAME") if _set(env, "RENDER_EXTERNAL_HOSTNAME") else "")
    cloud = bool(host); staging = env.get("AMAZON_PRO_STAGING") == "1"; onb = env.get("AMAZON_PRO_ONBOARDING") == "1"
    con = (env.get("AMAZON_PRO_CONNECTORS") or "") if _set(env, "AMAZON_PRO_CONNECTORS") else ""
    mfa_cfg = _set(env, "AMAZON_PRO_MFA_CONFIG")
    modo = "local" if not cloud else ("cloud-STAGING" if staging else "cloud-PRODUCCION-LIKE (sin AMAZON_PRO_STAGING=1)")
    mfa_ahora = cloud and (not staging or mfa_cfg)
    mfa_con_onb = cloud and (not staging or mfa_cfg or onb)
    r = {"modo_efectivo": modo, "mfa_obligatorio_ahora": bool(mfa_ahora), "mfa_obligatorio_con_ONBOARDING": bool(mfa_con_onb),
         "conectores_habilitados": [c for c in con.split(",") if c.strip()], "avisos": []}
    r["conectores_bloqueados"] = not r["conectores_habilitados"]
    if cloud and not staging:
        r["avisos"] += ["Sin STAGING=1 el visor/ejecutivo recibe 403 en TODAS las lecturas salvo AMAZON_PRO_VIEWER_PRODUCCION=1 (no se activa en este plan).",
                        "Sin STAGING=1 el administrador PUEDE escribir (incluida la restauración por API); los conectores solo se bloquean por AMAZON_PRO_CONNECTORS vacío y por los cierres de cloud."]
        r["respaldo_descarga_api"] = "viable (GET /api/v07/respaldo, solo administrador, con MFA)"; r["restauracion_api"] = "viable (POST /api/v07/respaldo/subir; se aplica al reiniciar)"
    elif cloud and staging:
        r["avisos"] += ["STAGING=1: ningún rol escribe fuera de identidad; el visor lee por lista cerrada."]
        r["respaldo_descarga_api"] = "viable (GET, solo administrador)"; r["restauracion_api"] = "NO viable por API (POST bloqueado en staging): restaurar con disco/redeploy o shell del proveedor"
    if onb and not _set(env, "AMAZON_PRO_SEED_KEY"): r["avisos"].append("ONBOARDING sin AMAZON_PRO_SEED_KEY: el servidor NO arrancará (fail-closed).")
    if onb and cloud and not mfa_cfg: r["avisos"].append("ONBOARDING exige AMAZON_PRO_MFA_CONFIG con el factor del administrador.")
    if not cloud: r["avisos"].append("Sin AMAZON_PRO_PUBLIC_HOST/RENDER_EXTERNAL_HOSTNAME el servidor corre en modo local.")
    r["variables_secretas_recibidas_como_valor"] = sorted(k for k, v in env.items() if any(x in k for x in SECRETOS) and v not in ("SET", "UNSET", None, ""))
    return r


if __name__ == "__main__":
    env = json.load(open(sys.argv[1], encoding="utf-8")) if len(sys.argv) > 1 else json.load(sys.stdin)
    out = evaluar(env)
    if out["variables_secretas_recibidas_como_valor"]:
        sys.exit("RECHAZADO: has incluido valores para variables secretas (%s). Sustituye cada valor por \"SET\"." % ", ".join(out["variables_secretas_recibidas_como_valor"]))
    print(json.dumps(out, ensure_ascii=False, indent=1))
