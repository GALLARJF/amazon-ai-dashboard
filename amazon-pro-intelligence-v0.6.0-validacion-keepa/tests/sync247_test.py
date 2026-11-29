"""Sincronización 24/7 SIMULADA: idempotencia, reintentos, disyuntor, PARAR, frescura, sin secretos ni red."""
import os, socket, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXT = []; _c = socket.socket.connect
def _nn(self, a, *x, **k): EXT.append(a); raise AssertionError("RED PROHIBIDA")
socket.socket.connect = _nn
from backend import sync247 as S
R = []
def check(n, c, e=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ((" → " + str(e)) if (e and not c) else ""))
s = S.Sync247(S.SimProveedor()); r = s.ciclo()
check("ciclo OK en las 5 operaciones, 9 filas por operación", all(x["resultado"] == "OK" for x in r["resultados"]) and all(v["filas"] == 9 for v in s.estado.values()), r)
f1 = {o: v["filas"] for o, v in s.estado.items()}; [v.__setitem__("cursor", 0) for v in s.estado.values()]; s.ciclo()
check("idempotente: repetir desde el cursor 0 no duplica filas", {o: v["filas"] for o, v in s.estado.items()} == f1)
esp = []; p = S.SimProveedor({"spapi.orders": 2}); s2 = S.Sync247(p, espera_base=1.0, dormir=esp.append); r2 = s2.ciclo()
check("429 transitorio: reintenta con espera exponencial (1 s, 2 s) y termina OK", r2["resultados"][0]["resultado"] == "OK" and esp == [1.0, 2.0], esp)
s3 = S.Sync247(S.SimProveedor({"ads.profiles": 99}), max_reintentos=1, umbral_disyuntor=2)
s3.ciclo(); s3.ciclo(); r3 = s3.ciclo()
check("disyuntor: tras 2 ciclos fallidos la operación queda abierta y no se llama más", s3.estado["ads.profiles"]["abierto"] and [x for x in r3["resultados"] if x["op"] == "ads.profiles"][0]["resultado"] == "DISYUNTOR_ABIERTO" and all(x["resultado"] == "OK" for x in r3["resultados"] if x["op"] != "ads.profiles"))
n = len(s.p.llamadas); s.parar(); r4 = s.ciclo()
check("PARAR: el ciclo se omite y no hay llamadas", r4["omitido"] and len(s.p.llamadas) == n)
s.reanudar(); check("REANUDAR: vuelve a ciclar", not s.ciclo()["omitido"])
t = [1000.0]; s5 = S.Sync247(S.SimProveedor(), reloj=lambda: t[0]); check("frescura inicial SIN DATOS", set(s5.frescura().values()) == {"SIN DATOS"}); s5.ciclo()
check("frescura al día", set(s5.frescura().values()) == {"SIMULADO · AL DÍA"}); t[0] += 7200; check("frescura obsoleta a las 2 h", set(s5.frescura().values()) == {"SIMULADO · OBSOLETO"})
check("datos rotulados SIMULADO, sin red ni credenciales en el log", not EXT and "SIMULADO" in str(s.p("spapi.orders", 0)) and "token" not in str(s.log).lower() and "secret" not in str(s.log).lower())
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
