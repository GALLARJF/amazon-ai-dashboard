"""AHT-PRO-019 · Inventario transversal + planificación de suministro (SOLO MOCK sintético, sin red, sin credenciales, sin datos reales).

Principios (no negociables):
  · Un único libro de eventos auditable (ledger) por artículo (SKU o materia prima) / lote / caducidad / ubicación. El saldo se CALCULA reproduciendo eventos hasta la fecha de corte
    (balance a fecha, nunca suma de saldos diarios). Un evento imposible (stock insuficiente) se RECHAZA y queda en `rechazos`; no se «arregla» en silencio.
  · Identidad física: físico = disponible + reservado + no disponible + en tránsito. Se verifica en tests y en cada saldo.
  · Transferencias (almacén↔FBA, tránsito) NO son ventas y no duplican existencias: mueven unidades entre ubicaciones.
  · Devoluciones: entran como «cuarentena» (no disponible) y solo pasan a disponible tras validación; una rechazada sale del físico.
  · Ajustes: solo con autorizador y motivo. Sin ellos se rechazan.
  · Desconocido ≠ cero: un artículo sin eventos es «desconocido» (None), nunca 0. Datos insuficientes de demanda ⇒ «no determinable».
  · Planificación: punto de pedido = demanda diaria × plazo total + stock de seguridad; fecha de agotamiento; última fecha de compra/fabricación. SOLO alertas y recomendaciones
    explicables; `accion_automatica` es siempre False (no se crean pedidos). Sin SKU ni plazos cableados: todo viene de los datos (catálogo dinámico).
  · Sin PII: los eventos son de existencias; una cuenta (`account`) delimita el acceso (deny-by-default)."""
import datetime as _dt, json, re
from backend import canales018 as _C

SCHEMA_VERSION = "1"
KINDS = ("receipt", "shipment", "reserve", "release", "return_pending", "return_validate", "return_reject", "transfer_out", "transfer_in", "adjustment", "consumption")      # consumption (PRO-020): consumo de materia prima en fabricación
TRANSITO = "TRANSITO"
_ID = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_TS = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$")
_CAMPOS = {"schema_version", "event_id", "kind", "item", "lot", "expiry", "location", "qty", "ts", "account", "channel", "ref", "to_location", "authorized_by", "reason", "reserve_until", "origin_ref"}   # reserve_until / origin_ref: PRO-020 (reserva con vencimiento; referencia de origen, p. ej. orden de fabricación)
_OBLIG = {"schema_version", "event_id", "kind", "item", "lot", "location", "qty", "ts", "account"}
PROHIBIDOS_PII = re.compile(r"(mail|phone|tel|name|nombre|address|direcc|dni|nif|nie|iban|card|tarjeta|passport|customer|cliente|buyer)", re.I)


def tipo_ubicacion(loc):
    """Tipo derivado del prefijo de la ubicación: almacén propio, FBA (Amazon) o tránsito."""
    if loc == TRANSITO: return "transito"
    if loc.startswith("FBA-"): return "fba"
    return "almacen"


def _ts(v): return v if "T" in v else v + "T23:59"          # una fecha sin hora = fin de ese día


