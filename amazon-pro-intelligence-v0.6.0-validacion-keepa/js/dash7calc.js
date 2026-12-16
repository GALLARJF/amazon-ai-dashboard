/* Rediseño global · fase 1 — cálculo PURO del dashboard (sin DOM, sin red). Datos DEMO ficticios y deterministas; nunca reales.
   Contribución = ventas netas − fabricación − comisiones − logística y otros − publicidad (excluye overhead general).
   Los ratios se calculan SIEMPRE sobre sumas (ponderado sobre ventas netas), nunca como promedio de porcentajes. */
(function (root) {
  'use strict';
  const LINES = [
    { id: 'phivital', l: 'PHIVITAL', w: 0.34, subs: [{ id: 'sup', l: 'Suplementos nutricionales', w: 0.6 }, { id: 'dep', l: 'Nutrición deportiva', w: 0.4 }] },
    { id: 'cosm', l: 'Cosmética', w: 0.26 }, { id: 'home', l: 'Home & Care', w: 0.18 }, { id: 'agri', l: 'Agricultura', w: 0.14 }, { id: 'tech', l: 'Nuevas tecnologías', w: 0.08 }];
  // Regiones del filtro: Global (= todas) · Europa · América. País dependiente de la región.
  const REGIONS = [{ id: 'eu', l: 'Europa', w: 0.8, countries: [{ id: 'ES', l: 'España', w: 0.4 }, { id: 'DE', l: 'Alemania', w: 0.25 }, { id: 'FR', l: 'Francia', w: 0.2 }, { id: 'IT', l: 'Italia', w: 0.15 }] },
    { id: 'am', l: 'América', w: 0.2, countries: [{ id: 'US', l: 'Estados Unidos', w: 1 }] }];
  // Países futuros CONFIGURABLES: no entran en el reparto ni en el contrato hasta que se habiliten (config explícita + fuente de datos).
  const FUTURE = [{ id: 'CA', l: 'Canadá', region: 'am' }, { id: 'MX', l: 'México', region: 'am' }];
  const PERIODS = [{ id: 'dia', l: 'Día', f: 1 / 30 }, { id: 'semana', l: 'Semana', f: 7 / 30 }, { id: 'mes', l: 'Mes', f: 1 }, { id: 'anio', l: 'Año', f: 12 }];
  // Ejemplo coherente de dirección (Consolidado AHT · Todas · Mes), en céntimos para evitar errores de coma flotante
  const BASE = { bruto: 4990000, neto: 4123967, uds: 1000, ads: 499000, fab: 899000, com: 748500, log: 541000 };
  const VAR = { bruto: 0.00, neto: 0.00, uds: 0.04, ads: 0.15, fab: 0.08, com: 0.03, log: 0.10 };   // variación determinista por línea (solo demo)
  const MET = Object.keys(BASE);
  function leaves() {
    const out = [];
    LINES.forEach((ln, li) => (ln.subs || [{ id: '', l: '', w: 1 }]).forEach((sb) => REGIONS.forEach((rg) => rg.countries.forEach((c, ci) => out.push({ line: ln.id, sub: sb.id, region: rg.id, country: c.id, w: ln.w * sb.w * rg.w * c.w, li, ci })))));
    return out;
  }
  function alloc(total, ws) {   // reparto en enteros con mayor resto: la suma es EXACTA
    const sum = ws.reduce((a, b) => a + b, 0), raw = ws.map((w) => (total * w) / sum), fl = raw.map(Math.floor);
    let rest = total - fl.reduce((a, b) => a + b, 0);
    raw.map((r, i) => [r - fl[i], i]).sort((a, b) => b[0] - a[0] || a[1] - b[1]).forEach(([, i]) => { if (rest > 0) { fl[i]++; rest--; } });
    return fl;
  }
  // ONBOARDING-013 · Producto bajo División. Catálogo DEMO GENERADO desde las divisiones (id estable demo-<división>-<n>); no hay SKU reales ni futuros codificados.
  // En modo real el catálogo llega del servidor (/api/v13/catalogo, autorizado por cuenta/rol) y el dashboard solo lo usa para validar filtros; sin fuente → «Sin datos».
  const PW_DEMO = [0.5, 0.3, 0.2];
  const PRODUCTS = LINES.flatMap((ln) => PW_DEMO.map((w, i) => ({ id: 'demo-' + ln.id + '-' + (i + 1), line: ln.id, l: ln.l + ' · Producto DEMO ' + (i + 1), w })));
  const productsOf = (line) => PRODUCTS.filter((p) => !line || line === 'all' || p.line === line);
  // Ventana de datos DEMO: 365 días hasta HOY_DEMO (reloj controlable para pruebas); fuera de la ventana → «Sin datos», no ceros.
  let HOY = '2026-12-16'; const WIN = 365, DAY = 86400000;
  const iso2n = (d) => (/^\d{4}-\d{2}-\d{2}$/.test(d || '') && !isNaN(Date.parse(d + 'T00:00:00Z')) ? Math.floor(Date.parse(d + 'T00:00:00Z') / DAY) : null);
  const n2iso = (n) => new Date(n * DAY).toISOString().slice(0, 10);
  function setToday(d) { if (iso2n(d) == null) throw new Error('fecha inválida'); HOY = d; }
  function windowDays() { const e = iso2n(HOY); return { from: n2iso(e - WIN + 1), to: HOY }; }
  /* Rango personalizado: {from,to,gran:'dia'|'semana'|'mes'}. Devuelve {ok,days,from,to,overlap,error}. IVA: el modelo DEMO usa un único tipo (bruto/neto = 1,21) en todos los países; moneda: todo en EUR (sin conversión; el País solo reparte). */
  function range(f) {
    if (f.period !== 'custom') return null;
    const a = iso2n(f.from), b = iso2n(f.to), w = iso2n(HOY);
    if (a == null || b == null) return { ok: false, error: 'Fechas no válidas' };
    if (a > b) return { ok: false, error: 'La fecha inicial es posterior a la final' };
    if (b - a + 1 > 366) return { ok: false, error: 'El rango máximo es 366 días' };
    const lo = Math.max(a, w - WIN + 1), hi = Math.min(b, w), ov = Math.max(0, hi - lo + 1);
    return { ok: true, days: b - a + 1, from: n2iso(a), to: n2iso(b), a, b, lo, hi, overlap: ov };
  }
  function buckets(r, gran) {   // cubos del rango (días solapados con la ventana), con el nº de días de cada uno
    const out = []; if (!r || !r.ok || !r.overlap) return out; let i = r.lo;
    while (i <= r.hi) {
      let j = i; if (gran === 'semana') { const dow = (new Date(i * DAY).getUTCDay() + 6) % 7; j = Math.min(r.hi, i + (6 - dow)); } else if (gran === 'mes') { const d = new Date(i * DAY); j = Math.min(r.hi, Math.floor(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1) / DAY) - 1); }
      out.push({ from: n2iso(i), to: n2iso(j), days: j - i + 1 }); i = j + 1;
    }
    return out;
  }
  let CACHE = null;
  function rows() {
    if (CACHE) return CACHE;
    const lv = leaves(), R = lv.map((x) => ({ ...x }));
    MET.forEach((m) => { const ws = lv.map((x) => x.w * (1 + VAR[m] * (((x.li * 7 + x.ci * 3) % 5) - 2) / 2)); alloc(BASE[m], ws).forEach((v, i) => { R[i][m] = v; }); });
    const out = [];   // cada hoja se reparte entre los productos de su división con mayor resto: la suma por hoja (y el total BASE) NO cambia
    R.forEach((r) => { const ps = productsOf(r.line), parts = {}; MET.forEach((m) => { parts[m] = alloc(r[m], ps.map((p) => p.w)); }); ps.forEach((p, k) => { const o = { ...r, prod: p.id }; MET.forEach((m) => { o[m] = parts[m][k]; }); out.push(o); }); });
    return (CACHE = out);
  }
  function filter(f) { return rows().filter((r) => (!f.line || f.line === 'all' || r.line === f.line) && (!f.sub || f.sub === 'all' || r.sub === f.sub) && (!f.region || f.region === 'all' || r.region === f.region) && (!f.country || f.country === 'all' || r.country === f.country) && (!f.product || f.product === 'all' || r.prod === f.product)); }
  const eur = (c) => Math.round(c) / 100;
  function compute(f) {
    const rg = range(f), per = rg ? { f: rg.ok ? rg.overlap / 30 : 0 } : (PERIODS.find((p) => p.id === (f.period || 'mes')) || PERIODS[2]), t = {}, rs = filter(f);
    if (rg && !rg.ok) return { empty: true, error: rg.error, bruto: null, neto: null, uds: null, ads: null, fab: null, com: null, log: null, contrib: null, contribPct: null, rows: 0, donut: [], loss: false };
    if (rg && !rg.overlap) return { empty: true, error: 'El rango no tiene datos (fuera de la ventana de ' + windowDays().from + ' a ' + windowDays().to + ')', bruto: null, neto: null, uds: null, ads: null, fab: null, com: null, log: null, contrib: null, contribPct: null, rows: 0, donut: [], loss: false };
    if (!rs.length) return { empty: true, bruto: null, neto: null, uds: null, ads: null, fab: null, com: null, log: null, contrib: null, contribPct: null, rows: 0, donut: [], loss: false };   // selección vacía = «sin datos», nunca ceros
    MET.forEach((m) => { t[m] = rs.reduce((a, r) => a + r[m], 0); });
    const k = (m) => (m === 'uds' ? Math.round(t[m] * per.f) : Math.round(t[m] * per.f));
    const neto = k('neto'), fab = k('fab'), com = k('com'), log = k('log'), ads = k('ads'), contrib = neto - fab - com - log - ads;
    const out = { bruto: eur(k('bruto')), neto: eur(neto), uds: k('uds'), ads: eur(ads), fab: eur(fab), com: eur(com), log: eur(log), contrib: eur(contrib), contribPct: neto > 0 ? Math.round((contrib / neto) * 10000) / 100 : null, rows: rs.length };
    out.loss = contrib < 0; out.empty = false;
    out.donut = neto > 0 ? [['Fabricación', fab], ['Comisiones', com], ['Logística y otros', log], ['Publicidad', ads], ['Contribución', contrib]].map(([l, v]) => ({ l, eur: eur(v), pct: Math.round((v / neto) * 10000) / 100, neg: v < 0 })) : [];
    return out;
  }
  // ratio ponderado de varias selecciones (suma de contribuciones / suma de netas) — NO promedio de porcentajes
  function weighted(list) { const n = list.reduce((a, x) => a + x.neto, 0), c = list.reduce((a, x) => a + x.contrib, 0); return n > 0 ? Math.round((c / n) * 10000) / 100 : null; }
  // Series DEMO explícitas (12 puntos, deterministas, forma distinta por indicador). Solo se piden en modo demo; en datos reales no existen → «Sin datos».
  const SHAPE = { bruto: [.82, .86, .9, .95, .93, 1, 1.04, 1.08, 1.05, 1.12, 1.15, 1.2], neto: [.9, .88, .95, 1, 1.02, .98, 1.05, 1.07, 1.1, 1.06, 1.12, 1.16], uds: [.7, .74, .74, .82, .86, .9, .9, .95, 1.0, 1.02, 1.08, 1.12],
    ads: [.7, .8, .95, 1.1, 1.2, 1.15, 1.05, 1.1, .95, 1.0, .9, 1.05], contrib: [.6, .72, .8, .95, 1.02, 1.1, 1.0, 1.08, 1.15, 1.12, 1.2, 1.26], pct: [.9, .94, .96, 1.0, 1.03, 1.0, 1.04, 1.02, 1.05, 1.06, 1.03, 1.08] };
  function series(f, m) { const c = compute(f); if (c.empty) return null; const base = m === 'pct' ? c.contribPct : c[m]; if (base == null) return null; return SHAPE[m].map((k) => Math.round(base * k * 100) / 100); }
  // Serie por granularidad del rango personalizado: reparto por días con mayor resto → la suma de cubos == total de compute() (en céntimos).
  function timeline(f, m) {
    const rg = range(f); if (!rg || !rg.ok || !rg.overlap) return null; const bs = buckets(rg, f.gran || 'dia'); if (!bs.length) return null;
    const rs = filter(f); if (!rs.length) return null; const tot = rs.reduce((a, r) => a + r[m === 'pct' ? 'neto' : m], 0);
    if (m === 'pct') return null; const total = Math.round(tot * (rg.overlap / 30)), vals = alloc(total, bs.map((x) => x.days));
    return bs.map((x, i) => ({ from: x.from, to: x.to, days: x.days, value: m === 'uds' ? vals[i] : vals[i] / 100 }));
  }
  const api = { FUTURE, series, LINES, REGIONS, PERIODS, BASE, compute, weighted, rows, PRODUCTS, productsOf, range, buckets, timeline, setToday, windowDays, MET, alloc };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.D7C = api;
})(typeof self !== 'undefined' ? self : this);
