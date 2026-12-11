"""Manual drill: sends ONE clearly marked [SIMULACRO] e-mail to ONE configured recipient.

Never run from the hosted service. Without --confirmar-envio it only prints the message
header that would be sent (dry run) and opens no network connection.
"""
import argparse
import os
import sys
import time

from backend import security_monitor as mon


def run(argv, environ=None, smtp_factory=None, out=print):
    env = os.environ if environ is None else environ
    reason = mon.send_forbidden_reason(env)   # first of all, whatever else is (in)complete or contradictory
    if reason:
        raise SystemExit(f"rechazado: el simulacro no se ejecuta en entornos {reason}")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--to", required=True, help="un único destinatario configurado en AMAZON_PRO_ALERT_TO_n")
    parser.add_argument("--confirmar-envio", action="store_true", help="sin esta opción no se envía nada")
    args = parser.parse_args(argv)
    env = dict(env, AMAZON_PRO_ALERT_MODE="smtp")
    try:
        config = mon.smtp_config(env)
    except mon.ConfigError as error:
        raise SystemExit(f"rechazado: {error}") from None
    if "," in args.to or args.to not in config["recipients"]:
        raise SystemExit("rechazado: se exige un único destinatario ya configurado")
    now = time.time()
    message = mon.build_message(sender=config["sender"], destination=args.to, alert_id=int(now),
                                rule="simulacro", severity="simulacro", simulacro=True, now=now)
    out(f"Asunto: {message['Subject']}")
    out(f"Message-ID: {message['Message-ID']}")
    if not args.confirmar_envio:
        out("SIMULACIÓN EN SECO: no se ha enviado ningún correo (falta --confirmar-envio).")
        return {"sent": False, "message_id": message["Message-ID"]}
    mon.deliver(message, config, smtp_factory=smtp_factory)
    out("Enviado 1 mensaje de simulacro.")
    return {"sent": True, "message_id": message["Message-ID"]}


if __name__ == "__main__":
    run(sys.argv[1:])
