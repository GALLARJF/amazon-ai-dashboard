"""AHT-PRO-021 · Ejecuta las suites de seguridad/E2E de la CI (lista fija) con el MISMO entorno fijado y emite una tabla PASS/FAIL por suite y por comprobación.
Uso (entorno reproducible): python -m venv v && v/bin/pip install --require-hashes --only-binary=:all: -r requirements-ci-hashes.txt -r requirements-e2e-hashes.txt
      CHROME_BIN=$(command -v google-chrome) v/bin/python tools/matriz_e2e021.py --salida DIR [--paralelo 4]
No toca la red (PYTHONPATH=tests/_sin_red), no reescribe capturas (CI=1), no usa credenciales. No altera ni omite ninguna aserción: solo ejecuta y registra."""
import argparse, concurrent.futures as cf, importlib.metadata as md, json, os, platform, re, subprocess, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUITES = """acceso_010 acl_estricta admin_e2e_011 alert_access alert_channel alta_individual arranque_failclosed canal_e2e_018 catalogo_013 ci_entorno dash7 dash_e2e_013 demo_dos_bd demo_rollback envfile
icono_aht_pro inventario_e2e_019 inventario_e2e_020 migracion_segura onboarding_004 onboarding_005 onboarding_006_modo onboarding_013 perimetro_cloud plantilla_frankfurt pro015_barrido_rutas
pro016_spapi_lectura pro016_validacion_remota pro017_coworkers pro018_canales pro019_inventario pro020_persistencia pro021_integral rbac_mfa_matriz respaldo_remoto_cierre respaldo_remoto_h1
simlab_013 sin_red_guard spapi_controls spapi_mfa v070_security v100_persistencia v100_respaldo_cloud viewer dash7_auth""".split()
LINEA = re.compile(r"^(OK|FAIL|PASS)\s+(.*)$")


def correr(n, env, tmo):
    f = os.path.join(ROOT, "tests", n + "_test.py")
    if not os.path.exists(f): return {"suite": n, "estado": "NO_EXISTE", "rc": None, "seg": 0, "checks": [], "resumen": ""}
    t0 = time.time()
    try: p = subprocess.run([sys.executable, f], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=tmo); rc, out = p.returncode, p.stdout + "\n" + p.stderr
    except subprocess.TimeoutExpired as e: rc, out = -9, (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
    chk = [(m.group(1), m.group(2)[:200]) for m in (LINEA.match(l.strip()) for l in out.splitlines()) if m]
    res = [l.strip() for l in out.splitlines() if re.search(r"\d+/\d+|^OK$|^Ran \d+ tests?", l.strip())][-1:] 
    return {"suite": n, "estado": "PASS" if rc == 0 else ("TIMEOUT" if rc == -9 else "FAIL"), "rc": rc, "seg": round(time.time() - t0, 1), "checks": chk, "resumen": res[0][:120] if res else ""}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--salida", required=True); ap.add_argument("--paralelo", type=int, default=4); ap.add_argument("--timeout", type=int, default=900); a = ap.parse_args()
    os.makedirs(a.salida, exist_ok=True)
    env = dict(os.environ, PYTHONUTF8="1", CI="1", PYTHONPATH=os.path.join(ROOT, "tests", "_sin_red"))
    for k in [k for k in env if k.startswith(("AMAZON_PRO", "KEEPA", "OPENAI", "ANTHROPIC", "H10"))]: del env[k]
    chrome = env.get("CHROME_BIN", ""); cv = ""
    try: cv = subprocess.run([chrome, "--version"], capture_output=True, text=True, timeout=20).stdout.strip() if chrome else ""
    except Exception: pass
    amb = {"python": platform.python_version(), "so": platform.platform(), "playwright": md.version("playwright") if "playwright" in {d.metadata["Name"].lower() for d in md.distributions()} else "no instalado",
           "cryptography": md.version("cryptography"), "chrome": cv or "no indicado (CHROME_BIN)"}
    with cf.ThreadPoolExecutor(a.paralelo) as ex: rs = list(ex.map(lambda n: correr(n, env, a.timeout), SUITES))
    json.dump({"entorno": amb, "suites": rs}, open(os.path.join(a.salida, "matriz_e2e021.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    L = ["# Matriz PASS/FAIL por suite (AHT-PRO-021)", "", "Entorno: " + ", ".join("%s=%s" % kv for kv in amb.items()), "", "| Suite | Estado | Comprobaciones OK/FAIL | Resumen | s |", "|---|---|---|---|---|"]
    for r in rs: L.append("| %s | **%s** | %d / %d | %s | %s |" % (r["suite"], r["estado"], sum(1 for c in r["checks"] if c[0] in ("OK", "PASS")), sum(1 for c in r["checks"] if c[0] == "FAIL"), r["resumen"], r["seg"]))
    L += ["", "Total: %d suites, %d PASS, %d FAIL/otro." % (len(rs), sum(r["estado"] == "PASS" for r in rs), sum(r["estado"] != "PASS" for r in rs))]
    open(os.path.join(a.salida, "matriz_e2e021.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    with open(os.path.join(a.salida, "comprobaciones_e2e021.txt"), "w", encoding="utf-8") as f:
        for r in rs:
            f.write("## %s [%s]\n" % (r["suite"], r["estado"])); [f.write("%s %s\n" % c) for c in r["checks"]]
    print("\n".join(L[-1:])); return 0 if all(r["estado"] == "PASS" for r in rs) else 1


if __name__ == "__main__": sys.exit(main())
