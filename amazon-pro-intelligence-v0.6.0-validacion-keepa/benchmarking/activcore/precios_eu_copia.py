# COPIA de backend/precios_eu.py de aht-integracion-amazon-pro-global @ 1c3a174 (solo para reproducir este entregable; la fuente de verdad es la rama de integración)
"""Motor reutilizable de anatomía económica y precios por país (ES/FR/DE/IT), EFN vs Pan-EU y escalabilidad.
Decimal en céntimos. NO escribe en Amazon, NO usa red. Cada tarifa lleva estado y fuente; lo no verificado se opera como RANGO (bajo/alto), nunca como cifra única.
Estados: VERIFICADO (documento oficial leído) · POR CONFIRMAR (extracción ambigua / fuente secundaria) · HIPÓTESIS (supuesto del analista) · NO DISPONIBLE."""
from decimal import Decimal as D, ROUND_HALF_UP

PAISES = ("ES", "FR", "DE", "IT")
IVA = {"ES": D("0.21"), "FR": D("0.20"), "DE": D("0.19"), "IT": D("0.22")}   # POR CONFIRMAR con asesor fiscal; venta B2C UE con stock en ES: IVA del destino vía OSS (HIPÓTESIS a validar)
FUENTE_RC = "Amazon FBA Rate Card ES (261014, en vigor 1/7/2026) — m.media-amazon.com/images/G/02/sell/images/261014-FBA-Rate-Card-ES.pdf"
FUENTE_PRECIOS = "https://sell.amazon.es/precios (leído 29/11/2026)"

TARIFAS = {
    "comision_belleza": {"tramos": ((D("10.00"), D("0.08")), (None, D("0.15"))), "minimo": D("0.30"), "base": "precio total CON IVA", "estado": "VERIFICADO (ES) · POR CONFIRMAR en FR/DE/IT", "fuente": FUENTE_PRECIOS},
    "plan_profesional_mes": {"v": D("39.00"), "estado": "VERIFICADO", "fuente": FUENTE_PRECIOS, "nota": "€/mes sin IVA, independiente de unidades"},
    "almacenamiento_m3_mes": {"baja": D("27.54"), "alta": D("52.20"), "estado": "VERIFICADO (ES, tamaño estándar, Belleza)", "fuente": FUENTE_PRECIOS, "nota": "baja = ene–sep; alta = oct–dic"},
    "recargo_combustible": {"v": D("0.02"), "estado": "VERIFICADO", "fuente": FUENTE_RC, "nota": "1,5 % desde 17/4/2026; 2 % desde 2/11/2026 sobre tarifas de gestión logística"},
    # Paquete estándar ≤ 400 g, ≤ 45×34×26 cm. Local/Pan-EU por país de venta: RANGO (bajo, alto) porque la extracción de ES/FR/IT es ambigua.
    "fba_local_400g": {"ES": (D("3.67"), D("4.70")), "FR": (D("4.03"), D("5.22")), "IT": (D("4.70"), D("4.93")),
                       "DE": {"baja": (D("3.42"), D("3.42")), "alta": (D("3.64"), D("3.64"))},
                       "estado": "DE VERIFICADO (rate card, Solo DE) · ES/FR/IT POR CONFIRMAR (rango entre extracción del PDF y fuente secundaria soelstocks.com)", "fuente": FUENTE_RC},
    # EFN (stock en ES, venta transfronteriza). Mapeo de columnas por confirmar contra el PDF original (coincide con soelstocks.com).
    "efn_400g": {"baja": {"FR": D("7.73"), "IT": D("7.73"), "ES": D("7.73"), "DE": D("7.99")}, "alta": {"FR": D("8.26"), "IT": D("8.26"), "ES": D("8.26"), "DE": D("8.52")},
                 "estado": "VERIFICADO en rate card (mapeo de columnas POR CONFIRMAR)", "fuente": FUENTE_RC, "nota": "temporada baja 15/1–14/10; alta 15/10–14/1"},
    "umbral_fba_precio_bajo": {"DE": D("11"), "ES": D("12"), "FR": D("12"), "IT": D("12"), "estado": "VERIFICADO (todas las categorías, PVP con IVA)", "fuente": "https://sell.amazon.es/logistica-de-amazon/europa", "nota": "bajo o igual a esto aplica FBA de bajo precio (tabla NO leída): el motor lo marca fuera de alcance"},
    "pan_eu": {"cuota_mes": D("39"), "estado": "VERIFICADO", "fuente": "https://sell.amazon.es/logistica-de-amazon/europa", "nota": "requiere NIF-IVA en cada país con stock (sin él: reserva de stock/COS)"},
}


