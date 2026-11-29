"""Fase 4 · F — paridad de componentes entre la navegación antigua (?legacy=1) y la nueva: NINGÚN encabezado de componente original desaparece (criterio 3 de PLAN_RETIRADA_LEGACY).
Se recorren TODAS las pestañas/sub-vistas en ambos modos (administrador, servidor local, sin red) y se compara el conjunto de títulos (h2/h3/h4/summary, sin cifras ni <small>).
Un título que existe en la antigua y no aparece en ningún sitio de la nueva es un componente perdido."""
import os, re, sys, tempfile, threading
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); os.environ["AMAZON_PRO_NO_WORKER"] = "1"
for k in ("KEEPA_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"): os.environ.pop(k, None)
from playwright.sync_api import sync_playwright
import server as S
from backend import ai as AI
R = []
def check(n, c, e=""): R.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ((" → " + str(e)) if (e and not c) else ""))
tmp = tempfile.mkdtemp(); srv = S.make_server(0, admin_token="t", db_path=os.path.join(tmp, "s.db"), cfg_fn=lambda: AI.config({}), admin_password="admin-pass-p9Zt4w"); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
HEAD = """() => [...document.querySelectorAll('h2,h3,h4,summary,legend,.v6sec>h3')].map(e => { const c = e.cloneNode(true); c.querySelectorAll('small,.chip,.tagst,.sub,span.n,button').forEach(x => x.remove()); return c.textContent; })
  .map(t => t.replace(/\\s+/g, ' ').replace(/[0-9]+([.,][0-9]+)?/g, '#').replace(/[()·:—–\\-]/g, ' ').replace(/\\s+/g, ' ').trim().toLowerCase()).filter(t => t.length > 3)"""
TABS = ["inicio", "lanz", "ventas", "prod", "dir", "panel", "k4", "prelaunch", "europa", "piloto", "hist", "estado", "aprob"]
def login(pg):
    pg.click("#lgOpen"); pg.fill("#lgU", "admin"); pg.fill("#lgP", "admin-pass-p9Zt4w"); pg.click("#lgGo"); pg.wait_for_selector(".sessu"); pg.wait_for_timeout(2000)
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page(); pg.goto(f"http://localhost:{port}/?legacy=1"); pg.wait_for_selector("#tabs"); login(pg); OLD = set()
    for t in TABS:
        pg.click(f'#tabs button[data-tab="{t}"]'); pg.wait_for_timeout(1500)
        if t == "k4":
            for v in pg.evaluate("[...document.querySelectorAll('[data-k4v]')].map(e=>e.dataset.k4v)"): pg.evaluate(f"document.querySelector('[data-k4v=\"{v}\"]').click()"); pg.wait_for_timeout(900); OLD |= set(pg.evaluate(HEAD))
        OLD |= set(pg.evaluate(HEAD))
    pg.close()
    pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page(); pg.goto(f"http://localhost:{port}/?shell=6"); pg.wait_for_selector("#nav6", state="attached"); login(pg); NEW = set()
    pg.add_init_script("0")
    for sid, subs in (("hoy", [0]), ("ventas", [0, 1, 2]), ("prod", [0, 1, 2, 3]), ("lanz", [0, 1, 2]), ("dir", [0, 1]), ("adm", [0]), ("dec", [0])):
        for j in subs:
            pg.evaluate(f"NAV6.go('{sid}',{j})"); pg.wait_for_timeout(1500); pg.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true)"); pg.wait_for_timeout(500)
            if sid == "ventas" and j == 1 or sid == "prod" and j in (1, 2) or sid == "dir" and j == 1:
                pg.wait_for_timeout(800)
            NEW |= set(pg.evaluate(HEAD))
    pg.evaluate("NAV6.setMode && NAV6.setMode('demo')"); pg.wait_for_timeout(800); pg.evaluate("NAV6.go('ventas',2)"); pg.wait_for_timeout(1500); NEW |= set(pg.evaluate(HEAD))
    b.close()
