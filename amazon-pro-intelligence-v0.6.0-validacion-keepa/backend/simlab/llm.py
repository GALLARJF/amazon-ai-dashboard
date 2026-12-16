"""Interfaz OPCIONAL de modelo externo: definida, DESACTIVADA y sin cliente de red. Esta compilación no puede hacer llamadas: ni contrata ni gasta.
Una evaluación con LLM real exige autorización SEPARADA (cambio de código + variables + presupuesto), nunca activable solo por entorno."""
import os

KILL_SWITCH_VAR = "AMAZON_PRO_SIM_LLM_KILL"
ENABLED_BUILD = False   # constante de compilación: no hay implementación de red en este módulo


class ExternalAiDisabled(RuntimeError): pass


class Budget:
    def __init__(self, max_calls=0, max_eur=0.0): self.max_calls = max_calls; self.max_eur = max_eur; self.calls = 0; self.eur = 0.0
    def allow(self, est_eur=0.0):
        if os.environ.get(KILL_SWITCH_VAR) == "1": return False   # interruptor de parada: gana siempre
        return self.calls < self.max_calls and self.eur + est_eur <= self.max_eur


class ModelProvider:
    """Contrato que implementaría un proveedor real (no existe aquí)."""
    name = "interfaz"
    def propose(self, context): raise NotImplementedError


class DisabledModel(ModelProvider):
    name = "ia-externa-DESACTIVADA"
    def __init__(self, budget=None): self.budget = budget or Budget(0, 0.0); self.calls = 0
    def propose(self, context): raise ExternalAiDisabled("IA externa desactivada: 0 llamadas, 0 coste")


def provider():
    """Siempre el modelo desactivado en esta compilación (aunque se pidan variables de entorno)."""
    return DisabledModel()


def status():
    return {"external_ai": "DESACTIVADA", "calls": 0, "cost_eur": 0.0, "kill_switch": os.environ.get(KILL_SWITCH_VAR) == "1", "build_enabled": ENABLED_BUILD,
            "agents": "reglas deterministas (no son IA); las simulaciones de agente NO evalúan un LLM real"}
