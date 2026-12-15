"""Genera la clave maestra de custodia de factores TOTP (AMAZON_PRO_SEED_KEY) para el OPERADOR.
Se imprime SOLO en el terminal local; no se escribe en ficheros. Guárdala en el gestor de secretos del proveedor y en una copia offline SEPARADA de la base de datos y de sus respaldos.
Rotación: antepón la versión nueva ("v2:...,v1:...") y reinicia; después ejecuta la rotación (ver docs/ONBOARDING_004.md) y retira la antigua."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend.identidad import generar_clave
if __name__ == "__main__":
    v = sys.argv[1] if len(sys.argv) > 1 else "v1"
    print(v + generar_clave()[2:])
