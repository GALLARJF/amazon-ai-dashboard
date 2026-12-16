"""Reloj de simulación CONTROLABLE: nunca lee la hora real. Las esperas (backoff, retardos de API) avanzan este reloj, no duermen."""
DAY = 86400
EPOCH = 1_767_225_600   # 2026-01-01T00:00:00Z (día 0 de la simulación)


class SimClock:
    def __init__(self, day=0.0): self.t = EPOCH + day * DAY
    def now(self): return self.t
    def day(self): return int((self.t - EPOCH) // DAY)
    def set_day(self, d): self.t = EPOCH + d * DAY
    def advance(self, seconds): self.t += seconds
    def sleep(self, seconds): self.t += seconds
    def iso(self, t=None):
        import datetime
        return datetime.datetime.fromtimestamp(self.t if t is None else t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
