"""AHT-PRO-020 · Herramienta OFFLINE (solo mock sintético) para migrar la BD de inventario, registrar/autorizar fuentes mock e ingerir el escenario sintético.
FAIL-CLOSED: exige AMAZON_PRO_INGESTA_MOCK=1 y AMAZON_PRO_STAGING=1; sin red, sin credenciales; no toca producción. El servidor HTTP NO escribe: esta es la única vía de escritura de la fase.
Uso:  python tools/ingesta_mock020.py migrar --db RUTA [--copia DIR]
      python tools/ingesta_mock020.py escenario --db RUTA --cuenta ID [--variante base|alerta|insumo] --autorizado-por RESPONSABLE
      python tools/ingesta_mock020.py estado --db RUTA --cuenta ID"""
import argparse, json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
from backend import persist020 as P, ingesta020 as G, escenario020 as S


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("cmd", choices=("migrar", "escenario", "estado")); ap.add_argument("--db", required=True)
    ap.add_argument("--cuenta", default=S.CUENTA); ap.add_argument("--variante", default="base", choices=("base", "alerta", "insumo")); ap.add_argument("--copia"); ap.add_argument("--autorizado-por")
    a = ap.parse_args(argv)
    if os.environ.get("AMAZON_PRO_INGESTA_MOCK") != "1" or os.environ.get("AMAZON_PRO_STAGING") != "1":
        print("DENEGADO: la ingesta mock está deshabilitada (exige AMAZON_PRO_INGESTA_MOCK=1 y AMAZON_PRO_STAGING=1)", file=sys.stderr); return 2
    if a.cmd == "migrar": print(json.dumps({k: v for k, v in P.migrar(a.db, copia_previa_dir=a.copia).items() if k not in ("huella_antes", "huella_despues")}, ensure_ascii=False, default=str)); return 0
    P.migrar(a.db); ldb = P.LedgerDB(a.db)
    if a.cmd == "estado":
        print(json.dumps({"cadena": ldb.verificar_cadena(a.cuenta), "fuentes": G.Ingestor(ldb).estado_fuentes(a.cuenta), "conflictos_abiertos": len(ldb.conflictos(a.cuenta))}, ensure_ascii=False)); return 0
    if not a.autorizado_por: print("DENEGADO: indica --autorizado-por (responsable que autoriza las fuentes)", file=sys.stderr); return 2
    for it, (k, pr) in S.params_catalogo().items(): ldb.alta_item(a.cuenta, it, k, pr, a.autorizado_por)
    print(json.dumps(S.cargar(ldb, G.Ingestor(ldb, permitida=True), a.cuenta, a.variante, a.autorizado_por), ensure_ascii=False)); return 0


if __name__ == "__main__": sys.exit(main())
