"""Functional checks with synthetic credentials and a disposable database."""
import contextlib
import http.client
import io
import json
import os
from pathlib import Path
import sys
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(
    AMAZON_PRO_STAGING="1",
    AMAZON_PRO_PUBLIC_HOST="demo.example.com",
    AMAZON_PRO_SEED_VIEWERS="audit_test",
    AMAZON_PRO_PASSWORD_AUDIT_TEST="synthetic-viewer-password",
)

import server
from backend.login_limit import LoginLimit


def verify_catalog_scope():
    cases = (
        ("finance_transactions", {}),
        ("participations", {}),
        ("catalog_search", {"identifiers": "B000TEST01"}),
        ("catalog_item", {"asin": "B000TEST99"}),
        ("catalog_item", {"asin": ["B000TEST01"]}),
    )
    with patch.dict(os.environ, {"AMAZON_PRO_SPAPI_OWN_ASINS": ""}):
        with patch.object(server.C, "Conector", side_effect=AssertionError("sin llamada externa")):
            try:
                server.amazon_leer("sp-api", "catalog_item", {"asin": "B000TEST01"})
            except server.Blocked:
                pass
            else:
                raise AssertionError("El catálogo sin ASIN autorizados debe permanecer cerrado")
    with patch.dict(os.environ, {"AMAZON_PRO_SPAPI_OWN_ASINS": "B000TEST01"}):
        with patch.object(server.C, "Conector") as connector:
            for operation, params in cases:
                try:
                    server.amazon_leer("sp-api", operation, params)
                except server.Blocked:
                    continue
                raise AssertionError(f"Se permitió una consulta fuera del catálogo: {operation}")
            assert server.run_test("sp-api") == (False, "SIN_PRUEBA")
            connector.assert_not_called()
            server.amazon_leer("sp-api", "catalog_item", {
                "asin": "B000TEST01", "marketplaceIds": "otro", "includedData": "attributes",
            })
            assert connector.return_value.leer.call_args.args == (
                "catalog_item",
                {"asin": "B000TEST01", "marketplaceIds": "A1RKKUPIHCS9HS", "includedData": "summaries"},
            )


def main():
    verify_catalog_scope()

    limit = LoginLimit()
    assert all(limit.acquire(str(i)) for i in range(limit.concurrency))
    assert not limit.acquire("overflow")
    for _ in range(limit.concurrency):
        limit.release()
    limit = LoginLimit()
    for i in range(limit.per_process):
        assert limit.acquire(str(i))
        limit.release()
    assert not limit.acquire("overflow")

    with server.make_server(0, db_path=":memory:", admin_password="synthetic-admin-password") as app:
        worker = threading.Thread(target=app.serve_forever)
        worker.start()
        cookie = None

        def request(path, data=None, headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", app.server_port, timeout=5)
            opts = {"Host": "demo.example.com", "X-Forwarded-Proto": "https"}
            if cookie:
                opts["Cookie"] = cookie
            if data is not None:
                opts["Content-Type"] = "application/json"
            opts.update(headers or {})
            try:
                conn.request("GET" if data is None else "POST", path,
                             None if data is None else json.dumps(data), opts)
                response = conn.getresponse()
                return response.status, dict(response.getheaders()), json.loads(response.read())
            finally:
                conn.close()

        try:
            assert request("/api/accounts")[0] == 401
            assert request("/api/accounts", headers={"X-Forwarded-Proto": "http"})[0] == 403
            assert request("/api/accounts", headers={"Host": "different.example.com"})[0] == 403
            assert request("/api/login", {"username": "admin", "password": "x"},
                           {"Origin": "https://different.example.com"})[0] == 403
            for name in ("admin", "Admin", "ADMIN", "AdMin", "aDMIN"):
                assert request("/api/login", {"username": name, "password": "wrong"})[0] == 401
            assert request("/api/login", {"username": "admin", "password": "wrong"})[0] == 429
            status, headers, body = request("/api/login", {"username": "audit_test", "password": "synthetic-viewer-password"})
            assert status == 200 and body["role"] == "viewer"
            assert all(flag in headers["Set-Cookie"] for flag in ("Secure", "HttpOnly", "SameSite=Strict"))
            assert headers["Strict-Transport-Security"] == "max-age=31536000"
            cookie = headers["Set-Cookie"].split(";", 1)[0]
            assert request("/api/accounts")[0] == 200
            for path in ("/api/audit", "/api/ai/calls", "/api/keepa/ledger", "/api/v07/respaldo", "/api/amazon/read"):
                assert request(path)[0] == 403, path
            assert request("/api/records", {})[0] == 403
            assert request("/api/logout", {})[0] == 403
            assert request("/api/logout", {}, {"X-CSRF-Token": body["csrf"]})[0] == 200
            assert request("/api/accounts")[0] == 401
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                assert request("/healthz?marker=synthetic-sensitive-value")[0] == 200
            assert json.loads(output.getvalue()) == {"event": "http.request", "method": "GET", "status": 200}
        finally:
            app.shutdown()
            worker.join()
    print("PASS SP-API: autenticación, límites, roles, cookies, CSRF y logs")


if __name__ == "__main__":
    main()