def r2(x): return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def comision(pvp_bruto):
    """Belleza: 8 % si PVP ≤ 10 €, 15 % si > 10 € (umbral sobre el precio total con IVA, no marginal); mínimo 0,30 €."""
    pvp = D(str(pvp_bruto)); t = TARIFAS["comision_belleza"]
    pct = next(p for lim, p in t["tramos"] if lim is None or pvp <= lim)
    return r2(max(pvp * pct, t["minimo"])), pct


def fee_logistica(pais, modo, temporada, nivel):
    """modo: 'EFN_ES' (stock en España) | 'LOCAL' (stock en el país de venta: Pan-EU/local). nivel: 'bajo'|'alto' del rango de la tarifa."""
    i = 0 if nivel == "bajo" else 1
    if modo == "EFN_ES" and pais != "ES": base = TARIFAS["efn_400g"][temporada][pais]
    else:
        v = TARIFAS["fba_local_400g"][pais]
        base = (v[temporada] if isinstance(v, dict) else v)[i]
    return D(base)


TACOS_BASE = "ventas netas sin IVA"


def _validar(unidades=None, pesos=None, pvp=None, coste_ud=None, tacos=None):
    """Rechaza entradas inválidas (nunca se corrige en silencio)."""
    if unidades is not None and not (D(str(unidades)) > 0): raise ValueError("unidades debe ser > 0")
    if pesos is not None:
        if set(pesos) - set(PAISES): raise ValueError("país desconocido en pesos")
        if any(D(str(v)) < 0 for v in pesos.values()) or not sum(D(str(v)) for v in pesos.values()) > 0: raise ValueError("pesos: no negativos y suma > 0")
    if pvp is not None and not (D(str(pvp)) > 0): raise ValueError("pvp debe ser > 0")
    if coste_ud is not None and D(str(coste_ud)) < 0: raise ValueError("coste_ud no puede ser negativo")
    if tacos is not None and not (0 <= D(str(tacos)) < 1): raise ValueError("tacos debe estar en [0,1)")


def anatomia(pais, pvp_bruto, coste_ud, modo="EFN_ES", temporada="alta", nivel="alto", tacos=D("0.10"), ventas_mes=D("100"), volumen_m3=D("0.0006"), dias_stock=D("45"),
             prep_ud=D("0.60"), provision_ud=D("1.00"), incluir_plan=True):
    """Cascada económica por unidad vendida. prep_ud = entrada+preparación+almacén de comercial.py (0,30+0,15+0,15, pendiente); provision_ud = promociones+incidencias (0,50+0,50, estimado)."""
    pvp = D(str(pvp_bruto)); iva = IVA[pais]; neto = pvp / (1 + iva); com, pct = comision(pvp)
    fee = fee_logistica(pais, modo, temporada, nivel); recargo = fee * TARIFAS["recargo_combustible"]["v"]
    alm = D(volumen_m3) * TARIFAS["almacenamiento_m3_mes"]["alta" if temporada == "alta" else "baja"] * (D(dias_stock) / 30)
    plan = (TARIFAS["plan_profesional_mes"]["v"] / D(str(ventas_mes))) if incluir_plan else D(0); ads = neto * D(str(tacos))  # TACoS = inversión publicitaria / VENTAS NETAS SIN IVA (igual que comercial.py)
    L = {"pvp_bruto": pvp, "iva": pvp - neto, "venta_neta": neto, "comision_amazon": com, "fba_o_efn": fee, "recargo_combustible": recargo, "almacenamiento": alm,
         "coste_producto": D(str(coste_ud)), "entrada_preparacion": D(str(prep_ud)), "provisiones": D(str(provision_ud)), "plan_prorrateado": plan, "publicidad": ads}
    contrib = neto - com - fee - recargo - alm - L["coste_producto"] - L["entrada_preparacion"] - L["provisiones"] - plan - ads
    out = {k: float(r2(v)) for k, v in L.items()}
    out.update(contribucion_ud=float(r2(contrib)), contribucion_pct_neta=float(r2(contrib / neto * 100)), comision_pct=float(pct), pais=pais, modo=modo, temporada=temporada, nivel_tarifa=nivel,
               aviso_precio_bajo=bool(pvp <= TARIFAS["umbral_fba_precio_bajo"][pais]))
    return out


