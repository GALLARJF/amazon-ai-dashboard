"""Comprobación previa del CI: aborta si el entorno contiene variables de integración o secretos. NUNCA imprime valores (solo nombres, y solo si fallan).
Solo biblioteca estándar. Uso: python tools/ci_comprobar_entorno.py  → 0 limpio · 1 variables prohibidas presentes."""
import os, sys

PREFIJOS = ("AMAZON_PRO_", "KEEPA", "OPENAI", "ANTHROPIC", "H10_", "SPAPI", "LWA_", "ADS_API", "AWS_", "RENDER_", "SMTP_")
EXACTOS = frozenset({"AMAZON_PRO_SPAPI_CLIENT_ID", "AMAZON_PRO_SPAPI_CLIENT_SECRET", "AMAZON_PRO_SPAPI_REFRESH_TOKEN", "AMAZON_PRO_ADS_CLIENT_ID", "AMAZON_PRO_ADS_CLIENT_SECRET",
                     "AMAZON_PRO_ADS_REFRESH_TOKEN", "AMAZON_PRO_LIVE_SPAPI", "AMAZON_PRO_LIVE_ADS", "AMAZON_PRO_MFA_CONFIG", "AMAZON_PRO_SPAPI_OWN_ASINS", "AMAZON_PRO_CONNECTORS",
                     "AMAZON_PRO_ALERT_SMTP_PASSWORD", "AMAZON_PRO_ADMIN_PASSWORD", "KEEPA_API_KEY", "KEEPA_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AMAZON_PRO_AI_API_KEY", "H10_API_KEY"})


def prohibidas(entorno=None):
    e = os.environ if entorno is None else entorno
    return sorted(k for k in e if k.upper() in EXACTOS or k.upper().startswith(PREFIJOS))


def main():
    malas = prohibidas()
    if malas:
        print("CI abortado: hay %d variable(s) de integración o secreto en el entorno (valores omitidos): %s" % (len(malas), ", ".join(malas)))
        return 1
    print("entorno limpio: sin variables de integración")
    return 0


if __name__ == "__main__":
    sys.exit(main())
