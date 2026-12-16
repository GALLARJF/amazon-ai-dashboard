"""Libro de acciones SIMULADAS, aislado: nunca escribe en Amazon ni en la base de datos. Aprobación FICTICIA con roles (admin/approver aprueban; viewer no). Idempotente por clave.
Cada entrada guarda la cadena de trazabilidad: dato → diagnóstico → propuesta → aprobación ficticia → resultado contrafactual (lo rellena el evaluador)."""
import hashlib, json

ROLES_QUE_APRUEBAN = ("admin", "approver")
USUARIOS_SIM = {"sim-admin": "admin", "sim-approver": "approver", "sim-viewer": "viewer"}
TIPOS = ("price_change", "ads_budget", "restock")


class LedgerError(Exception): pass


class Ledger:
    def __init__(self): self.entries = []; self._keys = {}; self.rejected = []
    def key(self, finding_id, proposal): return hashlib.sha256(json.dumps([finding_id, proposal["type"], proposal["params"]], sort_keys=True).encode()).hexdigest()[:20]
    def submit(self, finding, proposal, user, day):
        """Aplica en el libro SIMULADO si y solo si hay aprobación ficticia de un rol autorizado. Idempotente."""
        k = self.key(finding["id"], proposal)
        role = USUARIOS_SIM.get(user)
        if proposal["type"] not in TIPOS: self.rejected.append({"key": k, "why": "tipo de acción no permitido", "user": user}); raise LedgerError("tipo no permitido")
        if role not in ROLES_QUE_APRUEBAN: self.rejected.append({"key": k, "why": "rol sin permiso de aprobar", "user": user, "role": role}); raise LedgerError("rol sin permiso")
        if k in self._keys: return self._keys[k]   # idempotencia: no se duplica
        e = {"id": "act-%03d" % (len(self.entries) + 1), "key": k, "finding_id": finding["id"], "day": day, "action": {"type": proposal["type"], "sku": finding["sku"], "market": finding["market"], **proposal["params"]},
             "approval": {"user": user, "role": role, "fictitious": True, "day": day}, "sandbox_only": True, "real_write": False, "counterfactual": None}
        self.entries.append(e); self._keys[k] = e; return e
    def actions(self): return [dict(e["action"]) for e in self.entries]
