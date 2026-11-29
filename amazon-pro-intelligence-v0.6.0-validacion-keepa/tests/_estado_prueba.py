"""Estado SINTÉTICO y reproducible del coordinador para las pruebas de entrega.
Redirige el coordinador a un directorio temporal con el fixture versionado; así las pruebas no dependen de AUTONOMIA/ (ignorado por git, estado operativo privado)
y nunca lo leen ni lo modifican. No se elimina ninguna comprobación: solo cambia el origen del estado."""
import os, shutil, tempfile
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "coordinador_estado_prueba.json")
def usar(C):
    d = tempfile.mkdtemp(prefix="aut_prueba_"); shutil.copy(FIX, os.path.join(d, "estado.json"))
    C.AUT = d; C.F_EST, C.F_REG, C.F_LIM, C.F_STOP, C.F_LOCK = (os.path.join(d, n) for n in ("estado.json", "registro.jsonl", "limites.json", "PARAR", "ciclo.lock"))
    return d
