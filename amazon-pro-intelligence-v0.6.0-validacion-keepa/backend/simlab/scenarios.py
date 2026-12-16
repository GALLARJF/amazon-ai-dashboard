"""Escenarios deterministas (semilla fija) con verdad de terreno derivada del mundo construido. Cada uno es independiente. Sin datos reales."""
from .adapters import FaultPlan

S = {"A": "SIM-PHV-001", "B": "SIM-PHV-002", "C": "SIM-COS-003", "D": "SIM-COS-004", "E": "SIM-HOM-005", "F": "SIM-AGR-006"}


def _api_faults():
    r = []
    for d, k in ((50, "500"), (51, "500"), (52, "503"), (53, "timeout"), (54, "timeout"), (55, "incomplete"), (56, "incomplete"), (57, "duplicate"), (58, "duplicate")):
        r.append({"op": "orders", "from_day": d, "to_day": d, "kind": k})
    r.append({"op": "orders", "from_day": 20, "to_day": 74, "kind": "delay", "every": 7, "seconds": 3})
    r.append({"op": "ads", "from_day": 30, "to_day": 74, "kind": "429", "every": 11, "seconds": 2})   # ruido de 429 en todos los escenarios con ads (el cliente reintenta)
    return r


def catalog_of_scenarios(seed=7):
    A, B, C, D, E, F = (S[k] for k in "ABCDEF")
    return [
        {"name": "normal", "desc": "Sin eventos: mide falsas alarmas.", "events": [], "faults": [], "conflict_truth": []},
        {"name": "caida_ventas", "desc": "Caída de demanda del 50 % en ES (días 45–60).", "events": [{"type": "sales_drop", "sku": A, "market": "ES", "start": 45, "end": 60, "factor": 0.5}], "faults": [], "conflict_truth": []},
        {"name": "precio_competidor", "desc": "El competidor baja un 18 % su precio en DE desde el día 40.", "events": [{"type": "competitor_price", "sku": B, "market": "DE", "start": 40, "end": 74, "factor": 0.82}], "faults": [], "conflict_truth": []},
        {"name": "acos_alto", "desc": "La conversión publicitaria cae (×0,2) en FR días 42–60: ACOS alto.", "events": [{"type": "high_acos", "sku": C, "market": "FR", "start": 42, "end": 60, "factor": 0.2}], "faults": [], "conflict_truth": []},
        {"name": "rotura_stock", "desc": "Stock inicial bajo en ES y reposición tardía (día 62).", "events": [{"type": "stockout", "sku": D, "market": "ES", "cover_days": 44, "restock_day": 62}], "faults": [], "conflict_truth": []},
        {"name": "margen_negativo", "desc": "El coste unitario se multiplica ×2,2 desde el día 44 en ES.", "events": [{"type": "negative_margin", "sku": E, "market": "ES", "start": 44, "factor": 2.2}], "faults": [], "conflict_truth": []},
        {"name": "devoluciones", "desc": "Tasa de devoluciones del 22 % en DE días 48–62.", "events": [{"type": "returns_spike", "sku": F, "market": "DE", "start": 48, "end": 62, "rate": 0.22}], "faults": [], "conflict_truth": []},
        {"name": "lanzamiento", "desc": "Producto nuevo en FR: primera venta el día 35 con rampa de 21 días (no debe dar falsas alarmas de ventas).", "events": [{"type": "launch", "sku": E, "market": "FR", "start": 35}], "faults": [], "conflict_truth": []},
        {"name": "pico_demanda", "desc": "Pico de demanda ×2,5 en ES días 50–56.", "events": [{"type": "demand_peak", "sku": B, "market": "ES", "start": 50, "end": 56, "factor": 2.5}], "faults": [], "conflict_truth": []},
        {"name": "fallo_api", "desc": "Pedidos: 5xx, timeouts, filas incompletas (días 50–56) y duplicados (57–58); las ventas reales NO cambian.", "events": [{"type": "api_failure", "sku": A, "market": "ES", "start": 50, "end": 56}], "faults": _api_faults(), "conflict_truth": []},
        {"name": "conflicto_agentes", "desc": "El competidor baja un 22 % y el coste sube ×1,5: Precios quiere igualar, Margen lo veta.", "events": [{"type": "cost_increase", "sku": B, "market": "DE", "start": 40, "factor": 1.5}, {"type": "competitor_price", "sku": B, "market": "DE", "start": 42, "end": 74, "factor": 0.78}],
         "faults": [], "conflict_truth": [{"sku": B, "market": "DE", "expected_winner": "margen", "loser": "precios"}]},
    ]
