"""AHT-PRO-020 · Ingesta y sincronización PREPARADA (SOLO MOCK sintético; sin red, sin credenciales, sin PII).

Interfaz de fuente versionada (`INTERFAZ = "1"`): una fuente entrega PÁGINAS {lote, siguiente, eventos, registros, snapshots}; la plataforma las aplica de forma atómica junto con el cursor.
No se inventa el contrato real de Sergio (se usa `crm_v1` provisional) ni requisitos de SP-API (el «adaptador Amazon inventario/FBA» es un MOCK; la puerta real queda cerrada).

Garantías:
  · DESHABILITADA por defecto: hace falta (a) bandera explícita del proceso (`permitida=True`, derivada de AMAZON_PRO_INGESTA_MOCK=1 en la herramienta), (b) fuente registrada y AUTORIZADA para esa cuenta
    por un responsable (`inv_source.enabled`), (c) la fuente declara la misma cuenta. Nada de esto se activa solo. Lectura y escritura están separadas: el servidor HTTP solo LEE.
  · Una página se aplica en UNA transacción junto con el cursor: si algo falla antes del COMMIT no queda nada a medias y el reintento no duplica (lote idempotente por `batch_id` + dedupe por clave estable).
  · Dedupe estable por fuente|entidad|transacción|línea|cuenta (+ versión para registros). Mismo contenido ⇒ duplicado; otro contenido ⇒ conflicto (no se pisa).
  · Fuera de orden: una devolución/anulación cuyo original aún no llegó va a la cola («fuera_de_orden») y se reprocesa sola cuando llega. Stock negativo, canales o identidades no autorizados ⇒ cola de conflictos (revisión humana)."""
import calendar, json, re, time
from backend import persist020 as P, crm019 as K, canales018 as C, inventario019 as I

INTERFAZ = "1"
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
FRESCURA_UMBRAL_H = 24.0
MAX_PAGINA = 1000                  # elementos por página (límite de payload)
MAX_ELEMENTO_BYTES = 4096          # tamaño máximo de un evento/registro serializado
NO_CONECTADAS = (("crm-real", "CRM real (Sergio)", "contrato real pendiente de confirmar; solo existe crm_v1 provisional"),
                 ("spapi-inventario-fba", "Amazon SP-API inventario/FBA", "NO implementado: sin llamadas externas en esta fase"))


class FuenteMock:
    """Fuente sintética paginada. `items` = lista de páginas-elementos {'evento'|'registro'|'v1'|'snapshot': ...}. El cursor es el desplazamiento (cadena)."""
    def __init__(self, nombre, tipo, cuenta, items, pagina=50):
        if not (isinstance(nombre, str) and _ID.fullmatch(nombre)): raise ValueError("nombre de fuente no válido")
        self.nombre, self.tipo, self.cuenta, self.items, self.pagina, self.interfaz = nombre, tipo, cuenta, list(items), pagina, INTERFAZ

    def leer(self, cursor):
        n = int(cursor or 0); trozo = self.items[n:n + self.pagina]; sig = n + len(trozo)
        pg = {"lote": "%s:%d-%d" % (self.nombre, n, sig), "siguiente": str(sig), "eventos": [], "registros": [], "v1": [], "snapshots": [], "fin": sig >= len(self.items)}
        for it in trozo:
            for k, dest in (("evento", "eventos"), ("registro", "registros"), ("v1", "v1"), ("snapshot", "snapshots")):
                if k in it: pg[dest].append(it[k])
        return pg


def crm_fuente(cuenta, registros, nombre="crm-mock", pagina=50): return FuenteMock(nombre, "crm", cuenta, [{"registro": r} for r in registros], pagina)
def amazon_inv_fuente(cuenta, eventos=(), snapshots=(), v1=(), nombre="amazon-inv-mock", pagina=50):
    return FuenteMock(nombre, "amazon_inventario", cuenta, [{"evento": e} for e in eventos] + [{"snapshot": s} for s in snapshots] + [{"v1": r} for r in v1], pagina)