def pvp_minimo(objetivo_ud, pais, coste_ud, paso=D("0.10"), tope=D("200"), **kw):
    """Menor PVP (paso 0,10 €) con contribución ≥ objetivo; None si no se alcanza. Respeta el umbral 8 %/15 % de comisión."""
    p = D("10.00")
    while p <= tope:
        if D(str(anatomia(pais, p, coste_ud, **kw)["contribucion_ud"])) >= D(str(objetivo_ud)): return float(p)
        p += paso
    return None


def precio_optimo(pais, coste_ud, pvps=None, elasticidad=None, pvp_ref=D("49.90"), ventas_ref=D("100"), contrib_min_ud=None, **kw):
    """Frontera PVP→contribución. Sin elasticidad NO hay 'óptimo' (la contribución crece con el precio): devuelve solo la frontera. Con elasticidad (HIPÓTESIS) maximiza contribución TOTAL
    con demanda = ventas_ref·(PVP/pvp_ref)^elasticidad (elasticidad negativa). contrib_min_ud filtra precios que no llegan al mínimo por unidad."""
    pvps = pvps or [D("29.90") + D("1.00") * i for i in range(0, 41)]
    fr = []
    for p in pvps:
        a = anatomia(pais, p, coste_ud, ventas_mes=ventas_ref, **kw); row = {"pvp": float(p), "contribucion_ud": a["contribucion_ud"], "pct_neta": a["contribucion_pct_neta"]}
        if elasticidad is not None:
            q = D(ventas_ref) * (D(str(p)) / D(str(pvp_ref))) ** D(str(elasticidad)); a2 = anatomia(pais, p, coste_ud, ventas_mes=q, **kw)
            row.update(ventas_mes=float(r2(q)), contribucion_total_mes=float(r2(q * D(str(a2["contribucion_ud"])))))
        fr.append(row)
    cand = [f for f in fr if contrib_min_ud is None or f["contribucion_ud"] >= contrib_min_ud]
    best = max(cand, key=lambda f: f["contribucion_total_mes"]) if (elasticidad is not None and cand) else None
    return {"frontera": fr, "optimo": best, "estado": "HIPÓTESIS (elasticidad supuesta)" if elasticidad is not None else "FRONTERA (sin elasticidad no se declara óptimo)"}


def reparto_efn(unidades, pesos, pvp, coste_ud, tacos=D("0.10"), temporada="alta", nivel="alto"):
    """Unidades centralizadas en España vendidas a ES/FR/DE/IT según pesos (HIPÓTESIS). El plan profesional (39 €/mes) es UNA cuota de cuenta: se descuenta una sola vez
    (no por país). Se asume que las `unidades` se venden en 1 mes (contribución = del lote). TACoS sobre ventas netas sin IVA."""
    _validar(unidades, pesos, pvp, coste_ud, tacos)
    tot = sum(D(str(v)) for v in pesos.values()); res = {}; ct = D(0); cap = D(unidades) * D(str(coste_ud))
    for p in PAISES:
        u = D(unidades) * D(str(pesos.get(p, 0))) / tot
        a = anatomia(p, pvp, coste_ud, "EFN_ES", temporada, nivel, tacos, ventas_mes=D(1), incluir_plan=False)
        tp = u * D(str(a["contribucion_ud"]))
        res[p] = {"unidades": float(r2(u)), "contribucion_ud_sin_plan": a["contribucion_ud"], "contribucion_total_sin_plan": float(r2(tp)), "fee_logistica": a["fba_o_efn"]}
        ct += tp
    plan = TARIFAS["plan_profesional_mes"]["v"]; neto = ct - plan
    return {"paises": res, "plan_cuenta_mes": float(plan), "contribucion_antes_plan": float(r2(ct)), "contribucion_total": float(r2(neto)), "capital_inventario": float(r2(cap)),
            "contribucion_por_euro_capital": float(r2(neto / cap)) if cap else None, "tacos_base": TACOS_BASE}


