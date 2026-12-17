"""AHT-PRO-014: ejecuta una prueba UI antigua (que usa chromium empaquetado de Playwright) con el Chrome del sistema, sin tocar la prueba.
Uso: python tests/ui_legacy_runner.py tests/ui_xxx_test.py"""
import os, runpy, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[1])))   # la raíz es la de la prueba que se ejecuta (permite comparar contra otro commit)
CHROME = os.environ.get("CHROME_BIN") or next((c for c in ("/usr/bin/google-chrome", "/usr/bin/chromium", r"C:\Program Files\Google\Chrome\Application\chrome.exe") if os.path.exists(c)), None)
from playwright.sync_api import sync_playwright as _sp
import playwright.sync_api as _api
from playwright.sync_api._generated import BrowserType as _BT
_orig = _BT.launch
def _launch(self, *a, **k):
    if CHROME and "executable_path" not in k: k["executable_path"] = CHROME
    k["args"] = list(k.get("args") or []) + ["--no-sandbox"]
    return _orig(self, *a, **k)
_BT.launch = _launch
target = os.path.abspath(sys.argv[1]); sys.argv = [target] + sys.argv[2:]
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
runpy.run_path(target, run_name="__main__")
