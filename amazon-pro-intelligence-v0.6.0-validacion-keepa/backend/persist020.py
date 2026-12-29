"""AHT-PRO-020 · Persistencia del inventario y del catálogo (SQLite, la misma arquitectura que `store.py`/`k4_store.py`: migraciones ADITIVAS, un fichero, sin servicios nuevos).

Principios (no negociables):
  · Migraciones VERSIONADAS, ADITIVAS (solo CREATE ... IF NOT EXISTS), TRANSACCIONALES (BEGIN IMMEDIATE … COMMIT) y con huella SHA-256 registrada (`mig020`). Si una migración aplicada cambia de contenido
    ⇒ se rechaza. Tras aplicarla se comprueba que las tablas PREEXISTENTES no han cambiado (huella de filas antes/después); si difieren ⇒ ROLLBACK. Reversibilidad: copia previa verificada
    (`respaldo100.respaldar`) y restauración comprobada; nunca se elimina ni se altera una columna o un registro original.
  · Ledger DURADERO y de solo añadir (triggers que abortan UPDATE/DELETE), con cadena de hash por cuenta; idempotente de forma persistente (clave estable fuente|entidad|transacción|línea|cuenta y `event_id`).
  · Escrituras atómicas y serializadas (BEGIN IMMEDIATE): un evento que dejaría stock negativo o invalidaría eventos posteriores se rechaza y va a la COLA DE CONFLICTOS (revisión humana); nunca se «arregla».
  · El saldo a fecha de corte se reproduce a partir de los eventos persistidos con la MISMA lógica que PRO-019 (`inventario019.Ledger`), de modo que reinicio y replay no duplican ni pierden movimientos.
  · Dato ausente ≠ 0. Aislamiento por cuenta. Sin PII ni secretos. Sin red. Escritura real NUNCA habilitada por defecto (la ingesta exige bandera + autorización por cuenta/fuente, ver `ingesta020.py`)."""
import hashlib, json, os, re, sqlite3, threading, time
from backend import inventario019 as I

_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_ADITIVA = re.compile(r"^\s*CREATE\s+(UNIQUE\s+)?(TABLE|INDEX|TRIGGER)\s+IF\s+NOT\s+EXISTS\s", re.I)
FIN = "9999-12-31T23:59"

