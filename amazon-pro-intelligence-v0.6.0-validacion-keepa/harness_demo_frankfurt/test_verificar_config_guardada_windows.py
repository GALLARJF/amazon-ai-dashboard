import base64, json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verificar_config_guardada_windows as V
K32 = lambda c: base64.b32encode((c * 20).encode()[:20]).decode()
SEED_N = "v1:" + base64.b64encode(b"N" * 32).decode(); SEED_O = "v1:" + base64.b64encode(b"O" * 32).decode()
MFA_N = json.dumps({"admin": K32("n")}); MFA_O = json.dumps({"admin": K32("o")})
ORIG = {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_BIND": "0.0.0.0", "AMAZON_PRO_PUBLIC_HOST": "demo-ficticio.onrender.com", "AMAZON_PRO_DB": "/data/demo/amazon_pro.db", "AMAZON_PRO_BACKUP_DIR": "/data/demo/backups",
        "AMAZON_PRO_BACKUP_HOURS": "24", "AMAZON_PRO_SPAPI_OWN_ASINS": "", "AMAZON_PRO_ADMIN_PASSWORD": "PassOriginalFicticia#1", "AMAZON_PRO_MFA_CONFIG": MFA_O, "AMAZON_PRO_SEED_KEY": SEED_O}
NUEVO = {"AMAZON_PRO_ADMIN_PASSWORD": "PassNuevaFicticia#2", "AMAZON_PRO_MFA_CONFIG": MFA_N, "AMAZON_PRO_SEED_KEY": SEED_N}
def buena():
    g = {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_BIND": "0.0.0.0", "AMAZON_PRO_PUBLIC_HOST": "demo-ficticio.onrender.com", "AMAZON_PRO_DB": "/data/demo-pro020/amazon_pro_demo.db", "AMAZON_PRO_BACKUP_DIR": "/data/demo-pro020/backups",
         "AMAZON_PRO_BACKUP_HOURS": "24", "AMAZON_PRO_AI_ENABLE": "0", "AMAZON_PRO_KEEPA_ENABLE": "0", "AMAZON_PRO_NO_WORKER": "1", "AMAZON_PRO_ONBOARDING": "1", "AMAZON_PRO_CONNECTORS": "", "AMAZON_PRO_SPAPI_OWN_ASINS": "",
         "AMAZON_PRO_INVENTARIO_PERSISTENTE": "1", "AMAZON_PRO_INVENTARIO_DB": "/data/demo-pro020/inventario020.db"}; g.update(NUEVO); return g
