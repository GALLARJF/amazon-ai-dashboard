"""Bound password verification and retain attempt limits for one process."""
from threading import Lock
from time import monotonic


class LoginLimit:
    window = 60
    per_account = 5
    per_process = 120
    concurrency = 3

    def __init__(self):
        self.lock = Lock()
        self.attempts = []
        self.active = 0

    def acquire(self, username):
        with self.lock:
            now = monotonic()
            self.attempts = [(at, name) for at, name in self.attempts if now - at < self.window]
            if self.active >= self.concurrency or len(self.attempts) >= self.per_process:
                return False
            if sum(name == username for _, name in self.attempts) >= self.per_account:
                return False
            self.attempts.append((now, username))
            self.active += 1
            return True

    def release(self):
        with self.lock:
            self.active -= 1