# ------------------------------------------------------------------------------------------------------------ migraciones
_V1 = [
    """CREATE TABLE IF NOT EXISTS inv_event(seq INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, event_id TEXT NOT NULL, dedupe_key TEXT NOT NULL, source TEXT NOT NULL, entity TEXT NOT NULL,
      txn TEXT NOT NULL, line TEXT NOT NULL, kind TEXT NOT NULL, item TEXT NOT NULL, lot TEXT NOT NULL, expiry TEXT NOT NULL DEFAULT '', location TEXT NOT NULL, qty INTEGER NOT NULL, ts TEXT NOT NULL,
      channel TEXT, ref TEXT, to_location TEXT, authorized_by TEXT, reason TEXT, reserve_until TEXT, origin_ref TEXT, estado TEXT NOT NULL DEFAULT 'vigente', payload TEXT NOT NULL, payload_sha TEXT NOT NULL,
      prev_hash TEXT NOT NULL, hash TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(account, event_id), UNIQUE(dedupe_key))""",
    "CREATE INDEX IF NOT EXISTS ix_inv_event_scope ON inv_event(account, item, lot, location, ts)",
    "CREATE TRIGGER IF NOT EXISTS inv_event_no_update BEFORE UPDATE ON inv_event BEGIN SELECT RAISE(ABORT, 'inv_event es de solo añadir'); END",
    "CREATE TRIGGER IF NOT EXISTS inv_event_no_delete BEFORE DELETE ON inv_event BEGIN SELECT RAISE(ABORT, 'inv_event es de solo añadir'); END",
    """CREATE TABLE IF NOT EXISTS inv_conflict(id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, source TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL, detail TEXT NOT NULL,
      payload TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'abierto', created_at TEXT NOT NULL, resolved_by TEXT, resolved_at TEXT, resolution TEXT, UNIQUE(account, source, kind, ref))""",
    "CREATE TABLE IF NOT EXISTS inv_cursor(account TEXT NOT NULL, source TEXT NOT NULL, cursor TEXT NOT NULL, batch_id TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(account, source))",
    """CREATE TABLE IF NOT EXISTS inv_source(account TEXT NOT NULL, source TEXT NOT NULL, kind TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, channels TEXT NOT NULL DEFAULT '[]', authorized_by TEXT,
      authorized_at TEXT, PRIMARY KEY(account, source))""",
    "CREATE TABLE IF NOT EXISTS inv_batch(account TEXT NOT NULL, source TEXT NOT NULL, batch_id TEXT NOT NULL, summary TEXT NOT NULL, applied_at TEXT NOT NULL, PRIMARY KEY(account, source, batch_id))",
]
_V2 = [
    """CREATE TABLE IF NOT EXISTS cat_item(account TEXT NOT NULL, item TEXT NOT NULL, version INTEGER NOT NULL, kind TEXT NOT NULL, params TEXT NOT NULL, created_by TEXT NOT NULL, created_at TEXT NOT NULL,
      PRIMARY KEY(account, item, version))""",
    "CREATE TRIGGER IF NOT EXISTS cat_item_no_update BEFORE UPDATE ON cat_item BEGIN SELECT RAISE(ABORT, 'cat_item es de solo añadir (versiones)'); END",
    "CREATE TRIGGER IF NOT EXISTS cat_item_no_delete BEFORE DELETE ON cat_item BEGIN SELECT RAISE(ABORT, 'cat_item es de solo añadir (versiones)'); END",
    """CREATE TABLE IF NOT EXISTS ing_registro(seq INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, source TEXT NOT NULL, entity TEXT NOT NULL, txn TEXT NOT NULL, line TEXT NOT NULL,
      version INTEGER NOT NULL, payload TEXT NOT NULL, payload_sha TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(account, source, entity, txn, line, version))""",
    "CREATE TRIGGER IF NOT EXISTS ing_registro_no_update BEFORE UPDATE ON ing_registro BEGIN SELECT RAISE(ABORT, 'ing_registro es de solo añadir'); END",
    "CREATE TRIGGER IF NOT EXISTS ing_registro_no_delete BEFORE DELETE ON ing_registro BEGIN SELECT RAISE(ABORT, 'ing_registro es de solo añadir'); END",
    """CREATE TABLE IF NOT EXISTS inv_snapshot(account TEXT NOT NULL, source TEXT NOT NULL, item TEXT NOT NULL, location TEXT NOT NULL, qty INTEGER NOT NULL, ts TEXT NOT NULL,
      PRIMARY KEY(account, source, item, location, ts))""",
]
MIGRACIONES = [(1, "inventario_persistente_base", _V1), (2, "catalogo_versionado_registros_snapshots", _V2)]
_MIG_TABLA = "CREATE TABLE IF NOT EXISTS mig020(version INTEGER PRIMARY KEY, name TEXT NOT NULL, sha256 TEXT NOT NULL, applied_at TEXT NOT NULL)"


