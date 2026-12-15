"""Genera, EN EL DISPOSITIVO DEL TITULAR, una contraseña robusta y un factor TOTP exclusivos para su usuario. Solo biblioteca estándar; no usa red ni escribe ficheros.
Se imprimen en pantalla UNA vez: el titular los pasa al operador del servicio por un canal privado (gestor de contraseñas compartido, en persona), no por chat ni por GitHub.
La aplicación no ofrece autoservicio de contraseña ni de TOTP: ambos viven en variables de entorno del servicio (AMAZON_PRO_PASSWORD_<USUARIO>, AMAZON_PRO_MFA_CONFIG).
Uso: python generar_credenciales_titular.py <usuario>     (usuario: letras, cifras y _, sin empezar por cifra)"""
import base64, secrets, string, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__))))
from backend import auth_policy as AUTH

def contrasena(usuario, n=20):
    alfabeto = string.ascii_letters + string.digits + "-_.!@#%+="
    while True:
        p = "".join(secrets.choice(alfabeto) for _ in range(n))
        if AUTH.password_allowed(usuario, p): return p

def factor():
    return base64.b32encode(secrets.token_bytes(20)).decode()   # 160 bits → 32 caracteres Base32, el formato exacto que exige AMAZON_PRO_MFA_CONFIG

def main(argv):
    if len(argv) != 2 or not argv[1].isidentifier() or len(argv[1]) > 64:
        print(__doc__.split("Uso:")[1].strip()); return 2
    u = argv[1]; p = contrasena(u); f = factor(); AUTH.load_factors('{"%s":"%s"}' % (u, f))   # comprueba que el servidor lo aceptará
    print("Usuario:                 ", u)
    print("Contraseña (20 car.):    ", p)
    print("Clave TOTP (Base32):     ", f)
    print("Para el móvil (manual):  ", " ".join(f[i:i + 4] for i in range(0, 32, 4)), "  (tipo: basado en tiempo, SHA-1, 6 dígitos, 30 s)")
    print("\nIntroduzca la clave en Google Authenticator u otra app TOTP: «Introducir clave de configuración». Entregue estos valores SOLO al operador, por canal privado, y cierre esta ventana.")
    return 0

if __name__ == "__main__": sys.exit(main(sys.argv))
