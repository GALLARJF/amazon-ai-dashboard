"""Guarda de red para los ensayos (se activa con PYTHONPATH=tests/_sin_red): cualquier conexión a una dirección que no sea loopback/AF_UNIX lanza ConnectionRefusedError.
Se carga en el proceso y en los subprocesos Python (heredan PYTHONPATH). No sustituye al cortafuegos del CI: es una segunda capa, válida también en Windows."""
import ipaddress, socket

_real_connect, _real_connect_ex, _real_sendto, _real_getaddrinfo = socket.socket.connect, socket.socket.connect_ex, socket.socket.sendto, socket.getaddrinfo


def _es_local(addr):
    if isinstance(addr, (str, bytes)): return True   # AF_UNIX
    host = addr[0]
    if host in ("", "localhost", "ip6-localhost"): return True
    try: return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError: return False


def _vigilar(fn):
    def w(self, addr, *a, **k):
        if not _es_local(addr):
            raise ConnectionRefusedError("conexión externa bloqueada por la guarda de ensayos (destino no loopback)")
        return fn(self, addr, *a, **k)
    return w


def _sendto(self, data, *a):
    if len(a) >= 1 and not _es_local(a[-1]): raise ConnectionRefusedError("envío externo bloqueado por la guarda de ensayos")
    return _real_sendto(self, data, *a)


def _getaddrinfo(host, *a, **k):
    if isinstance(host, str) and host not in ("", "localhost", "ip6-localhost") and not _es_local((host,)):
        raise socket.gaierror("resolución externa bloqueada por la guarda de ensayos")
    return _real_getaddrinfo(host, *a, **k)


socket.socket.connect = _vigilar(_real_connect); socket.socket.connect_ex = _vigilar(_real_connect_ex); socket.socket.sendto = _sendto; socket.getaddrinfo = _getaddrinfo