def efn_vs_paneu(pais, pvp, coste_ud, temporada="alta", cuota_fija_mes=None, **kw):
    """Ahorro por unidad de vender con stock local (Pan-EU/MCI) frente a EFN desde ES, en rango bajo/alto de la tarifa local. Punto de equilibrio mensual = coste fijo / ahorro."""
    if pais == "ES": return {"pais": "ES", "nota": "mercado de origen: EFN no aplica (tarifa local en ambos modelos)"}
    out = {"pais": pais}
    for nivel in ("bajo", "alto"):
        e = anatomia(pais, pvp, coste_ud, "EFN_ES", temporada, nivel, **kw); l = anatomia(pais, pvp, coste_ud, "LOCAL", temporada, nivel, **kw)
        ahorro = (D(str(l["contribucion_ud"])) - D(str(e["contribucion_ud"])))
        out[nivel] = {"ahorro_ud": float(r2(ahorro)), "equilibrio_uds_mes": (float(r2(D(str(cuota_fija_mes)) / ahorro)) if (cuota_fija_mes is not None and ahorro > 0) else None)}
    out["cuota_fija_mes"] = cuota_fija_mes if cuota_fija_mes is not None else "NO DISPONIBLE (coste de alta de IVA/asesoría por país no aportado)"
    return out


def rotacion_capital(unidades_stock, ventas_mes, coste_ud, contrib_ud, lead_time_dias=D("30"), dias_seguridad=D("14"), dias_cobro=D("14")):
    """Cobertura, punto de reposición, capital inmovilizado y rentabilidad del capital. lead_time/dias_cobro: HIPÓTESIS (parámetros)."""
    v = D(str(ventas_mes)); dia = v / 30
    cobertura = D(unidades_stock) / dia if dia else None; rop = dia * (D(str(lead_time_dias)) + D(str(dias_seguridad)))
    cap = D(unidades_stock) * D(str(coste_ud)); rot_anual = (dia * 365) / D(unidades_stock) if unidades_stock else None
    gmroi = (v * 12 * D(str(contrib_ud))) / cap if cap else None
    return {"cobertura_dias": float(r2(cobertura)) if cobertura else None, "punto_reposicion_uds": float(r2(rop)), "capital_inmovilizado": float(r2(cap)), "rotacion_anual": float(r2(rot_anual)) if rot_anual else None,
            "retorno_anual_sobre_capital": float(r2(gmroi)) if gmroi else None, "dias_cobro": float(dias_cobro), "estado": "HIPÓTESIS (lead time, seguridad y cobro supuestos)"}


def escalabilidad(n_productos, uds_mes_producto, pvp, coste_ud, uds_stock_producto=200, pesos=None, tacos=D("0.10"), temporada="alta", nivel="alto"):
    """Clona el perfil económico del producto n veces (SIMULACIÓN: no hay otros productos reales). Plan profesional se comparte (39 €/mes total), no por producto."""
    pesos = pesos or {"ES": 1, "FR": 1, "DE": 1, "IT": 1}; _validar(None, pesos, pvp, coste_ud, tacos)
    if int(n_productos) < 1 or D(str(uds_mes_producto)) <= 0: raise ValueError("n_productos>=1 y uds_mes_producto>0")
    tot = sum(D(str(v)) for v in pesos.values()); contrib = D(0); ventas_netas = D(0)
    for p in PAISES:
        u = D(str(uds_mes_producto)) * D(str(pesos[p])) / D(str(tot)) * n_productos
        a = anatomia(p, pvp, coste_ud, "EFN_ES", temporada, nivel, tacos, ventas_mes=D(1), incluir_plan=False)  # plan de cuenta único, se resta abajo
        contrib += u * D(str(a["contribucion_ud"])); ventas_netas += u * D(str(a["venta_neta"]))
    plan = TARIFAS["plan_profesional_mes"]["v"]; contrib -= plan; cap = D(n_productos) * D(uds_stock_producto) * D(str(coste_ud))
    return {"productos": n_productos, "uds_mes_total": float(r2(D(str(uds_mes_producto)) * n_productos)), "ventas_netas_mes": float(r2(ventas_netas)), "contribucion_mes": float(r2(contrib)),
            "contribucion_por_producto_mes": float(r2(contrib / n_productos)), "capital_inventario": float(r2(cap)), "plan_por_producto_mes": float(r2(plan / n_productos)),
            "meses_recuperar_capital": (float(r2(cap / contrib)) if contrib > 0 else None), "estado": "SIMULACIÓN (clon del perfil ACTIVCORE; ventas/mes = HIPÓTESIS)"}
