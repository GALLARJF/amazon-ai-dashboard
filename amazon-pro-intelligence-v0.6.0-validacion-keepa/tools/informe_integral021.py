"""AHT-PRO-021 · Informe legible (sintético, sin red) de la simulación integral ACTIVCORE: 7 coworkers + Director sobre el inventario persistente.
Uso: python tools/informe_integral021.py   (usa una BD temporal; no escribe en ninguna base real; sin IA, sin red, sin credenciales)."""
import os, sys, tempfile, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from backend import persist020 as P, ingesta020 as G, escenario020 as S, integral021 as IN, coworkers as C


def main():
    t = tempfile.mkdtemp()
    try:
        p = os.path.join(t, "demo.db"); P.migrar(p); l = P.LedgerDB(p)
        for it, (k, pr) in S.params_catalogo().items(): l.alta_item(S.CUENTA, it, k, pr, "demo")
        ing = G.Ingestor(l, permitida=True); S.cargar(l, ing, variante="insumo")
        r = IN.ejecutar(l, ing, S.CUENTA, S.CORTE, "2026-12-29")
        print("SIMULACIÓN SINTÉTICA ACTIVCORE (no es dato real; sin red ni IA) · corte %s" % r["corte"])
        for x in r["log"]: print("  %-12s %-20s verificación=%s hallazgos=%d%s" % (x["coworker"], x["estado"], x["checks_ok"], x["hallazgos"], (" · falta: " + "; ".join(x["faltan"])) if x["faltan"] else ""))
        print("ALERTAS:"); [print("  [%s] %s" % (a["nivel"], a["motivo"])) for a in r["alertas"]]
        print("DIRECTOR (arbitraje por prioridad):"); [print("  %s: %s → %s (%s)" % (d["regla"], d["coworker"], d["accion"], d["razon"])) for d in r["arbitraje"]["decisiones"]]
        pd = r["pedido_sugerido"]
        if pd: print("PEDIDO SUGERIDO: %d uds (requiere aprobación humana; no se crea ningún pedido)\n  %s" % (pd["unidades"], "\n  ".join(pd["explicacion"])))
    finally: shutil.rmtree(t, ignore_errors=True)


if __name__ == "__main__": main()
