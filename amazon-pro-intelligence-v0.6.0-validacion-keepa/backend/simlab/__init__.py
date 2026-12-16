"""AMAZON PRO SIMULATION LAB (AHT-PRO-013 · M3/M4).

Laboratorio LOCAL y SINTÉTICO para probar agentes y reglas sin tocar Amazon. Garantías (verificadas en tests/simlab_013_test.py):
  · sin credenciales, sin red, sin endpoints reales, sin base de datos de la aplicación ni datos de la demo del dashboard;
  · modo SIMULACIÓN separado y FAIL-CLOSED (guard.py): arranque + ejecución; nunca coexiste con STAGING/cloud/claves/IA externa;
  · determinista: misma semilla ⇒ mismos datos, errores, alertas y métricas (reloj controlable, sin time.time());
  · los adaptadores IMITAN contratos documentados (CONTRACTS) con un subconjunto de campos: es una APROXIMACIÓN, no el comportamiento real de Amazon;
  · los competidores son un feed SIMULADO aparte: SP-API no los proporciona y aquí no se finge que lo haga;
  · los agentes son REGLAS DETERMINISTAS (no IA); la interfaz de modelo externo existe pero está desactivada (llm.py).
"""
LAB_VERSION = "013.1"