def _now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
def canon(o): return json.dumps(o, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
def _sha(s): return hashlib.sha256(s.encode("utf-8")).hexdigest()
def _huella_mig(sqls): return _sha("\n".join(sqls))


class MigracionError(Exception): pass


def abrir(path):
    """Conexión de la capa 020: autocommit explícito (las transacciones se abren a mano), WAL en fichero, espera ante bloqueos y claves foráneas."""
    cx = sqlite3.connect(path, isolation_level=None, timeout=30, check_same_thread=False)
    cx.row_factory = sqlite3.Row; cx.execute("PRAGMA busy_timeout=30000"); cx.execute("PRAGMA foreign_keys=ON")
    if path != ":memory:": cx.execute("PRAGMA journal_mode=WAL")
    return cx


def huella_tablas(cx, excluir=()):
    """SHA-256 de las filas (ordenadas por rowid) de cada tabla de usuario; sirve para demostrar que una migración no alteró datos preexistentes."""
    out = {}
    for (n,) in cx.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall():
        if n in excluir: continue
        h = hashlib.sha256(); filas = 0
        for r in cx.execute('SELECT * FROM "%s" ORDER BY rowid' % n): h.update(canon([x.hex() if isinstance(x, bytes) else x for x in tuple(r)]).encode("utf-8")); filas += 1
        cols = [c[1] for c in cx.execute('PRAGMA table_info("%s")' % n)]
        out[n] = {"filas": filas, "sha256": h.hexdigest(), "columnas": cols}
    return out


def migraciones_pendientes(cx):
    try: hechas = {r["version"]: r["sha256"] for r in cx.execute("SELECT version, sha256 FROM mig020")}
    except sqlite3.OperationalError: hechas = {}
    for v, n, sqls in MIGRACIONES:
        if v in hechas and hechas[v] != _huella_mig(sqls): raise MigracionError("la migración %d (%s) ya aplicada cambió de contenido: no se reaplica" % (v, n))
    return [(v, n, s) for v, n, s in MIGRACIONES if v not in hechas]


def migrar(path, copia_previa_dir=None, hasta=None):
    """Aplica las migraciones pendientes (cada una en su transacción). Con `copia_previa_dir` hace antes una copia verificada (base de la reversión por restauración).
    Devuelve el informe {aplicadas, copia_previa, huella_antes, huella_despues, preexistentes_intactas}."""
    for _, _, sqls in MIGRACIONES:
        for q in sqls:
            if not _ADITIVA.match(q): raise MigracionError("sentencia no aditiva: " + q[:40])
    cx = abrir(path)
    try:
        pend = [m for m in migraciones_pendientes(cx) if hasta is None or m[0] <= hasta]
        informe = {"aplicadas": [], "copia_previa": None, "huella_antes": None, "huella_despues": None, "preexistentes_intactas": True}
        if not pend: return informe
        if copia_previa_dir and os.path.exists(path) and cx.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]:
            from backend import respaldo100 as RB
            informe["copia_previa"] = RB.respaldar(path, copia_previa_dir)
        antes = huella_tablas(cx, excluir={"mig020"}); informe["huella_antes"] = antes
        for v, n, sqls in pend:
            cx.execute("BEGIN IMMEDIATE")
            try:
                cx.execute(_MIG_TABLA)
                for q in sqls: cx.execute(q)
                mid = huella_tablas(cx, excluir={"mig020"})
                for t, h in antes.items():
                    if mid.get(t) != h: raise MigracionError("la migración %d alteró la tabla preexistente «%s»: ROLLBACK" % (v, t))
                cx.execute("INSERT INTO mig020 VALUES(?,?,?,?)", (v, n, _huella_mig(sqls), _now())); cx.execute("COMMIT")
            except BaseException:
                try: cx.execute("ROLLBACK")
                except sqlite3.OperationalError: pass
                raise
            informe["aplicadas"].append({"version": v, "name": n})
        informe["huella_despues"] = huella_tablas(cx, excluir={"mig020"})
        informe["preexistentes_intactas"] = all(informe["huella_despues"].get(t) == h for t, h in antes.items())
        return informe
    finally: cx.close()


