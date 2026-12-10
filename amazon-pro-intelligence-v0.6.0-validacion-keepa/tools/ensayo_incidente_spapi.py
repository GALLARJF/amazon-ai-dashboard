"""Ejercicio aislado del conector con emisor LWA y transporte ficticios."""
from datetime import datetime, timezone
from urllib.parse import parse_qs
from unittest.mock import patch

from backend.conectores100 import Conector, ConectorError, SERVICIOS


def main():
    def record(message):
        print(datetime.now(timezone.utc).isoformat(timespec="seconds"), message)

    client, secret, token = SERVICIOS["spapi"]["vars"]
    environment = {
        client: "ficticio-cliente",
        secret: "ficticio-secreto",
        token: "ficticio-anterior",
        SERVICIOS["spapi"]["live"]: "1",
    }
    connector = Conector("spapi", environment)
    issuer_accepts = {environment[token]}

    def issuer(_url, body, _headers):
        candidate = parse_qs(body.decode())["refresh_token"][0]
        if candidate not in issuer_accepts:
            raise ConectorError("credencial ficticia revocada")
        return {"access_token": "ficticio-transitorio"}

    def transport(_url, headers):
        assert headers["x-amz-access-token"] == "ficticio-transitorio"
        return {"payload": []}

    def read(enabled):
        params = {"asin": "B000TEST01", "marketplaceIds": "A1RKKUPIHCS9HS", "includedData": "summaries"}
        return connector.leer("catalog_item", params, habilitado=enabled, post=issuer, transport=transport)

    def expect_denial(enabled, message):
        try:
            read(enabled)
        except ConectorError as error:
            assert message in str(error)
        else:
            raise AssertionError("El conector aceptó una lectura que debía denegar")

    with patch("socket.socket.connect", side_effect=AssertionError("Sin conexiones de red")) as connect:
        assert read(True)["solo_lectura"]
        record("Detección: aviso inyectado de exposición de un refresh token ficticio.")
        record("Clasificación: crítica en el escenario; sin datos de Amazon en el ejercicio.")
        expect_denial(False, "conector no habilitado")
        issuer_accepts.clear()
        expect_denial(True, "revocada")
        record("Contención: conector deshabilitado y credencial antigua rechazada por el emisor ficticio.")
        record("Comunicación: se activaría la evaluación DPP en un incidente real; ejercicio sin envío.")
        environment[token] = "ficticio-nuevo"
        issuer_accepts.add(environment[token])
        assert read(True)["solo_lectura"]
        assert not connect.called
        record("PASS: lectura recuperada con la credencial ficticia nueva; cero conexiones externas.")


if __name__ == "__main__":
    main()
