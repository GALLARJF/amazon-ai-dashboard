"""CLI del laboratorio:  AMAZON_PRO_SIMULATION=1 python -m backend.simlab [--seed 7] [--out DIR] [--only esc1,esc2]
Se niega a ejecutarse (código 2) si el entorno no es una simulación segura. No lee ni escribe la base de datos de la aplicación."""
import argparse, json, os, sys
from . import guard


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m backend.simlab"); ap.add_argument("--seed", type=int, default=7); ap.add_argument("--out", default=""); ap.add_argument("--only", default="")
    a = ap.parse_args(argv); probs = guard.check_startup()
    if probs: print("SIMULACIÓN RECHAZADA (fail-closed): " + "; ".join(probs), file=sys.stderr); return 2
    from . import harness, report
    rep = harness.run_all(a.seed, only=[x for x in a.only.split(",") if x] or None); md = report.markdown(rep)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        open(os.path.join(a.out, "simlab_report.json"), "w", encoding="utf-8").write(json.dumps(rep, ensure_ascii=False, indent=1, sort_keys=True, default=str))
        open(os.path.join(a.out, "simlab_report.md"), "w", encoding="utf-8").write(md)
    ag = rep["aggregate"]["agents"]; bs = rep["aggregate"]["baseline"]
    print("SIMLAB seed=%s hash=%s | reglas: P=%s R=%s falsas=%s | baseline: P=%s R=%s falsas=%s | IA externa: %s" % (rep["seed"], rep["report_hash"][:12], ag["precision"], ag["recall"], ag["false_alarms"], bs["precision"], bs["recall"], bs["false_alarms"], rep["ai"]["external_ai"]))
    return 0


if __name__ == "__main__": sys.exit(main())