# Mapeo SEMÁNTICO de los 6 KPI antiguos a los 6 KPI del diseño aprobado (decisión de Dirección 29/11: no se restauran los títulos antiguos ni se elimina el test).
KPI_MAP = {"facturación bruta": "bruto", "ventas netas sin iva": "neto", "unidades vendidas": "uds", "inversión publicitaria": "ads", "contribución total": "contrib", "contribución %": "pct"}
lost = sorted(t for t in OLD - NEW if t not in KPI_MAP)
print(f"componentes (títulos) en la navegación antigua: {len(OLD)} · en la nueva: {len(NEW)} · perdidos: {len(lost)}")
for x in lost[:60]: print("   perdido:", x)
def num(t):
    t = t.replace("\xa0", " ").strip()
    if t == "Sin datos": return None
    return float(re.sub(r"[^0-9,\-]", "", t.replace(".", "")).replace(",", "."))
with sync_playwright() as p2:
    b2 = p2.chromium.launch(); pg = b2.new_context(viewport={"width": 1440, "height": 900}).new_page(); pg.goto(f"http://localhost:{port}/"); pg.wait_for_selector("#lgOpen", state="attached"); login(pg); pg.wait_for_selector(".k7[data-k=bruto] .v7")
    def kp(): return {k: pg.inner_text(f".k7[data-k={k}] .v7") for k in KPI_MAP.values()}
    def title(k): return re.sub(r"[()·:—–\\-]", " ", re.sub(r"\s+", " ", pg.inner_text(f".k7[data-k={k}] h4"))).lower().replace("(%)", "%")
    def norm(s): return re.sub(r"\s+", " ", re.sub(r"[^\wáéíóúñü%]+", " ", s.lower())).strip()
    check("KPI: título COMPLETO normalizado de cada tarjeta nueva = título del indicador antiguo mapeado (no solo la primera palabra), 1 tarjeta por métrica", all(pg.locator(f".k7[data-k={k}]").count() == 1 for k in KPI_MAP.values()) and all(norm(pg.inner_text(f".k7[data-k={k}] h4")) == norm(old) for old, k in KPI_MAP.items()), {k: norm(pg.inner_text(f".k7[data-k={k}] h4")) for k in KPI_MAP.values()})
    check("KPI: los 6 títulos antiguos mapeados existían realmente en la navegación antigua", all(old in OLD for old in KPI_MAP), [o for o in KPI_MAP if o not in OLD])
    real = kp(); check("KPI modo real: sin datos de AHT → los seis muestran «Sin datos» (nunca cifras inventadas)", all(v == "Sin datos" for v in real.values()), real)
    pg.evaluate("(()=>{const e=document.getElementById('dmode'); e.value='demo'; e.dispatchEvent(new Event('change'))})()"); pg.wait_for_timeout(1200)
    d = kp(); n = {k: num(v) for k, v in d.items()}
    check("KPI demo: unidades — € en importes, % en la contribución, entero en unidades", all("€" in d[k] for k in ("bruto", "neto", "ads", "contrib")) and "%" in d["pct"] and "€" not in d["uds"] and "%" not in d["uds"] and float(n["uds"]).is_integer(), d)
    check("KPI demo IVA: facturación bruta = ventas netas × 1,21 (IVA ES 21 %)", n["neto"] and abs(n["bruto"] / n["neto"] - 1.21) < 0.002, n)
    check("KPI demo: contribución % = contribución total / ventas netas", abs(n["contrib"] / n["neto"] * 100 - n["pct"]) < 0.06, n)
    pg.select_option("#f7Per", "dia"); pg.wait_for_timeout(300); dd = {k: num(v) for k, v in kp().items()}
    check("KPI filtros: periodo Día reduce importes y unidades; el % ponderado se mantiene", dd["bruto"] < n["bruto"] and dd["uds"] < n["uds"] and abs(dd["pct"] - n["pct"]) < 0.2, dd)
    pg.select_option("#f7Per", "mes"); pg.select_option("#f7Line", "phivital"); pg.wait_for_timeout(300); pv = {k: num(v) for k, v in kp().items()}
    check("KPI filtros: línea PHIVITAL < consolidado AHT", pv["neto"] < n["neto"], pv)
    b2.close()
check(f"paridad: los {len(OLD) - len([t for t in OLD - NEW if t in KPI_MAP])} títulos restantes de la navegación antigua existen en la nueva; los 6 KPI se verifican por mapeo semántico (perdidos: {len(lost)}) títulos de componentes de la navegación antigua existen en la nueva (perdidos: {len(lost)})", not lost)
check("la navegación antigua tiene un volumen razonable de componentes (≥ 56)", len(OLD) >= 56)
print(f"{sum(R)}/{len(R)} OK"); sys.exit(0 if all(R) else 1)
