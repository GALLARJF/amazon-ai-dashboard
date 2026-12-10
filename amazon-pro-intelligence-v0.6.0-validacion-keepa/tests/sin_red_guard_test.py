"""La guarda de red bloquea destinos externos y permite loopback, en el proceso y en subprocesos. Sin salida a Internet."""
import os, subprocess, sys, socket
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "tests", "_sin_red"))
R = []
def check(n, c, extra=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + (" " + extra if extra and not c else ""))
def run(code): return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)
r = run("import socket;s=socket.socket();s.settimeout(2)\ntry: s.connect(('93.184.216.34',443)); print('CONECTO')\nexcept ConnectionRefusedError as e: print('BLOQUEADO')")
check("destino externo (IPv4 literal) bloqueado", r.stdout.strip() == "BLOQUEADO", r.stdout + r.stderr)
r = run("import socket\ntry: socket.create_connection(('example.com',443),timeout=2); print('CONECTO')\nexcept (socket.gaierror,ConnectionRefusedError): print('BLOQUEADO')")
check("destino externo por nombre bloqueado (sin resolver DNS)", r.stdout.strip() == "BLOQUEADO", r.stdout + r.stderr)
r = run("import urllib.request\ntry: urllib.request.urlopen('https://api.keepa.com/token',timeout=2); print('CONECTO')\nexcept Exception as e: print('BLOQUEADO')")
check("urllib hacia un host de integración bloqueado", r.stdout.strip() == "BLOQUEADO", r.stdout + r.stderr)
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); port = srv.getsockname()[1]
r = run("import socket;s=socket.create_connection(('127.0.0.1',%d),timeout=3);print('LOCAL_OK')" % port)
check("loopback permitido", r.stdout.strip() == "LOCAL_OK", r.stdout + r.stderr)
r = run("import socket,sitecustomize as g;print(g._es_local(('localhost',1)), g._es_local(('::1',1)), g._es_local(('93.184.216.34',1)), g._es_local(('example.com',1)))")
check("localhost y ::1 clasificados como locales; IP y nombre externos no (sin depender de IPv4/IPv6 del SO)", r.stdout.strip() == "True True False False", r.stdout + r.stderr)
srv.close()
print("%d/%d OK" % (sum(R), len(R))); sys.exit(0 if all(R) else 1)