def validar(e):
    if not isinstance(e, dict): return None, "evento no es un objeto"
    for k in e:
        if not isinstance(k, str) or PROHIBIDOS_PII.search(k): return None, "campo con apariencia de dato personal"
    if set(e) - _CAMPOS: return None, "campos no permitidos"
    if _OBLIG - set(e): return None, "faltan campos obligatorios"
    if e["schema_version"] != SCHEMA_VERSION: return None, "versión de contrato no soportada"
    for k in ("event_id", "item", "lot", "location", "account"):
        if not isinstance(e[k], str) or not _ID.fullmatch(e[k]): return None, "identificador no válido: " + k
    if e["kind"] not in KINDS: return None, "tipo de evento no válido"
    if not isinstance(e["qty"], int) or isinstance(e["qty"], bool) or e["qty"] == 0 or abs(e["qty"]) > 10 ** 7: return None, "cantidad no válida (entero distinto de 0)"
    if e["kind"] != "adjustment" and e["qty"] < 0: return None, "cantidad negativa solo en ajustes"
    if not isinstance(e["ts"], str) or not _TS.fullmatch(e["ts"]): return None, "fecha/hora no válida"
    try: _dt.date.fromisoformat(e["ts"][:10])
    except ValueError: return None, "fecha inexistente"
    ex = e.get("expiry", "")
    if ex:
        if not isinstance(ex, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ex): return None, "caducidad no válida"
        try: _dt.date.fromisoformat(ex)
        except ValueError: return None, "caducidad inexistente"
    for k in ("channel", "ref", "to_location", "origin_ref"):
        if k in e and (not isinstance(e[k], str) or not _ID.fullmatch(e[k])): return None, "identificador no válido: " + k
    if "reserve_until" in e:
        ru = e["reserve_until"]
        if e["kind"] != "reserve" or not (isinstance(ru, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", ru)): return None, "«reserve_until» solo en reservas y con fecha ISO"
        try: _dt.date.fromisoformat(ru)
        except ValueError: return None, "vencimiento de reserva inexistente"
    if e["kind"] in ("transfer_out", "transfer_in") and not e.get("ref"): return None, "las transferencias necesitan «ref» (id de traspaso)"
    if e["kind"] == "transfer_out" and not e.get("to_location"): return None, "transfer_out necesita «to_location»"
    if e["kind"] == "adjustment" and not (isinstance(e.get("authorized_by"), str) and e["authorized_by"] and isinstance(e.get("reason"), str) and e["reason"]):
        return None, "ajuste sin autorizador y motivo"
    if e["kind"] in ("reserve", "release", "shipment") and e["location"] == TRANSITO: return None, "no se reserva ni se expide desde tránsito"
    o = dict(e); o.setdefault("expiry", ""); return o, None


def _expirar(s, dia):
    """Las reservas con vencimiento anterior a `dia` dejan de estar reservadas (vuelven a libres): no se pierden unidades."""
    vivas = []
    for u, q, ch in s["res_exp"]:
        if u < dia:
            s["res"] -= q
            if s["res_canal"].get(ch, 0) >= q: s["res_canal"][ch] -= q
        else: vivas.append([u, q, ch])
    s["res_exp"] = vivas


def _consumir_exp(s, q, ch):
    """Una liberación/expedición contra reserva consume primero las reservas con vencimiento más próximo del canal."""
    for r in sorted((r for r in s["res_exp"] if r[2] == ch), key=lambda r: r[0]):
        t = min(q, r[1]); r[1] -= t; q -= t
        if q == 0: break
    s["res_exp"] = [r for r in s["res_exp"] if r[1] > 0]


class Ledger:
    """Libro de eventos de inventario. En memoria; solo mock. Idempotente por `event_id`."""
    def __init__(self): self.ev = {}; self.orden = []; self.rechazos = []; self.conflictos = 0

    def ingerir(self, e):
        o, err = validar(e)
        if err: self.rechazos.append({"event_id": e.get("event_id") if isinstance(e, dict) else None, "motivo": err}); return "rechazado"
        cur = self.ev.get(o["event_id"])
        if cur is None: self.ev[o["event_id"]] = o; self.orden.append(o["event_id"]); return "nuevo"
        if cur == o: return "duplicado"
        self.conflictos += 1; return "conflicto"                      # mismo id con otro contenido: NO se pisa

    def _replay(self, corte, cuentas=None):
        """Reproduce los eventos con ts ≤ corte. Devuelve (estado, rechazos_de_reproducción). Estado: {(item,lot,loc): {...}}."""
        est, rech = {}, []
        pos = {i: n for n, i in enumerate(self.orden)}
        evs = sorted((self.ev[i] for i in self.orden), key=lambda x: (_ts(x["ts"]), pos[x["event_id"]]))
        lim = _ts(corte)
        def S(item, lot, loc, ex):
            k = (item, lot, loc); s = est.setdefault(k, {"good": 0, "res": 0, "quar": 0, "transit": 0, "expiry": ex, "res_canal": {}, "account": None, "res_exp": []})
            if ex and not s["expiry"]: s["expiry"] = ex
            return s
        for x in evs:
            if _ts(x["ts"]) > lim: continue
            if cuentas is not None and x["account"] not in cuentas: continue
            s = S(x["item"], x["lot"], x["location"], x["expiry"]); s["account"] = x["account"]; q = x["qty"]; k = x["kind"]; ok = True
            _expirar(s, x["ts"][:10])                                                  # reservas vencidas antes de este evento vuelven a libres
            if k == "receipt": s["good"] += q
            elif k == "reserve":
                if s["good"] - s["res"] >= q:
                    s["res"] += q; ch = x.get("channel", "sin_canal"); s["res_canal"][ch] = s["res_canal"].get(ch, 0) + q
                    if x.get("reserve_until"): s["res_exp"].append([x["reserve_until"], q, ch])
                else: ok = False
            elif k == "release":
                if s["res"] >= q:
                    s["res"] -= q; ch = x.get("channel", "sin_canal"); _consumir_exp(s, q, ch)
                    if s["res_canal"].get(ch, 0) >= q: s["res_canal"][ch] -= q
                else: ok = False
            elif k == "shipment":
                if x.get("ref") == "reserva":                            # expedición contra reserva: consume reservado y físico
                    if s["res"] >= q and s["good"] >= q:
                        s["res"] -= q; s["good"] -= q; ch = x.get("channel", "sin_canal"); _consumir_exp(s, q, ch)
                        if s["res_canal"].get(ch, 0) >= q: s["res_canal"][ch] -= q
                    else: ok = False
                elif s["good"] - s["res"] >= q: s["good"] -= q
                else: ok = False
            elif k == "consumption":                                                 # consumo de materia prima: solo lo libre
                if s["good"] - s["res"] >= q: s["good"] -= q
                else: ok = False
            elif k == "return_pending": s["quar"] += q
            elif k == "return_validate":
                if s["quar"] >= q: s["quar"] -= q; s["good"] += q
                else: ok = False
            elif k == "return_reject":
                if s["quar"] >= q: s["quar"] -= q
                else: ok = False
            elif k == "transfer_out":
                if s["good"] - s["res"] >= q:
                    s["good"] -= q; t = S(x["item"], x["lot"], TRANSITO, x["expiry"] or s["expiry"]); t["transit"] += q; t["account"] = x["account"]; t.setdefault("dest", {})
                    t["dest"][x["ref"]] = (x["to_location"], q)
                else: ok = False
            elif k == "transfer_in":
                t = est.get((x["item"], x["lot"], TRANSITO)); d = t and t.get("dest", {}).get(x["ref"])
                if d and d[0] == x["location"] and d[1] >= q and t["transit"] >= q:
                    t["transit"] -= q; t["dest"][x["ref"]] = (d[0], d[1] - q); s["good"] += q
                    if not s["expiry"] and t["expiry"]: s["expiry"] = t["expiry"]
                else: ok = False
            elif k == "adjustment":
                if q > 0: s["good"] += q
                elif s["good"] - s["res"] >= -q: s["good"] += q
                else: ok = False
            if not ok: rech.append({"event_id": x["event_id"], "motivo": "stock insuficiente o referencia inexistente (%s)" % k})
        for s in est.values(): _expirar(s, lim[:10])                                  # a la fecha de corte
        return est, rech

    def saldo(self, corte, cuentas=None, item=None, ubicacion=None, lote=None):
        """Saldo A FECHA DE CORTE. Desglose por (artículo, lote, ubicación) y totales por artículo. Un artículo sin eventos hasta el corte NO aparece (⇒ desconocido, no 0)."""
        est, rech = self._replay(corte, cuentas); dia = corte[:10]; det = []
        for (it, lot, loc), s in sorted(est.items()):
            if item is not None and it != item: continue
            if ubicacion is not None and loc != ubicacion: continue
            if lote is not None and lot != lote: continue
            cad = bool(s["expiry"]) and s["expiry"] < dia                              # caducado a la fecha de corte
            libre = s["good"] - s["res"]
            disp = 0 if cad else libre; nodisp = s["quar"] + (libre if cad else 0)
            fila = {"item": it, "lot": lot, "location": loc, "tipo_ubicacion": tipo_ubicacion(loc), "expiry": s["expiry"], "caducado": cad,
                    "fisico": s["good"] + s["quar"] + s["transit"], "disponible": disp, "reservado": s["res"], "no_disponible": nodisp, "en_transito": s["transit"],
                    "reservado_por_canal": {k: v for k, v in sorted(s["res_canal"].items()) if v}}
            if fila["fisico"] != fila["disponible"] + fila["reservado"] + fila["no_disponible"] + fila["en_transito"]: raise AssertionError("identidad de inventario rota")
            det.append(fila)
        tot = {}
        for f in det:
            t = tot.setdefault(f["item"], {"fisico": 0, "disponible": 0, "reservado": 0, "no_disponible": 0, "en_transito": 0})
            for c in t: t[c] += f[c]
        return {"corte": corte, "detalle": det, "totales": tot, "rechazos_reproduccion": rech}


# ---------------------------------------------------------------------------------------------------- tarjeta «Unidades en inventario»
def tarjeta_unidades(ledger, corte, cuentas=None, producto=None, catalogo=None):
    """Valor de la tarjeta permanente. Sin producto = suma del DISPONIBLE de los SKU autorizados; con producto = su disponible. `catalogo` (ids dinámicos) permite declarar los SKU sin ledger como «desconocidos»
    (no se cuentan como 0). Nunca suma saldos diarios ni duplica almacén y FBA (cada unidad vive en una única ubicación)."""
    s = ledger.saldo(corte, cuentas); tot = s["totales"]
    if producto and producto != "all":
        if producto not in tot or (catalogo is not None and producto not in catalogo):
            return {"etiqueta": "Unidades en inventario", "estado": "desconocido", "unidades": None, "producto": producto, "corte": corte, "alerta": None,
                    "aviso": "sin datos de inventario conectados para este producto (no es 0)", "desglose": None}
        t = tot[producto]
        return {"etiqueta": "Unidades en inventario", "estado": "simulacion", "unidades": t["disponible"], "producto": producto, "corte": corte, "desglose": t, "desconocidos": [],
                "aviso": "SIMULACIÓN: datos sintéticos"}
    cat = set(catalogo) if catalogo is not None else None                       # catálogo de PRODUCTOS TERMINADOS (las materias primas no son «unidades en inventario» del dashboard)
    ids = sorted(i for i in tot if cat is None or i in cat)
    desc = sorted((cat or set()) - set(tot))
    return {"etiqueta": "Unidades en inventario", "estado": "simulacion" if ids else "desconocido", "unidades": sum(tot[i]["disponible"] for i in ids) if ids else None, "producto": "all", "corte": corte,
            "desglose": {c: sum(tot[i][c] for i in ids) for c in ("fisico", "disponible", "reservado", "no_disponible", "en_transito")} if ids else None,
            "desconocidos": desc, "skus": len(ids), "aviso": ("SIMULACIÓN: datos sintéticos" if ids else "sin datos de inventario conectados (no es 0)") + ("; %d artículo(s) del catálogo sin datos (desconocido, no 0)" % len(desc) if desc else "")}


# ---------------------------------------------------------------------------------------------------- planificación
def ventas_vigentes(registros):
    """Ventas SIN doble cómputo: se pasan por el Libro de PRO-018 (idempotencia por clave+cuenta, documento más avanzado por cadena pedido<albarán<factura, anulaciones y devoluciones restadas).
    Un registro inválido o un cobro NO es demanda. La demanda se mide en ventas reconocidas; las expediciones del ledger se usan solo para conciliar (nunca se suman a las ventas)."""
    lib = _C.Libro()
    for r in registros: lib.ingerir(r)
    return lib.vigentes()


def demanda_diaria(registros_venta, sku, corte, ventana=30, min_lineas=3, min_dias=14):
    """Demanda media diaria (unidades/día) a partir de líneas de venta ya DEDUPLICADAS (p. ej. `Libro.vigentes()`), todos los canales. Cobertura insuficiente ⇒ None («no determinable»)."""
    d1 = _dt.date.fromisoformat(corte[:10]); d0 = d1 - _dt.timedelta(days=ventana)
    xs = [x for x in registros_venta if x["sku"] == sku and d0 < _dt.date.fromisoformat(x["date"]) <= d1 and x["units"] > 0]
    if len(xs) < min_lineas: return None
    ds = sorted({x["date"] for x in xs})
    if (_dt.date.fromisoformat(ds[-1]) - _dt.date.fromisoformat(ds[0])).days + 1 < min_dias: return None
    return sum(x["units"] for x in xs) / float(ventana)


def plazo_total(sku_cfg, materiales_cfg):
    """Cadena de dependencias: compra de materias primas (la MÁS larga) → fabricación → control/liberación → transporte. Falta algún plazo ⇒ None."""
    try:
        compra = max((materiales_cfg[m["mat"]]["compra_dias"] for m in sku_cfg.get("bom", {}).get("items", [])), default=0)
        return {"compra": compra, "fabricacion": sku_cfg["fabricacion_dias"], "control": sku_cfg["control_dias"], "transporte": sku_cfg["transporte_dias"],
                "total": compra + sku_cfg["fabricacion_dias"] + sku_cfg["control_dias"] + sku_cfg["transporte_dias"]}
    except (KeyError, TypeError): return None


def sumar_habiles(desde, n, cal):
    """Fecha tras `n` días HÁBILES desde `desde` según un calendario configurado {"dias_habiles":[0..6],"festivos":[ISO]} (0 = lunes). n=0 ⇒ misma fecha."""
    hab = set(cal["dias_habiles"]); fest = set(cal.get("festivos", [])); d = desde
    while n > 0:
        d += _dt.timedelta(days=1)
        if d.weekday() in hab and d.isoformat() not in fest: n -= 1
    return d


def factor_estacional(est, hoy, dias):
    """Factor medio de estacionalidad sobre el horizonte [hoy, hoy+dias]. Solo si el catálogo define TODOS los meses que toca el horizonte; si no ⇒ None (no se fabrica un pronóstico sin datos)."""
    if not est: return None
    fs = []
    for i in range(int(dias) + 1):
        m = "%02d" % (hoy + _dt.timedelta(days=i)).month
        if m not in est: return None
        fs.append(est[m])
    return sum(fs) / len(fs)


def planificar(ledger, ventas, catalogo_cfg, corte, cuentas=None, cobertura_dias=30, seguridad_dias=7, ordenes_abiertas=None):
    """Plan por SKU: demanda, plazo total, punto de pedido, fecha de agotamiento, últimas fechas de compra/fabricación, alertas y recomendación explicable.
    `catalogo_cfg` = {"skus": {id: {"fabricacion_dias","control_dias","transporte_dias","bom":{"version","items":[{"mat","por_unidad","merma_pct"}]}}}, "materiales": {id: {"compra_dias"}}}.
    `ordenes_abiertas` = [{"id","item","qty","eta"}] (simuladas). NO crea pedidos."""
    sd = ledger.saldo(corte, cuentas); s = sd["totales"]; hoy = _dt.date.fromisoformat(corte[:10]); abiertas = ordenes_abiertas or []; out = []; ventas = ventas_vigentes(ventas)
    for sku, cfg in sorted(catalogo_cfg["skus"].items()):
        fila = {"sku": sku, "corte": corte, "estado": "ok", "alertas": [], "recomendacion": None, "accion_automatica": False, "explicacion": []}
        t = s.get(sku)
        if t is None:
            fila.update(estado="no_determinable", motivo="sin datos de inventario para el artículo (desconocido, no 0)")
            fila["alertas"].append({"nivel": "info", "tipo": "datos", "motivo": fila["motivo"], "fecha_falta": None, "fecha_limite": None}); out.append(fila); continue
        dem = demanda_diaria(ventas, sku, corte); pl = plazo_total(cfg, catalogo_cfg["materiales"])
        if pl is not None and cfg.get("calendario"):                                   # fabricación y control en días HÁBILES → días naturales desde el corte
            d1 = sumar_habiles(hoy, pl["fabricacion"], cfg["calendario"]); d2 = sumar_habiles(d1, pl["control"], cfg["calendario"])
            pl = dict(pl, fabricacion=(d1 - hoy).days, control=(d2 - d1).days, calendario="días hábiles"); pl["total"] = pl["compra"] + pl["fabricacion"] + pl["control"] + pl["transporte"]
        fila.update(disponible=t["disponible"], reservado=t["reservado"], en_transito=t["en_transito"], plazos=pl, demanda_diaria=dem)
        if dem is None or pl is None or dem <= 0:
            fila.update(estado="no_determinable", motivo=("demanda no determinable (datos insuficientes)" if dem is None or dem <= 0 else "plazos incompletos"))
            fila["alertas"].append({"nivel": "info", "tipo": "datos", "motivo": "no se puede evaluar la reposición: " + fila["motivo"], "fecha_falta": None, "fecha_limite": None}); out.append(fila); continue
        seguridad_dias_sku = cfg.get("seguridad_dias", seguridad_dias); fe = factor_estacional(cfg.get("estacionalidad"), hoy, pl["total"] + cobertura_dias)
        dem_e = dem * fe if fe else dem                                                # demanda efectiva del horizonte (estacionalidad solo si hay datos de todos los meses)
        seg = round(dem_e * seguridad_dias_sku, 4); pp = dem_e * pl["total"] + seg
        dias = t["disponible"] / dem; agot = hoy + _dt.timedelta(days=int(dias))
        sin_comp = pl["fabricacion"] + pl["control"] + pl["transporte"]
        ult_fab = agot - _dt.timedelta(days=sin_comp); ult_compra = ult_fab - _dt.timedelta(days=pl["compra"])
        fila.update(stock_seguridad=seg, punto_pedido=round(pp, 2), dias_cobertura=round(dias, 1), fecha_agotamiento=agot.isoformat(),
                    ultima_fecha_fabricacion=ult_fab.isoformat(), ultima_fecha_compra=ult_compra.isoformat())
        fila["explicacion"].append("punto de pedido = demanda %.3f u/día × plazo total %d d + seguridad %.1f u (%d d) = %.1f u" % (dem_e, pl["total"], seg, seguridad_dias_sku, pp))
        if cfg.get("estacionalidad"): fila["explicacion"].append(("estacionalidad aplicada: factor medio %.3f sobre el horizonte" % fe) if fe else "estacionalidad INCOMPLETA para el horizonte: no aplicada (sin datos no se pronostica)")
        if pl.get("calendario"): fila["explicacion"].append("fabricación y control en días hábiles del calendario configurado (%d + %d días naturales desde el corte)" % (pl["fabricacion"], pl["control"]))
        def _al(nivel, tipo, motivo, limite): fila["alertas"].append({"nivel": nivel, "tipo": tipo, "motivo": motivo, "fecha_falta": agot.isoformat(), "fecha_limite": limite.isoformat()})
        pend = sum(o["qty"] for o in abiertas if o["item"] == sku)
        necesaria = dem_e * (pl["total"] + cobertura_dias) + seg - t["disponible"] - t["en_transito"] - pend
        q = int(-(-necesaria // 1)) if necesaria > 0 else 0
        q0 = q
        if q > 0 and cfg.get("moq") and q < cfg["moq"]: q = cfg["moq"]
        if q > 0 and cfg.get("multiplo"): q = -(-q // cfg["multiplo"]) * cfg["multiplo"]
        mats = []                                             # necesidad de materias primas para la cantidad recomendada (solo si hace falta fabricar)
        for m in cfg.get("bom", {}).get("items", []) if q else []:
            nec = q * m["por_unidad"] * (1 + m.get("merma_pct", 0) / 100.0); tm = s.get(m["mat"]); mm = catalogo_cfg["materiales"][m["mat"]]
            pm = sum(o["qty"] for o in abiertas if o["item"] == m["mat"]); falta = None if tm is None else nec - tm["disponible"] - pm
            mats.append({"mat": m["mat"], "necesaria": round(nec, 3), "disponible": None if tm is None else tm["disponible"], "ordenes_abiertas": pm, "falta": None if falta is None else round(max(falta, 0), 3),
                         "lead_compra_dias": mm["compra_dias"], "bom_version": cfg["bom"].get("version"), "estado": "desconocido (sin inventario de la materia prima)" if tm is None else ("comprar" if falta > 0 else "cubierta")})
        compra_requerida = any(m["estado"] != "cubierta" for m in mats)     # desconocido ≠ cubierto
        limite = ult_compra if compra_requerida else ult_fab                # si la materia prima ya está cubierta, el plazo de compra no condiciona
        if compra_requerida and ult_compra < hoy: _al("critica", "reposicion", "la última fecha de compra (%s) ya pasó: con los plazos reales no se llega a tiempo" % ult_compra.isoformat(), ult_compra)
        elif ult_fab < hoy: _al("critica", "fabricacion", "la última fecha de fabricación (%s) ya pasó" % ult_fab.isoformat(), ult_fab)
        elif t["disponible"] <= pp: _al("anticipada", "reposicion", "disponible %d ≤ punto de pedido %.1f" % (t["disponible"], pp), limite)
        for m in mats:
            if m["estado"] != "cubierta":
                _al("critica" if ult_compra < hoy else "anticipada", "compra_mp", ("materia prima %s: sin datos de inventario (no se puede asegurar cobertura)" % m["mat"]) if m["falta"] is None else "materia prima %s: faltan %.1f u; plazo de compra %d d" % (m["mat"], m["falta"], m["lead_compra_dias"]), ult_compra)
        for f in sd["detalle"]:                               # caducidad: un lote que caduca ANTES de agotarse es stock que no se venderá
            if f["item"] == sku and f["disponible"] > 0 and f["expiry"] and f["expiry"] < agot.isoformat():
                _al("aviso", "caducidad", "%d uds del lote %s (%s) caducan el %s, antes del agotamiento previsto" % (f["disponible"], f["lot"], f["location"], f["expiry"]), _dt.date.fromisoformat(f["expiry"]))
        if any(a["tipo"] in ("reposicion", "fabricacion") for a in fila["alertas"]) and q:
            fila["recomendacion"] = {"fabricar_uds": q, "revision_humana": True, "formula": "demanda×(plazo+cobertura)+seguridad − disponible − tránsito − órdenes abiertas"}
            fila["explicacion"].append("cantidad = %.3f×(%d+%d) + %.1f − %d − %d − %d = %d u" % (dem_e, pl["total"], cobertura_dias, seg, t["disponible"], t["en_transito"], pend, q0))
            if q != q0: fila["explicacion"].append("ajustada a MOQ %s y múltiplo %s configurados: %d u" % (cfg.get("moq", "—"), cfg.get("multiplo", "—"), q))
            if mats: fila["materiales"] = mats
        else: fila["alertas"] = [a for a in fila["alertas"] if a["tipo"] not in ("compra_mp",)]   # sin necesidad de fabricar no hay necesidad de comprar
        out.append(fila)
    return out


# ---------------------------------------------------------------------------------------------------- conciliación ventas ↔ expediciones
def conciliar(ledger, ventas, corte, desde="0000-00-00"):
    """Compara unidades vendidas (líneas deduplicadas de ventas) con unidades EXPEDIDAS por el ledger por SKU y canal. Las diferencias se LISTAN (no se corrigen). Transferencias y ajustes no cuentan como ventas."""
    exp = {}
    for i in ledger.orden:
        x = ledger.ev[i]
        if x["kind"] == "shipment" and _ts(x["ts"]) <= _ts(corte) and x["ts"][:10] >= desde: k = (x["item"], x.get("channel", "sin_canal")); exp[k] = exp.get(k, 0) + x["qty"]
    ven = {}
    for x in ventas:
        if x["date"] <= corte[:10] and x["date"] >= desde and x["units"] > 0: k = (x["sku"], x["channel"]); ven[k] = ven.get(k, 0) + x["units"]
    return [{"sku": k[0], "channel": k[1], "vendidas": ven.get(k, 0), "expedidas": exp.get(k, 0), "diferencia": ven.get(k, 0) - exp.get(k, 0)}
            for k in sorted(set(exp) | set(ven)) if ven.get(k, 0) != exp.get(k, 0)]


# ---------------------------------------------------------------------------------------------------- escenario sintético
def escenario_sintetico(cuenta="catalogo-aht", corte="2026-12-28", variante="base"):
    """Escenario DOCUMENTADO y SINTÉTICO (550 uds iniciales de un SKU, salidas multicanal, reservas, devolución, traspaso a FBA e insumo con lead time de 30 días).
    Devuelve (ledger, ventas[V1], catalogo_cfg). Los ids son de ejemplo; el código no depende de ellos."""
    L = Ledger(); n = [0]
    def ev(kind, ts, qty, loc="ALM-GU", item="SKU-ACT", lot="L1", **k):
        n[0] += 1; e = {"schema_version": "1", "event_id": "E%03d" % n[0], "kind": kind, "item": item, "lot": lot, "location": loc, "qty": qty, "ts": ts, "account": cuenta}
        e.update(k); assert L.ingerir(e) == "nuevo", e
    ev("receipt", "2026-11-01", 550, expiry="2028-06-30")
    ev("receipt", "2026-11-01", 400, item="MP-LUTEOLINA", lot="M1", expiry="2028-01-31")                 # materia prima (kg ficticios ×10)
    ev("transfer_out", "2026-11-05", 200, ref="T1", to_location="FBA-ES"); ev("transfer_in", "2026-11-09", 200, loc="FBA-ES", ref="T1")
    ev("shipment", "2026-11-12", 40, channel="farmacias"); ev("shipment", "2026-11-14", 30, channel="parafarmacias"); ev("shipment", "2026-11-20", 25, channel="web-propia")
    ev("reserve", "2026-11-22", 80, channel="distribucion-b2b"); ev("release", "2026-11-26", 20, channel="distribucion-b2b"); ev("shipment", "2026-12-02", 60, ref="reserva", channel="distribucion-b2b")
    for d, q in (("2026-11-15", 14), ("2026-11-24", 16), ("2026-12-03", 15), ("2026-12-12", 18), ("2026-12-20", 17)): ev("shipment", d, q, loc="FBA-ES", channel="amazon")
    ev("return_pending", "2026-12-15", 5, channel="web-propia"); ev("return_validate", "2026-12-18", 3, channel="web-propia"); ev("return_reject", "2026-12-18", 2, channel="web-propia")
    ev("transfer_out", "2026-12-24", 50, ref="T2", to_location="FBA-ES")                              # sigue en tránsito a la fecha de corte
    if variante == "alerta":                                                                          # variante documentada para probar alertas: dos ajustes AUTORIZADOS (recuento físico) dejan 68 disponibles
        for loc in ("FBA-ES", "ALM-GU"): ev("adjustment", "2026-12-27", -100, loc=loc, authorized_by="resp-almacen", reason="recuento fisico")
    def v(ch, tid, d, u, cents, sub="", src="MOCK-ERP"):
        return {"schema_version": "1", "source_system": src, "legal_entity": "AHT-SL", "source_transaction_id": tid, "source_line_id": "1", "version": 1, "kind": "invoice", "doc_chain_id": tid, "account": cuenta,
                "channel": ch, "subchannel": sub, "division": "cosm", "brand": "ACTIVCORE", "sku": "SKU-ACT", "country": "ES", "date": d, "currency": "EUR", "units": u, "net_amount_cents": cents, "cogs_cents": cents // 3}
    ventas = [v("farmacias", "F1", "2026-11-12", 40, 40 * 2500), v("parafarmacias", "P1", "2026-11-14", 30, 30 * 2600), v("web-propia", "W1", "2026-11-20", 25, 25 * 2900), v("distribucion-b2b", "B1", "2026-12-02", 60, 60 * 1800)]
    for i, (d, q) in enumerate((("2026-11-15", 14), ("2026-11-24", 16), ("2026-12-03", 15), ("2026-12-12", 18), ("2026-12-20", 17))): ventas.append(v("amazon", "A%d" % i, d, q, q * 2990, "ES", "MOCK-AMZ"))
    cfg = {"skus": {"SKU-ACT": {"fabricacion_dias": 10, "control_dias": 5, "transporte_dias": 3, "bom": {"version": "1.0", "items": [{"mat": "MP-LUTEOLINA", "por_unidad": 0.1, "merma_pct": 5}]}}},
           "materiales": {"MP-LUTEOLINA": {"compra_dias": 30}}}
    return L, ventas, cfg
