"""Utilidades E2E (navegador real): servidor real de la app + proxy local mínimo que añade X-Forwarded-Proto/Host (lo que haría Render); 127.0.0.1 → cookie Secure aceptada por Chrome en localhost."""
import http.client, http.server, os, socket, threading
def puerto():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
def proxy(destino, host="demo.example.com"):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *a): pass
        def _f(self):
            n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n) if n else None
            h = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "connection", "accept-encoding")}; h["Host"] = host; h["X-Forwarded-Proto"] = "https"
            if "Origin" in h: h["Origin"] = "https://" + host
            if "Referer" in h: h["Referer"] = "https://" + host + "/"
            c = http.client.HTTPConnection("127.0.0.1", destino, timeout=30)
            try:
                c.request(self.command, self.path, body, h); r = c.getresponse(); d = r.read()
                self.send_response(r.status)
                for k, v in r.getheaders():
                    if k.lower() not in ("transfer-encoding", "connection", "content-length"): self.send_header(k, v)
                self.send_header("Content-Length", str(len(d))); self.end_headers()
                if self.command != "HEAD": self.wfile.write(d)
            finally: c.close()
        do_GET = do_POST = do_HEAD = _f
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv
