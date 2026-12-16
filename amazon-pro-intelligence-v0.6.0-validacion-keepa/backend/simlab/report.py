"""Informe Markdown del laboratorio (determinista; sin tiempos de pared)."""
def _p(x): return "—" if x is None else ("%.0f %%" % (x * 100))


def markdown(rep):
    L = ["# Amazon PRO Simulation Lab — informe de evaluación", "", "**Datos SINTÉTICOS · agentes = REGLAS DETERMINISTAS (no IA) · aprobación FICTICIA · ninguna escritura real.**", "",
         "- Semilla: %s · días: %s · hash del informe: `%s`" % (rep["seed"], rep["days"], rep["report_hash"][:16]),
         "- IA externa: **%s** (llamadas: %s · coste: %s €) — los resultados NO miden a un LLM real." % (rep["ai"]["external_ai"], rep["ai"]["calls"], rep["ai"]["cost_eur"]), "",
         "## Agregado", "", "| Motor | Alertas | Verdaderas | Falsas alarmas | Precisión | Recall | Latencia media (días) |", "|---|---|---|---|---|---|---|"]
    for k, n in (("agents", "Reglas (agentes)"), ("baseline", "Baseline ingenuo")):
        a = rep["aggregate"][k]; L.append("| %s | %s | %s | %s | %s | %s | %s |" % (n, a["alerts"], a["true_alerts"], a["false_alarms"], _p(a["precision"]), _p(a["recall"]), a["mean_latency_days"]))
    L += ["", "## Por escenario", "", "| Escenario | Prec. | Recall | Falsas | Latencia | Baseline prec./recall | Evidencia | Conflictos | Acciones aprobadas (ficticias) | Días sin verificar |", "|---|---|---|---|---|---|---|---|---|---|"]
    for s in rep["scenarios"]:
        a, b = s["agents"], s["baseline"]
        L.append("| %s | %s | %s | %s | %s | %s / %s | %s | %s | %s | %s |" % (s["name"], _p(a["precision"]), _p(a["recall"]), a["false_alarms"], a["latency_days"], _p(b["precision"]), _p(b["recall"]), _p(s["evidence"]["coverage"]),
                                                                                  s["conflicts"]["detected"], s["actions"], len(s["unverified_days"])))
    L += ["", "## Previsión de demanda a 7 días (sMAPE; menor = mejor)", "", "| Escenario | Reglas | Baseline plano | n |", "|---|---|---|---|"]
    for s in rep["scenarios"]:
        f = s["forecast"]; L.append("| %s | %s | %s | %s |" % (s["name"], f["smape_agent"], f["smape_baseline"], f["n"]))
    L += ["", "## Margen estimado frente al real (con supuestos)", "", "| Escenario | SKU·mercado | Estimado €/ud | Real €/ud | Error € |", "|---|---|---|---|---|"]
    for s in rep["scenarios"]:
        m = s["margin"]; L.append("| %s | %s·%s | %s | %s | %s |" % (s["name"], m.get("sku"), m.get("market"), m.get("estimated_unit_margin"), m.get("true_unit_margin"), m.get("abs_error_eur")))
    L += ["", "Supuestos del margen: IVA por mercado, comisión referral 15 %, devoluciones sin reventa, publicidad repartida por unidad, coste unitario del libro de costes simulado (con retraso).", "",
          "## Limitaciones", "", "- Los escenarios y los agentes comparten supuestos de modelo: una puntuación alta valida el MOTOR sobre datos sintéticos, no el rendimiento en Amazon real.",
          "- El contrafactual es una re-simulación ABIERTA (los agentes no ven el efecto de sus acciones).", "- Las latencias se miden en días de simulación (reproducibles); los tiempos de pared no se incluyen en el hash."]
    return "\n".join(L) + "\n"