class Ingestor:
    def __init__(self, ldb, permitida=False, fallo=None):
        self.ldb = ldb; self.permitida = permitida is True; self._fallo = fallo        # `fallo(n)`: gancho de pruebas para simular una caída en mitad de la página

    # ---- alta / autorización explícita --------------------------------------------------------------------
    def registrar_fuente(self, account, source, kind, canales, by):
        if not (_ID.fullmatch(str(account)) and _ID.fullmatch(str(source)) and kind in ("crm", "amazon_inventario", "almacen") and _ID.fullmatch(str(by)) and isinstance(canales, (list, tuple))): raise ValueError("fuente no válida")
        cx = self.ldb.cx(); cx.execute("BEGIN IMMEDIATE")
        try:
            cx.execute("INSERT OR IGNORE INTO inv_source(account,source,kind,enabled,channels,authorized_by,authorized_at) VALUES(?,?,?,0,?,?,?)", (account, source, kind, P.canon(sorted(canales)), by, None)); cx.execute("COMMIT")
        except BaseException:
            try: cx.execute("ROLLBACK")
            except Exception: pass
            raise

    def autorizar(self, account, source, by, habilitar=True):
        if not _ID.fullmatch(str(by)): raise ValueError("responsable no válido")
        cx = self.ldb.cx(); cx.execute("BEGIN IMMEDIATE")
        try:
            n = cx.execute("UPDATE inv_source SET enabled=?, authorized_by=?, authorized_at=? WHERE account=? AND source=?", (1 if habilitar else 0, by, P._now(), account, source)).rowcount; cx.execute("COMMIT"); return n == 1
        except BaseException:
            try: cx.execute("ROLLBACK")
            except Exception: pass
            raise

    # ---- libro de ventas/CRM persistido ------------------------------------------------------------------------
    @staticmethod
    def libro(cx, account):
        """CRMMock reconstruido por REPLAY de los registros persistidos (mismo estado tras un reinicio)."""
        crm = K.CRMMock(habilitado=True)
        for r in cx.execute("SELECT payload FROM ing_registro WHERE account=? ORDER BY seq", (account,)):
            w = json.loads(r["payload"]); (crm.ingerir(w["r"]) if w["fmt"] == "crm_v1" else crm.libro.ingerir(w["r"]))
        return crm

    def libro_cuenta(self, account): return self.libro(self.ldb.cx(), account)

    def _registro(self, cx, account, source, canales, crm, r, fmt, resumen):
        if not isinstance(r, dict): resumen["rechazados"] += 1; return
        cta = r.get("cuenta") if fmt == "crm_v1" else r.get("account"); ch = r.get("origen_comercial") if fmt == "crm_v1" else r.get("channel")
        ent = r.get("legal_entity"); txn = r.get("pedido_id") if fmt == "crm_v1" else r.get("source_transaction_id"); lin = r.get("linea_id") if fmt == "crm_v1" else r.get("source_line_id"); ver = r.get("version")
        if not all(isinstance(v, str) and _ID.fullmatch(v) for v in (ent, txn, lin)) or not isinstance(ver, int) or isinstance(ver, bool):
            P.LedgerDB._conflicto(cx, account, source, "rechazo_validacion", "registro?", "identificadores del registro no válidos", None); resumen["rechazados"] += 1; return
        ref = "%s|%s|%s|%d" % (ent, txn, lin, ver)
        if cta != account: P.LedgerDB._conflicto(cx, account, source, "identidad_no_autorizada", ref, "el registro pertenece a otra cuenta: no se ingiere", None); resumen["rechazados"] += 1; return
        if canales and ch not in canales: P.LedgerDB._conflicto(cx, account, source, "canal_no_autorizado", ref, "canal «%s» no autorizado para esta fuente" % str(ch)[:40], None); resumen["rechazados"] += 1; return
        pay = P.canon({"fmt": fmt, "r": r}); psha = P._sha(pay)
        cur = cx.execute("SELECT payload_sha FROM ing_registro WHERE account=? AND source=? AND entity=? AND txn=? AND line=? AND version=?", (account, source, ent, txn, lin, ver)).fetchone()
        if cur is not None:
            if cur["payload_sha"] == psha: resumen["duplicados"] += 1; return
            P.LedgerDB._conflicto(cx, account, source, "conflicto_idempotencia", ref, "misma versión con otro contenido: NO se pisa", r); resumen["conflictos"] += 1; return
        res = crm.ingerir(r) if fmt == "crm_v1" else crm.libro.ingerir(r)
        if res in ("nuevo", "actualizado"):
            cx.execute("INSERT INTO ing_registro(account,source,entity,txn,line,version,payload,payload_sha,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (account, source, ent, txn, lin, ver, pay, psha, P._now())); resumen["nuevos"] += 1
        elif res == "duplicado": resumen["duplicados"] += 1
        elif res == "obsoleto": resumen["obsoletos"] += 1
        elif res == "conflicto": P.LedgerDB._conflicto(cx, account, source, "conflicto_idempotencia", ref, "el libro rechaza el registro por conflicto", r); resumen["conflictos"] += 1
        elif res == "sin_asignar": resumen["rechazados"] += 1
        else:
            motivo = (crm.rechazos[-1] if fmt == "crm_v1" and crm.rechazos else "rechazado")
            if "no existe" in str(motivo):                                                  # el original aún no llegó: se reintenta solo
                P.LedgerDB._conflicto(cx, account, source, "fuera_de_orden", ref, "a la espera del documento original: " + str(motivo)[:120], {"fmt": fmt, "r": r}); resumen["fuera_de_orden"] += 1
            else: P.LedgerDB._conflicto(cx, account, source, "rechazo_validacion", ref, str(motivo)[:200], None); resumen["rechazados"] += 1

    def _reprocesar_fuera_de_orden(self, cx, account, source, canales, crm, resumen):
        for c in cx.execute("SELECT id, ref, payload FROM inv_conflict WHERE account=? AND source=? AND kind='fuera_de_orden' AND state='abierto' ORDER BY id", (account, source)).fetchall():
            w = json.loads(c["payload"]); r = w["r"]; res = crm.ingerir(r) if w["fmt"] == "crm_v1" else crm.libro.ingerir(r)
            if res in ("nuevo", "actualizado"):
                ent, txn, lin, ver = c["ref"].split("|"); pay = P.canon(w)
                cx.execute("INSERT OR IGNORE INTO ing_registro(account,source,entity,txn,line,version,payload,payload_sha,created_at) VALUES(?,?,?,?,?,?,?,?,?)", (account, source, ent, txn, lin, int(ver), pay, P._sha(pay), P._now()))
                cx.execute("UPDATE inv_conflict SET state='resuelto', resolved_by='sistema', resolved_at=?, resolution='original recibido: reprocesado' WHERE id=?", (P._now(), c["id"])); resumen["reprocesados"] += 1

    # ---- página ----------------------------------------------------------------------------------------------
    def ingerir_pagina(self, account, fuente):
        """Aplica UNA página de la fuente, con su cursor, en una sola transacción. Devuelve el resumen (reentrega=True si el lote ya estaba aplicado)."""
        if not self.permitida: raise PermissionError("ingesta mock deshabilitada (fail-closed)")
        if not _ID.fullmatch(str(account)) or fuente.interfaz != INTERFAZ: raise PermissionError("cuenta o versión de interfaz no válidas")
        cx = self.ldb.cx(); src = cx.execute("SELECT * FROM inv_source WHERE account=? AND source=?", (account, fuente.nombre)).fetchone()
        if src is None or not src["enabled"] or src["kind"] != fuente.tipo: raise PermissionError("fuente no autorizada para esta cuenta")
        if fuente.cuenta != account: raise PermissionError("la fuente declara otra cuenta")
        canales = json.loads(src["channels"]); cur = self.ldb.cursor(account, fuente.nombre); pg = fuente.leer(cur["cursor"] if cur else "0")
        todos = pg["eventos"] + pg["registros"] + pg["v1"] + pg["snapshots"]
        if len(todos) > MAX_PAGINA: raise ValueError("página demasiado grande (límite %d elementos)" % MAX_PAGINA)
        for x in todos:
            if len(json.dumps(x, default=str)) > MAX_ELEMENTO_BYTES: raise ValueError("elemento demasiado grande (límite %d bytes)" % MAX_ELEMENTO_BYTES)
        resumen = {"lote": pg["lote"], "eventos_nuevos": 0, "eventos_duplicados": 0, "eventos_rechazados": 0, "eventos_conflicto": 0, "nuevos": 0, "duplicados": 0, "conflictos": 0, "rechazados": 0, "obsoletos": 0,
                   "fuera_de_orden": 0, "reprocesados": 0, "discrepancias": 0, "snapshots": 0, "reentrega": False}
        cx.execute("BEGIN IMMEDIATE")
        try:
            b = cx.execute("SELECT summary FROM inv_batch WHERE account=? AND source=? AND batch_id=?", (account, fuente.nombre, pg["lote"])).fetchone()
            if b is not None: cx.execute("COMMIT"); r = json.loads(b["summary"]); r["reentrega"] = True; return r      # doble entrega: no-op
            n = 0
            for e in pg["eventos"]:
                n += 1
                if self._fallo: self._fallo(n)
                if not isinstance(e, dict): resumen["eventos_rechazados"] += 1; continue
                if e.get("account") != account: P.LedgerDB._conflicto(cx, account, fuente.nombre, "identidad_no_autorizada", str(e.get("event_id"))[:64], "evento de otra cuenta: no se ingiere", None); resumen["eventos_rechazados"] += 1; continue
                if canales and e.get("channel") is not None and e["channel"] not in canales:
                    P.LedgerDB._conflicto(cx, account, fuente.nombre, "canal_no_autorizado", str(e.get("event_id"))[:64], "canal no autorizado para esta fuente", None); resumen["eventos_rechazados"] += 1; continue
                r = self.ldb.append_tx(cx, e, source=fuente.nombre, entity="AHT-SL", txn=str(e.get("event_id")), line="1")
                resumen[{"nuevo": "eventos_nuevos", "duplicado": "eventos_duplicados", "rechazado": "eventos_rechazados", "conflicto": "eventos_conflicto"}[r]] += 1
            crm = self.libro(cx, account)
            for r in pg["registros"]: n += 1; (self._fallo(n) if self._fallo else None); self._registro(cx, account, fuente.nombre, canales, crm, r, "crm_v1", resumen)
            for r in pg["v1"]: n += 1; (self._fallo(n) if self._fallo else None); self._registro(cx, account, fuente.nombre, canales, crm, r, "v1", resumen)
            self._reprocesar_fuera_de_orden(cx, account, fuente.nombre, canales, crm, resumen)
            for s in pg["snapshots"]:
                if isinstance(s, dict) and set(s) == {"item", "location", "qty", "ts"} and all(isinstance(s[k], str) and _ID.fullmatch(s[k]) for k in ("item", "location")) and isinstance(s["qty"], int) and not isinstance(s["qty"], bool) and s["qty"] >= 0 and isinstance(s["ts"], str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?", s["ts"]):
                    cx.execute("INSERT OR IGNORE INTO inv_snapshot VALUES(?,?,?,?,?,?)", (account, fuente.nombre, s["item"], s["location"], s["qty"], s["ts"])); resumen["snapshots"] += 1
                else: resumen["eventos_rechazados"] += 1
            resumen["discrepancias"] = self._discrepancias(cx, account, fuente.nombre)
            cx.execute("INSERT INTO inv_cursor VALUES(?,?,?,?,?) ON CONFLICT(account, source) DO UPDATE SET cursor=excluded.cursor, batch_id=excluded.batch_id, updated_at=excluded.updated_at", (account, fuente.nombre, pg["siguiente"], pg["lote"], P._now()))
            cx.execute("INSERT INTO inv_batch VALUES(?,?,?,?,?)", (account, fuente.nombre, pg["lote"], P.canon(resumen), P._now())); cx.execute("COMMIT")
            return resumen
        except BaseException:
            try: cx.execute("ROLLBACK")
            except Exception: pass
            raise

    def ingerir_todo(self, account, fuente, max_paginas=1000):
        res = []
        for _ in range(max_paginas):
            r = self.ingerir_pagina(account, fuente); res.append(r)
            cur = self.ldb.cursor(account, fuente.nombre)
            if int(cur["cursor"]) >= len(fuente.items): break
        return res

    # ---- discrepancias de stock (fuente declarada vs ledger) --------------------------------------------------------
    def _discrepancias(self, cx, account, source):
        L = P.LedgerDB._cargar(cx, account); n = 0
        for s in cx.execute("SELECT item, location, qty, ts FROM inv_snapshot WHERE account=? AND source=? ORDER BY ts", (account, source)).fetchall():
            sd = L.saldo(s["ts"], [account], item=s["item"], ubicacion=s["location"])
            propio = sum(f["fisico"] - f["en_transito"] for f in sd["detalle"])
            if not sd["detalle"] or propio != s["qty"]:
                ref = "%s|%s|%s" % (s["item"], s["location"], s["ts"])
                cur = cx.execute("INSERT OR IGNORE INTO inv_conflict(account,source,kind,ref,detail,payload,created_at) VALUES(?,?,'discrepancia_stock',?,?,'',?)",
                                 (account, source, ref, "la fuente declara %d y el ledger tiene %s (diferencia %s)" % (s["qty"], "sin datos" if not sd["detalle"] else propio, "n/d" if not sd["detalle"] else s["qty"] - propio), P._now()))
                n += cur.rowcount
        return n

    # ---- conciliación y estado ---------------------------------------------------------------------------------
    def conciliar(self, account, corte):
        """Ventas (libro deduplicado, todos los canales) ↔ expediciones del ledger por SKU y canal, más vínculo por cadena documental (pedido/albarán/factura/cobro ↔ expedición con `ref` = pedido).
        Solo LISTA diferencias; no corrige. Sin vínculo (`ref`) en las expediciones ⇒ «sin_vinculo», no se inventa."""
        crm = self.libro_cuenta(account); vig = crm.libro.vigentes(); L = self.ldb.ledger(account)
        exp, dev, ven, pend = {}, {}, {}, {}
        for i in L.orden:
            x = L.ev[i]
            if I._ts(x["ts"]) > I._ts(corte): continue
            k = (x["item"], x.get("channel", "sin_canal"))
            if x["kind"] == "shipment": exp[k] = exp.get(k, 0) + x["qty"]
            elif x["kind"] == "return_pending": dev[k] = dev.get(k, 0) + x["qty"]                 # devolución RECIBIDA del cliente (cuarentena): neta de la venta
        for x in vig:
            if x["date"] <= corte[:10] and x["units"] > 0:
                k = (x["sku"], x["channel"]); ven[k] = ven.get(k, 0) + x["units"]
                if x["kind"] == "order": pend[k] = pend.get(k, 0) + x["units"]                      # solo pedido: aún sin albarán/factura
        por_canal = []
        for k in sorted(set(exp) | set(ven)):
            dn = ven.get(k, 0) - (exp.get(k, 0) - dev.get(k, 0))
            if dn != 0: por_canal.append({"sku": k[0], "channel": k[1], "vendidas": ven.get(k, 0), "expedidas": exp.get(k, 0), "devueltas_recibidas": dev.get(k, 0), "diferencia": dn,
                                           "motivo": "pedido pendiente de expedición" if pend.get(k, 0) == dn else "revisar"})
        exp_ref = {}
        for i in L.orden:
            x = L.ev[i]
            if x["kind"] == "shipment" and x.get("ref") and x["ref"] != "reserva" and I._ts(x["ts"]) <= I._ts(corte): k = (x["ref"], x["item"]); exp_ref[k] = exp_ref.get(k, 0) + x["qty"]
        cadenas = []
        for x in sorted(vig, key=lambda r: (r["source_transaction_id"], r["source_line_id"])):
            if x["date"] > corte[:10] or x["units"] <= 0: continue
            e = exp_ref.get((x["source_transaction_id"], x["sku"]))
            if e is None: cadenas.append({"pedido": x["source_transaction_id"], "sku": x["sku"], "canal": x["channel"], "vendidas": x["units"], "expedidas": None, "estado": "sin_vinculo"})
            elif e != x["units"]: cadenas.append({"pedido": x["source_transaction_id"], "sku": x["sku"], "canal": x["channel"], "vendidas": x["units"], "expedidas": e, "estado": "discrepancia"})
        cobros = {k: v for k, v in crm.libro.cobrado_cents().items()}
        return {"corte": corte, "por_sku_canal": por_canal, "por_cadena": cadenas, "cobrado_cents_por_cadena": {str(k): v for k, v in sorted(cobros.items(), key=lambda kv: str(kv[0]))}, "solo_lista": True}

    def estado_fuentes(self, account, ahora=None):
        """Estado y frescura por fuente (y las NO conectadas, explícitas). `ahora` en epoch para pruebas."""
        ahora = ahora if ahora is not None else time.time(); out = []
        for f in self.ldb.fuentes(account):
            c = self.ldb.cursor(account, f["source"]); est = "deshabilitada" if not f["enabled"] else ("sin_datos" if c is None else None); horas = None
            if c is not None:
                horas = max(0.0, (ahora - calendar.timegm(time.strptime(c["updated_at"], "%Y-%m-%dT%H:%M:%SZ"))) / 3600.0)
                est = est or ("al_dia" if horas <= FRESCURA_UMBRAL_H else "desfasada")
            out.append({"source": f["source"], "kind": f["kind"], "estado": est, "simulacion": True, "frescura_horas": None if horas is None else round(horas, 2), "cursor": None if c is None else c["cursor"],
                        "ultimo_lote": None if c is None else c["batch_id"]})
        ab = len(self.ldb.conflictos(account))
        for k, nom, motivo in NO_CONECTADAS: out.append({"source": k, "kind": "externa", "estado": "no_conectada", "nombre": nom, "motivo": motivo, "simulacion": False, "frescura_horas": None, "cursor": None, "ultimo_lote": None})
        return {"fuentes": out, "conflictos_abiertos": ab, "umbral_frescura_h": FRESCURA_UMBRAL_H}
