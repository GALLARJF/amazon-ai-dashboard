"""Orquestador de sincronización 24/7 en modo SIMULADO (solo lectura). Sin red, sin credenciales, sin escrituras en Amazon.
Ciclos idempotentes por cursor, reintentos con espera acotada ante 429/errores transitorios, disyuntor por operación, interruptor PARAR y estado de frescura.
El proveedor de datos es un callable inyectable: aquí SimProveedor (fixtures deterministas rotuladas SIMULADO); en REAL lo sustituirá el Conector de conectores100 solo si hay credenciales + LIVE=1."""
import hashlib, json, time

OPS = ("spapi.orders", "spapi.inventory", "spapi.fees", "ads.profiles", "ads.report_import")
class Transitorio(Exception): pass
class Fatal(Exception): pass

class SimProveedor:
    """Fixtures deterministas. fallos = {op: n} → las n primeras llamadas a esa op lanzan Transitorio (429 simulado)."""
    def __init__(self, fallos=None): self.fallos = dict(fallos or {}); self.llamadas = []
    def __call__(self, op, cursor):
        self.llamadas.append((op, cursor))
        if self.fallos.get(op, 0) > 0: self.fallos[op] -= 1; raise Transitorio("429 simulado")
        n = int(cursor or 0); filas = [{"id": "%s-%03d" % (op, n + i), "valor": (n + i) % 7, "origen": "SIMULADO"} for i in range(1, 4)]
        return {"filas": filas, "cursor": n + 3, "hay_mas": n + 3 < 9}

class Sync247:
    def __init__(self, proveedor, ops=OPS, max_reintentos=3, espera_base=0.0, umbral_disyuntor=3, reloj=time.time, dormir=lambda s: None):
        self.p, self.ops, self.mr, self.eb, self.ud, self.reloj, self.dormir = proveedor, tuple(ops), max_reintentos, espera_base, umbral_disyuntor, reloj, dormir
        self.estado = {o: {"cursor": 0, "filas": 0, "fallos_seguidos": 0, "abierto": False, "ultima_ok": None, "hashes": set()} for o in self.ops}
        self.parado = False; self.log = []
    def parar(self, motivo="PARAR manual"): self.parado = True; self.log.append({"evento": "PARAR", "motivo": motivo})
    def reanudar(self): self.parado = False; self.log.append({"evento": "REANUDAR"})
    def _op(self, op):
        st = self.estado[op]
        if st["abierto"]: return {"op": op, "resultado": "DISYUNTOR_ABIERTO"}
        nuevas = 0
        while True:
            for intento in range(self.mr + 1):
                try: r = self.p(op, st["cursor"]); break
                except Transitorio:
                    if intento == self.mr:
                        st["fallos_seguidos"] += 1
                        if st["fallos_seguidos"] >= self.ud: st["abierto"] = True
                        return {"op": op, "resultado": "FALLO_TRANSITORIO", "nuevas": nuevas}
                    self.dormir(min(self.eb * 2 ** intento, 60))
                except Fatal: st["abierto"] = True; return {"op": op, "resultado": "FATAL"}
            for f in r["filas"]:
                h = hashlib.sha256(json.dumps(f, sort_keys=True).encode()).hexdigest()
                if h not in st["hashes"]: st["hashes"].add(h); st["filas"] += 1; nuevas += 1   # idempotente: la misma fila no cuenta dos veces
            st["cursor"] = r["cursor"]; st["fallos_seguidos"] = 0; st["ultima_ok"] = self.reloj()
            if not r["hay_mas"]: return {"op": op, "resultado": "OK", "nuevas": nuevas}
    def ciclo(self):
        if self.parado: self.log.append({"evento": "CICLO_OMITIDO", "motivo": "PARAR activo"}); return {"omitido": True}
        res = [self._op(o) for o in self.ops]; self.log.append({"evento": "CICLO", "resultados": res}); return {"omitido": False, "resultados": res}
    def frescura(self, max_edad_s=3600):
        now = self.reloj()
        return {o: ("SIN DATOS" if s["ultima_ok"] is None else ("SIMULADO · AL DÍA" if now - s["ultima_ok"] <= max_edad_s else "SIMULADO · OBSOLETO")) for o, s in self.estado.items()}