# ------------------------------------------------------------------------------------------------------------ ledger duradero
class LedgerDB:
    """Ledger persistente de inventario por cuenta. Una instancia por proceso/hilo es segura: cada operación abre su transacción (BEGIN IMMEDIATE) sobre su propia conexión."""
    def __init__(self, path, solo_lectura=False):
        self.path = path; self.solo_lectura = solo_lectura; self._tl = threading.local()

    def cx(self):
        c = getattr(self._tl, "cx", None)
        if c is None:
            c = self._tl.cx = abrir(self.path)
            if self.solo_lectura: c.execute("PRAGMA query_only=ON")                           # el servidor HTTP solo LEE
        return c

    def cerrar(self):
        c = getattr(self._tl, "cx", None)
        if c is not None: c.close(); self._tl.cx = None

    # ---- carga / saldo ----------------------------------------------------------------------------------------
    @staticmethod
    def _cargar(cx, account, extra=None):
        L = I.Ledger()
        for r in cx.execute("SELECT payload FROM inv_event WHERE account=? AND estado='vigente' ORDER BY seq", (account,)):
            res = L.ingerir(json.loads(r["payload"]))
            if res != "nuevo": raise MigracionError("ledger persistido inconsistente (%s)" % res)
        if extra is not None: L.ingerir(extra)
        return L

    def ledger(self, account): return self._cargar(self.cx(), account)
    def saldo(self, account, corte, item=None, ubicacion=None, lote=None): return self.ledger(account).saldo(corte, [account], item=item, ubicacion=ubicacion, lote=lote)
    def max_seq(self, account):
        r = self.cx().execute("SELECT COALESCE(MAX(seq),0) m FROM inv_event WHERE account=?", (account,)).fetchone(); return r["m"]

    def ultimo(self, account):
        r = self.cx().execute("SELECT seq, ts, created_at FROM inv_event WHERE account=? ORDER BY ts DESC, seq DESC LIMIT 1", (account,)).fetchone()
        return None if r is None else {"seq": r["seq"], "ts": r["ts"], "created_at": r["created_at"]}

    def verificar_cadena(self, account):
        """Recalcula la cadena de hash y la huella de cada payload. Devuelve {ok, eventos, motivo}."""
        prev = "0" * 64; n = 0
        for r in self.cx().execute("SELECT seq, payload, payload_sha, prev_hash, hash FROM inv_event WHERE account=? ORDER BY seq", (account,)):
            n += 1
            if _sha(r["payload"]) != r["payload_sha"]: return {"ok": False, "eventos": n, "motivo": "payload alterado en seq %d" % r["seq"]}
            if r["prev_hash"] != prev or _sha(prev + r["payload_sha"]) != r["hash"]: return {"ok": False, "eventos": n, "motivo": "cadena rota en seq %d" % r["seq"]}
            prev = r["hash"]
        return {"ok": True, "eventos": n, "motivo": None}

    # ---- escritura --------------------------------------------------------------------------------------------
    def append(self, e, source="interno", entity="AHT-SL", txn=None, line="1", origen=None):
        """Un evento en su propia transacción atómica. Devuelve nuevo | duplicado | conflicto | rechazado."""
        cx = self.cx(); cx.execute("BEGIN IMMEDIATE")
        try: r = self.append_tx(cx, e, source, entity, txn, line, origen); cx.execute("COMMIT"); return r
        except BaseException:
            try: cx.execute("ROLLBACK")
            except sqlite3.OperationalError: pass
            raise

    def append_tx(self, cx, e, source="interno", entity="AHT-SL", txn=None, line="1", origen=None):
        """Dentro de una transacción ya abierta (la del lote). SAVEPOINT por evento: un rechazo no deshace el resto del lote."""
        o, err = I.validar(e)
        acct = e.get("account") if isinstance(e, dict) else None
        if err:
            self._conflicto(cx, acct if isinstance(acct, str) and _ID.fullmatch(acct) else "_sin_cuenta", source, "rechazo_validacion", (e.get("event_id") if isinstance(e, dict) and isinstance(e.get("event_id"), str) else "?")[:64], err, e)
            return "rechazado"
        txn = txn or o["event_id"]
        for k, v in (("source", source), ("entity", entity), ("txn", txn), ("line", line)):
            if not isinstance(v, str) or not _ID.fullmatch(v): self._conflicto(cx, o["account"], source if _ID.fullmatch(str(source)) else "?", "rechazo_validacion", o["event_id"], "identificador no válido: " + k, o); return "rechazado"
        dk = "|".join((source, entity, txn, line, o["account"])); pay = canon(o); psha = _sha(pay)
        cur = cx.execute("SELECT payload_sha FROM inv_event WHERE account=? AND (event_id=? OR dedupe_key=?)", (o["account"], o["event_id"], dk)).fetchone()
        if cur is not None:
            if cur["payload_sha"] == psha: return "duplicado"                                     # reintento idempotente persistente
            self._conflicto(cx, o["account"], source, "conflicto_idempotencia", o["event_id"], "mismo evento/clave con otro contenido: NO se pisa", o); return "conflicto"
        cx.execute("SAVEPOINT ev")
        try:
            last = cx.execute("SELECT hash FROM inv_event WHERE account=? ORDER BY seq DESC LIMIT 1", (o["account"],)).fetchone(); prev = last["hash"] if last else "0" * 64
            base = {x["event_id"] for x in self._cargar(cx, o["account"])._replay(FIN)[1]}
            cx.execute("""INSERT INTO inv_event(account,event_id,dedupe_key,source,entity,txn,line,kind,item,lot,expiry,location,qty,ts,channel,ref,to_location,authorized_by,reason,reserve_until,origin_ref,payload,payload_sha,prev_hash,hash,created_at)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (o["account"], o["event_id"], dk, source, entity, txn, line, o["kind"], o["item"], o["lot"], o["expiry"], o["location"], o["qty"], o["ts"], o.get("channel"), o.get("ref"), o.get("to_location"),
                        o.get("authorized_by"), o.get("reason"), o.get("reserve_until"), origen or o.get("origin_ref"), pay, psha, prev, _sha(prev + psha), _now()))
            nuevos = [x for x in self._cargar(cx, o["account"])._replay(FIN)[1] if x["event_id"] not in base]
            if nuevos:                                                                          # dejaría stock negativo o invalidaría eventos posteriores ⇒ no entra
                cx.execute("ROLLBACK TO ev"); cx.execute("RELEASE ev")
                self._conflicto(cx, o["account"], source, "stock_insuficiente", o["event_id"], "el evento deja stock negativo o invalida movimientos: %s" % ", ".join(sorted(x["event_id"] for x in nuevos))[:200], o)
                return "rechazado"
            cx.execute("RELEASE ev"); return "nuevo"
        except BaseException:
            try: cx.execute("ROLLBACK TO ev"); cx.execute("RELEASE ev")
            except sqlite3.OperationalError: pass
            raise

    @staticmethod
    def _conflicto(cx, account, source, kind, ref, detail, payload=None):
        pl = canon(payload) if isinstance(payload, (dict, list)) else ""
        cx.execute("INSERT OR IGNORE INTO inv_conflict(account,source,kind,ref,detail,payload,created_at) VALUES(?,?,?,?,?,?,?)", (account, source, kind, ref, detail[:300], pl[:4000], _now()))

    # ---- cola de conflictos (revisión humana) -------------------------------------------------------------------
    def conflictos(self, account, estado="abierto"):
        return [{"id": r["id"], "source": r["source"], "kind": r["kind"], "ref": r["ref"], "detail": r["detail"], "state": r["state"], "created_at": r["created_at"], "resolved_by": r["resolved_by"], "resolution": r["resolution"]}
                for r in self.cx().execute("SELECT * FROM inv_conflict WHERE account=? AND (?='todos' OR state=?) ORDER BY id", (account, estado, estado))]

    def resolver(self, account, conflicto_id, by, resolucion):
        """Solo MARCA la decisión humana (no modifica el ledger): una corrección real se hace con un ajuste autorizado."""
        if not (isinstance(by, str) and _ID.fullmatch(by) and isinstance(resolucion, str) and resolucion.strip()): raise ValueError("resolución sin responsable o sin motivo")
        cx = self.cx(); cx.execute("BEGIN IMMEDIATE")
        try:
            n = cx.execute("UPDATE inv_conflict SET state='resuelto', resolved_by=?, resolved_at=?, resolution=? WHERE id=? AND account=? AND state='abierto'", (by, _now(), resolucion[:300], conflicto_id, account)).rowcount
            cx.execute("COMMIT"); return n == 1
        except BaseException:
            try: cx.execute("ROLLBACK")
            except sqlite3.OperationalError: pass
            raise

    # ---- catálogo dinámico versionado ----------------------------------------------------------------------------
    PARAMS = {"nombre", "fabricacion_dias", "control_dias", "transporte_dias", "compra_dias", "bom", "moq", "multiplo", "seguridad_dias", "estacionalidad", "calendario", "vida_util_dias"}

    def alta_item(self, account, item, kind, params, by):
        """Nueva VERSIÓN de un artículo del catálogo (terminado | materia_prima). Los parámetros se validan; lo desconocido no se inventa."""
        if not (_ID.fullmatch(str(account)) and _ID.fullmatch(str(item)) and kind in ("terminado", "materia_prima") and _ID.fullmatch(str(by)) and isinstance(params, dict)): raise ValueError("artículo no válido")
        if set(params) - self.PARAMS: raise ValueError("parámetros no permitidos: %s" % sorted(set(params) - self.PARAMS))
        for k in ("fabricacion_dias", "control_dias", "transporte_dias", "compra_dias", "moq", "multiplo", "seguridad_dias", "vida_util_dias"):
            if k in params and (not isinstance(params[k], int) or isinstance(params[k], bool) or params[k] < 0 or params[k] > 3650): raise ValueError("«%s» no válido" % k)
        if "bom" in params:
            b = params["bom"]
            if kind != "terminado" or not isinstance(b, dict) or not isinstance(b.get("items"), list) or not b.get("version"): raise ValueError("BOM no válida (solo terminados, con versión e ítems)")
            for m in b["items"]:
                if not (isinstance(m, dict) and _ID.fullmatch(str(m.get("mat"))) and isinstance(m.get("por_unidad"), (int, float)) and m["por_unidad"] > 0): raise ValueError("línea de BOM no válida")
        if "estacionalidad" in params:
            es = params["estacionalidad"]
            if not (isinstance(es, dict) and es and all(re.fullmatch(r"(0[1-9]|1[0-2])", k) and isinstance(v, (int, float)) and 0 < v <= 10 for k, v in es.items())): raise ValueError("estacionalidad no válida (mes «01»..«12» → factor)")
        if "calendario" in params:
            ca = params["calendario"]
            if not (isinstance(ca, dict) and isinstance(ca.get("dias_habiles"), list) and ca["dias_habiles"] and all(isinstance(d, int) and 0 <= d <= 6 for d in ca["dias_habiles"])
                    and all(isinstance(f, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", f) for f in ca.get("festivos", []))): raise ValueError("calendario no válido (dias_habiles 0=lunes…6, festivos ISO)")
        cx = self.cx(); cx.execute("BEGIN IMMEDIATE")
        try:
            v = cx.execute("SELECT COALESCE(MAX(version),0)+1 v FROM cat_item WHERE account=? AND item=?", (account, item)).fetchone()["v"]
            cx.execute("INSERT INTO cat_item VALUES(?,?,?,?,?,?,?)", (account, item, v, kind, canon(params), by, _now())); cx.execute("COMMIT"); return v
        except BaseException:
            try: cx.execute("ROLLBACK")
            except sqlite3.OperationalError: pass
            raise

    def catalogo_cfg(self, account):
        """Catálogo en el formato de `planificar` (última versión de cada artículo). Los artículos sin parámetros de plazo quedan «no determinables» en el plan (no se inventan)."""
        skus, mats = {}, {}
        ult = {}
        for r in self.cx().execute("SELECT item, version, kind, params FROM cat_item WHERE account=? ORDER BY item, version", (account,)): ult[r["item"]] = r
        for it, r in sorted(ult.items()):
            p = json.loads(r["params"])
            if r["kind"] == "terminado": skus[it] = dict({k: v for k, v in p.items() if k != "nombre"}, version_catalogo=r["version"])
            else: mats[it] = dict({k: v for k, v in p.items() if k != "nombre"}, version_catalogo=r["version"])
        return {"skus": skus, "materiales": mats}

    def fuentes(self, account):
        return [{"source": r["source"], "kind": r["kind"], "enabled": bool(r["enabled"]), "channels": json.loads(r["channels"]), "authorized_by": r["authorized_by"]}
                for r in self.cx().execute("SELECT * FROM inv_source WHERE account=? ORDER BY source", (account,))]

    def cursor(self, account, source):
        r = self.cx().execute("SELECT cursor, batch_id, updated_at FROM inv_cursor WHERE account=? AND source=?", (account, source)).fetchone()
        return None if r is None else {"cursor": r["cursor"], "batch_id": r["batch_id"], "updated_at": r["updated_at"]}