def env(d): return "\r\n".join("%s=%s" % kv for kv in d.items())
def run(g=None, err=(), host=None, orig=ORIG, nuevo=NUEVO): return V.verificar(buena() if g is None else g, list(err), orig, nuevo, host)
def fallos(r): return {i for i, e, _ in r if e == "FAIL"}
def pend(r): return {i for i, e, _ in r if e == "PENDIENTE"}
class T(unittest.TestCase):
    def test_17_nombres(self): self.assertEqual(len(V.ESPERADAS), 17); self.assertEqual(len(set(V.ESPERADAS)), 17)
    def test_ok(self): r = run(); self.assertEqual(fallos(r), set()); self.assertEqual(pend(r), set())
    def test_ok_via_texto_crlf(self): g, e = V.parsear_env(env(buena())); self.assertEqual(e, []); self.assertEqual(fallos(run(g, e)), set())
    def test_comillas_y_comentarios(self): g, e = V.parsear_env('# c\n\nexport A_B="x"\nC=\'y\'\n'); self.assertEqual((g, e), ({"A_B": "x", "C": "y"}, []))
    def test_duplicada(self): g, e = V.parsear_env(env(buena()) + "\nAMAZON_PRO_STAGING=0"); self.assertIn("DUPLICADA_AMAZON_PRO_STAGING", e); self.assertIn("formato.sin_errores_de_parseo", fallos(run(g, e)))
    def test_linea_sin_igual(self): g, e = V.parsear_env("AMAZON_PRO_STAGING 1"); self.assertEqual(e, ["LINEA_1_SIN_IGUAL"])
    def test_nombre_invalido(self): g, e = V.parsear_env("amazon-pro=1"); self.assertEqual(e, ["LINEA_1_NOMBRE_INVALIDO"])
    def test_falta_variable(self): g = buena(); del g["AMAZON_PRO_SEED_KEY"]; self.assertIn("nombres.17_esperados_sin_faltas", fallos(run(g)))
    def test_variable_extra(self): g = buena(); g["AMAZON_PRO_LIVE_SPAPI"] = "1"; self.assertIn("nombres.sin_extras", fallos(run(g)))
    def test_ruta_antigua(self): g = buena(); g["AMAZON_PRO_DB"] = "/data/demo/amazon_pro.db"; f = fallos(run(g)); self.assertTrue({"rutas.AMAZON_PRO_DB", "rutas.ninguna_ruta_antigua"} <= f)
    def test_backup_antiguo(self): g = buena(); g["AMAZON_PRO_BACKUP_DIR"] = "/data/demo/backups"; self.assertIn("rutas.ninguna_ruta_antigua", fallos(run(g)))
    def test_inventario_en_raiz_antigua(self): g = buena(); g["AMAZON_PRO_INVENTARIO_DB"] = "/data/demo/inventario020.db"; self.assertIn("rutas.ninguna_ruta_antigua", fallos(run(g)))
    def test_conectores_no_vacios(self): g = buena(); g["AMAZON_PRO_CONNECTORS"] = "keepa"; self.assertIn("aislamiento.CONNECTORS_vacio_o_ausente", fallos(run(g)))
    def test_flags(self):
        for k, v in (("AMAZON_PRO_STAGING", "0"), ("AMAZON_PRO_ONBOARDING", "0"), ("AMAZON_PRO_AI_ENABLE", "1"), ("AMAZON_PRO_KEEPA_ENABLE", "1"), ("AMAZON_PRO_NO_WORKER", "0"), ("AMAZON_PRO_INVENTARIO_PERSISTENTE", "0")):
            g = buena(); g[k] = v; self.assertIn("flags." + k, fallos(run(g)), k)
    def test_credencial_incorrecta(self): g = buena(); g["AMAZON_PRO_ADMIN_PASSWORD"] = "OtraFicticia#3"; self.assertIn("secretos.AMAZON_PRO_ADMIN_PASSWORD_igual_a_nuevo", fallos(run(g)))
    def test_credencial_original_reutilizada(self): g = buena(); g["AMAZON_PRO_ADMIN_PASSWORD"] = ORIG["AMAZON_PRO_ADMIN_PASSWORD"]; f = fallos(run(g)); self.assertTrue({"secretos.AMAZON_PRO_ADMIN_PASSWORD_igual_a_nuevo", "secretos.AMAZON_PRO_ADMIN_PASSWORD_distinto_de_original"} <= f)
    def test_seed_original_reutilizada(self): g = buena(); g["AMAZON_PRO_SEED_KEY"] = SEED_O; self.assertIn("secretos.AMAZON_PRO_SEED_KEY_distinto_de_original", fallos(run(g)))
    def test_seed_formato(self): g = buena(); g["AMAZON_PRO_SEED_KEY"] = "v1:corta"; self.assertIn("secretos.SEED_KEY_formato", fallos(run(g)))
    def test_mfa_formato(self): g = buena(); g["AMAZON_PRO_MFA_CONFIG"] = "{no json"; self.assertIn("secretos.MFA_CONFIG_formato", fallos(run(g)))
    def test_host_distinto(self): self.assertIn("host.PUBLIC_HOST_valido", fallos(run(host="otro.onrender.com")))
    def test_host_invalido(self): g = buena(); g["AMAZON_PRO_PUBLIC_HOST"] = "no es host"; self.assertIn("host.PUBLIC_HOST_valido", fallos(run(g)))
    def test_preservar_backup_hours(self): g = buena(); g["AMAZON_PRO_BACKUP_HOURS"] = "1"; self.assertIn("preservar.AMAZON_PRO_BACKUP_HOURS", fallos(run(g)))
    def test_preservar_spapi_own_asins(self): g = buena(); g["AMAZON_PRO_SPAPI_OWN_ASINS"] = "B0XXXXXXXX"; self.assertIn("preservar.AMAZON_PRO_SPAPI_OWN_ASINS", fallos(run(g)))
    def test_original_incompleto_es_pendiente(self): o = {k: v for k, v in ORIG.items() if k != "AMAZON_PRO_BACKUP_HOURS"}; self.assertIn("preservar.AMAZON_PRO_BACKUP_HOURS", pend(run(orig=o)))
    def test_nuevo_incompleto_es_pendiente(self): n = {k: v for k, v in NUEVO.items() if k != "AMAZON_PRO_SEED_KEY"}; self.assertIn("secretos.AMAZON_PRO_SEED_KEY_igual_a_nuevo", pend(run(nuevo=n)))
    def _ejecutar(self, clip, falla=False, limpia=True):
        llamadas = []
        def leer_clip():
            if falla: raise RuntimeError("X")
            return clip
        dp = {"O": env(ORIG), "N": env(NUEVO)}
        ok, res, lim = V.ejecutar("O", "N", None, V.RAIZ_POR_DEFECTO, leer_clip, lambda: (llamadas.append(1), limpia)[1], lambda ruta: dp[ruta])
        return ok, res, llamadas
    def test_ejecutar_ok_y_limpia(self): ok, res, ll = self._ejecutar(env(buena())); self.assertTrue(ok, [x for x in res if x[1] != "PASS"]); self.assertEqual(ll, [1])
    def test_limpia_aun_si_lectura_falla(self): ok, res, ll = self._ejecutar("", falla=True); self.assertFalse(ok); self.assertEqual(ll, [1])
    def test_limpia_aun_si_verificacion_falla(self): g = buena(); g["AMAZON_PRO_DB"] = "/data/demo/amazon_pro.db"; ok, res, ll = self._ejecutar(env(g)); self.assertFalse(ok); self.assertEqual(ll, [1])
    def test_fallo_de_limpieza_es_fail(self): ok, res, ll = self._ejecutar(env(buena()), limpia=False); self.assertFalse(ok); self.assertIn(("portapapeles.limpiado", "FAIL"), [(i, e) for i, e, _ in res])
    def test_salida_no_contiene_valores(self):
        g = buena(); g["AMAZON_PRO_ADMIN_PASSWORD"] = "ValorSecretoFicticio#9"; g["AMAZON_PRO_DB"] = "/ruta/secreta/ficticia.db"
        ok, res, _ = self._ejecutar(env(g)); salida = json.dumps(res)
        for v in ("ValorSecretoFicticio#9", "/ruta/secreta/ficticia.db", SEED_N, SEED_O, MFA_N, MFA_O, NUEVO["AMAZON_PRO_ADMIN_PASSWORD"], ORIG["AMAZON_PRO_ADMIN_PASSWORD"]): self.assertNotIn(v, salida)
    def test_errores_de_parseo_sin_valores(self): g, e = V.parsear_env("CLAVE_SECRETA_FICTICIA\nAMAZON_PRO_X=Valor#1\nAMAZON_PRO_X=Valor#2"); self.assertNotIn("Valor", json.dumps(e)); self.assertNotIn("CLAVE_SECRETA_FICTICIA", json.dumps(e))
if __name__ == "__main__": unittest.main(verbosity=1)
