import base64, json, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import verificar_config_guardada_windows as V
K32 = lambda c: base64.b32encode((c * 20).encode()[:20]).decode()
SEED_N = "v1:" + base64.b64encode(b"N" * 32).decode(); SEED_O = "v1:" + base64.b64encode(b"O" * 32).decode()
MFA_N = json.dumps({"admin": K32("n")}); MFA_O = json.dumps({"admin": K32("o")})
MFA_N_B32 = K32("n")
ORIG = {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_BIND": "0.0.0.0", "AMAZON_PRO_DB": "/data/demo/amazon_pro.db", "AMAZON_PRO_BACKUP_DIR": "/data/demo/backups", "AMAZON_PRO_BACKUP_HOURS": "24", "AMAZON_PRO_AI_ENABLE": "0",
        "AMAZON_PRO_KEEPA_ENABLE": "0", "AMAZON_PRO_NO_WORKER": "1", "AMAZON_PRO_ONBOARDING": "1", "AMAZON_PRO_CONNECTORS": "", "AMAZON_PRO_SPAPI_OWN_ASINS": "", "AMAZON_PRO_ADMIN_PASSWORD": "PassOriginalFicticia#1", "AMAZON_PRO_MFA_CONFIG": MFA_O, "AMAZON_PRO_SEED_KEY": SEED_O}
HOST = "demo-ficticio.onrender.com"
NUEVO_JSON = json.dumps({"password": "PassNuevaFicticia#2", "mfa": MFA_N_B32, "seed": SEED_N})
NUEVO = {"AMAZON_PRO_ADMIN_PASSWORD": "PassNuevaFicticia#2", "AMAZON_PRO_MFA_CONFIG": json.dumps({"admin": MFA_N_B32}, separators=(",", ":")), "AMAZON_PRO_SEED_KEY": SEED_N}
def buena():
    g = {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_BIND": "0.0.0.0", "AMAZON_PRO_PUBLIC_HOST": "demo-ficticio.onrender.com", "AMAZON_PRO_DB": "/data/demo-pro020/amazon_pro_demo.db", "AMAZON_PRO_BACKUP_DIR": "/data/demo-pro020/backups",
         "AMAZON_PRO_BACKUP_HOURS": "24", "AMAZON_PRO_AI_ENABLE": "0", "AMAZON_PRO_KEEPA_ENABLE": "0", "AMAZON_PRO_NO_WORKER": "1", "AMAZON_PRO_ONBOARDING": "1", "AMAZON_PRO_CONNECTORS": "", "AMAZON_PRO_SPAPI_OWN_ASINS": "",
         "AMAZON_PRO_INVENTARIO_PERSISTENTE": "1", "AMAZON_PRO_INVENTARIO_DB": "/data/demo-pro020/inventario020.db"}; g.update(NUEVO); return g
def env(d): return "\r\n".join("%s=%s" % kv for kv in d.items())
def run(g=None, err=(), host=HOST, orig=ORIG, nuevo=NUEVO): return V.verificar(buena() if g is None else g, list(err), orig, nuevo, host)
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
    def test_variable_extra(self): g = buena(); g["AMAZON_PRO_LIVE_SPAPI"] = "1"; self.assertIn("nombres.sin_extras", fallos(run(g))); self.assertNotIn("LIVE_SPAPI", json.dumps(run(g)))
    def test_conectores_ausente_falla(self): g = buena(); del g["AMAZON_PRO_CONNECTORS"]; self.assertTrue({"aislamiento.CONNECTORS_presente_y_vacio", "nombres.17_esperados_sin_faltas"} <= fallos(run(g)))
    def test_ruta_antigua(self): g = buena(); g["AMAZON_PRO_DB"] = "/data/demo/amazon_pro.db"; f = fallos(run(g)); self.assertTrue({"rutas.AMAZON_PRO_DB", "rutas.ninguna_ruta_antigua"} <= f)
    def test_backup_antiguo(self): g = buena(); g["AMAZON_PRO_BACKUP_DIR"] = "/data/demo/backups"; self.assertIn("rutas.ninguna_ruta_antigua", fallos(run(g)))
    def test_inventario_en_raiz_antigua(self): g = buena(); g["AMAZON_PRO_INVENTARIO_DB"] = "/data/demo/inventario020.db"; self.assertIn("rutas.ninguna_ruta_antigua", fallos(run(g)))
    def test_conectores_no_vacios(self): g = buena(); g["AMAZON_PRO_CONNECTORS"] = "keepa"; self.assertIn("aislamiento.CONNECTORS_presente_y_vacio", fallos(run(g)))
    def test_flags(self):
        for k, v in (("AMAZON_PRO_STAGING", "0"), ("AMAZON_PRO_ONBOARDING", "0"), ("AMAZON_PRO_AI_ENABLE", "1"), ("AMAZON_PRO_KEEPA_ENABLE", "1"), ("AMAZON_PRO_NO_WORKER", "0"), ("AMAZON_PRO_INVENTARIO_PERSISTENTE", "0")):
            g = buena(); g[k] = v; self.assertIn("flags." + k, fallos(run(g)), k)
    def test_credencial_incorrecta(self): g = buena(); g["AMAZON_PRO_ADMIN_PASSWORD"] = "OtraFicticia#3"; self.assertIn("secretos.AMAZON_PRO_ADMIN_PASSWORD_igual_a_nuevo", fallos(run(g)))
    def test_credencial_original_reutilizada(self): g = buena(); g["AMAZON_PRO_ADMIN_PASSWORD"] = ORIG["AMAZON_PRO_ADMIN_PASSWORD"]; f = fallos(run(g)); self.assertTrue({"secretos.AMAZON_PRO_ADMIN_PASSWORD_igual_a_nuevo", "secretos.AMAZON_PRO_ADMIN_PASSWORD_distinto_de_original"} <= f)
    def test_seed_original_reutilizada(self): g = buena(); g["AMAZON_PRO_SEED_KEY"] = SEED_O; self.assertIn("secretos.AMAZON_PRO_SEED_KEY_distinto_de_original", fallos(run(g)))
    def test_seed_formato(self): g = buena(); g["AMAZON_PRO_SEED_KEY"] = "v1:corta"; self.assertIn("secretos.SEED_KEY_formato", fallos(run(g)))
    def test_mfa_formato(self): g = buena(); g["AMAZON_PRO_MFA_CONFIG"] = "{no json"; self.assertIn("secretos.MFA_CONFIG_formato", fallos(run(g)))
    def test_host_distinto(self): self.assertIn("host.PUBLIC_HOST_igual_al_autorizado", fallos(run(host="otro.onrender.com")))
    def test_host_obligatorio(self): self.assertIn("host.PUBLIC_HOST_igual_al_autorizado", fallos(run(host=None)))
    def test_host_invalido(self): g = buena(); g["AMAZON_PRO_PUBLIC_HOST"] = "no es host"; self.assertIn("host.PUBLIC_HOST_igual_al_autorizado", fallos(run(g)))
    def test_preservar_backup_hours(self): g = buena(); g["AMAZON_PRO_BACKUP_HOURS"] = "1"; self.assertIn("preservar.AMAZON_PRO_BACKUP_HOURS", fallos(run(g)))
    def test_preservar_spapi_own_asins(self): g = buena(); g["AMAZON_PRO_SPAPI_OWN_ASINS"] = "B0XXXXXXXX"; self.assertIn("preservar.AMAZON_PRO_SPAPI_OWN_ASINS", fallos(run(g)))
    def test_original_incompleto_es_pendiente(self): o = {k: v for k, v in ORIG.items() if k != "AMAZON_PRO_BACKUP_HOURS"}; self.assertIn("preservar.AMAZON_PRO_BACKUP_HOURS", pend(run(orig=o)))
    def test_nuevo_incompleto_es_fail(self): n = {k: v for k, v in NUEVO.items() if k != "AMAZON_PRO_SEED_KEY"}; self.assertIn("secretos.AMAZON_PRO_SEED_KEY_igual_a_nuevo", fallos(run(nuevo=n)))
    RO = "C:\\Users\\x\\AppData\\Local\\AHT-Seguridad\\Configuracion-Local\\Frankfurt-2027-01-01.dpapi"; RN = "C:\\Users\\x\\AppData\\Local\\AHT-Seguridad\\Configuracion-Local\\PRO020-Credenciales.dpapi"
    def _ejecutar(self, clip, falla=False, limpia=True, dp=None, host=HOST, **kw):
        llamadas = []
        def leer_clip():
            if falla: raise RuntimeError("X")
            return clip
        dp = dp or {self.RO: env(ORIG), self.RN: NUEVO_JSON}
        ok, res, lim = V.ejecutar(self.RO, self.RN, host, V.RAIZ_POR_DEFECTO, leer_clip, lambda: (llamadas.append(1), limpia)[1], lambda ruta: dp[ruta], **kw)
        return ok, res, llamadas
    def test_ejecutar_ok_y_limpia(self): ok, res, ll = self._ejecutar(env(buena())); self.assertTrue(ok, [x for x in res if x[1] != "PASS"]); self.assertEqual(ll, [1])
    def test_limpia_aun_si_lectura_falla(self): ok, res, ll = self._ejecutar("", falla=True); self.assertFalse(ok); self.assertEqual(ll, [1]); self.assertIn("portapapeles.limpiado", {i for i, e, _ in res})
    def test_limpia_aun_si_verificacion_falla(self): g = buena(); g["AMAZON_PRO_DB"] = "/data/demo/amazon_pro.db"; ok, res, ll = self._ejecutar(env(g)); self.assertFalse(ok); self.assertEqual(ll, [1])
    def test_fallo_de_limpieza_es_fail(self): ok, res, ll = self._ejecutar(env(buena()), limpia=False); self.assertFalse(ok); self.assertIn(("portapapeles.limpiado", "FAIL"), [(i, e) for i, e, _ in res])
    def test_salida_no_contiene_valores(self):
        g = buena(); g["AMAZON_PRO_ADMIN_PASSWORD"] = "ValorSecretoFicticio#9"; g["AMAZON_PRO_DB"] = "/ruta/secreta/ficticia.db"
        ok, res, _ = self._ejecutar(env(g)); salida = json.dumps(res)
        for v in ("ValorSecretoFicticio#9", "/ruta/secreta/ficticia.db", SEED_N, SEED_O, MFA_N, MFA_O, NUEVO["AMAZON_PRO_ADMIN_PASSWORD"], ORIG["AMAZON_PRO_ADMIN_PASSWORD"]): self.assertNotIn(v, salida)
    def test_errores_de_parseo_sin_valores(self): g, e = V.parsear_env("CLAVE_SECRETA_FICTICIA\nAMAZON_PRO_X=Valor#1\nAMAZON_PRO_X=Valor#2"); self.assertNotIn("Valor", json.dumps(e)); self.assertNotIn("CLAVE_SECRETA_FICTICIA", json.dumps(e))
    # ---- formatos reales
    def test_mfa_base32_se_mapea_a_json_admin(self): n, r = V.mapear_nuevo(NUEVO_JSON); self.assertEqual(fallos(r), set()); self.assertEqual(json.loads(n["AMAZON_PRO_MFA_CONFIG"]), {"admin": MFA_N_B32}); self.assertEqual(n["AMAZON_PRO_SEED_KEY"], SEED_N)
    def test_mfa_json_y_espacios_semanticos(self):
        d = json.dumps({"password": "PassNuevaFicticia#2", "mfa": json.dumps({"admin": MFA_N_B32}, indent=2), "seed": SEED_N}); n, r = V.mapear_nuevo(d); self.assertEqual(fallos(r), set())
        g = buena(); g["AMAZON_PRO_MFA_CONFIG"] = '{ "admin" :  "%s" }' % MFA_N_B32; self.assertEqual(fallos(V.verificar(g, [], ORIG, n, HOST)), set())
    def test_nuevo_json_incorrecto(self): n, r = V.mapear_nuevo("{no json"); self.assertIn("nuevo.formato_json", fallos(r)); self.assertEqual(n, {})
    def test_nuevo_no_objeto(self): self.assertIn("nuevo.formato_json", fallos(V.mapear_nuevo("[1]")[1]))
    def test_nuevo_clave_ausente(self):
        for k in ("password", "mfa", "seed"): d = json.loads(NUEVO_JSON); del d[k]; self.assertIn("nuevo.campo_" + k, fallos(V.mapear_nuevo(json.dumps(d))[1]), k)
    def test_nuevo_formato_env_rechazado(self): self.assertIn("nuevo.formato_json", fallos(V.mapear_nuevo(env(NUEVO))[1]))
    def test_nuevo_mfa_usuario_distinto_de_admin(self): d = json.loads(NUEVO_JSON); d["mfa"] = json.dumps({"otro": MFA_N_B32}); self.assertIn("nuevo.mfa_valido_usuario_admin", fallos(V.mapear_nuevo(json.dumps(d))[1]))
    def test_nuevo_campo_extra_sin_nombre(self): d = json.loads(NUEVO_JSON); d["token_secreto_x"] = "v"; r = V.mapear_nuevo(json.dumps(d))[1]; self.assertIn("nuevo.sin_campos_extra", fallos(r)); self.assertNotIn("token_secreto_x", json.dumps(r))
    def test_nuevo_seed_mal_formada(self): d = json.loads(NUEVO_JSON); d["seed"] = "v1:corta"; self.assertIn("nuevo.seed_formato", fallos(V.mapear_nuevo(json.dumps(d))[1]))
    def test_original_no_14_variables(self): o = dict(ORIG); del o["AMAZON_PRO_BIND"]; self.assertIn("original.formato_14_variables", fallos(V.validar_original(o, [])))
    def test_original_con_errores_de_parseo(self): self.assertIn("original.formato_14_variables", fallos(V.validar_original(ORIG, ["LINEA_3_SIN_IGUAL"])))
    def test_original_variable_ajena_sin_nombre(self): o = dict(ORIG); del o["AMAZON_PRO_BIND"]; o["SECRETO_AJENO"] = "x"; r = V.validar_original(o, []); self.assertIn("original.formato_14_variables", fallos(r)); self.assertNotIn("SECRETO_AJENO", json.dumps(r))
    def test_original_en_ejecutar_invalido(self): o = dict(ORIG); del o["AMAZON_PRO_BIND"]; ok, res, _ = self._ejecutar(env(buena()), dp={self.RO: env(o), self.RN: NUEVO_JSON}); self.assertFalse(ok); self.assertIn("original.formato_14_variables", fallos(res))
    def test_nuevo_invalido_en_ejecutar(self): ok, res, _ = self._ejecutar(env(buena()), dp={self.RO: env(ORIG), self.RN: "{"}); self.assertFalse(ok); self.assertIn("nuevo.formato_json", fallos(res))
    def test_lectura_dpapi_falla_limpia_y_no_filtra(self):
        def mal(ruta): raise OSError("secreto-en-mensaje-ficticio")
        ll = []; ok, res, lim = V.ejecutar(self.RO, self.RN, HOST, V.RAIZ_POR_DEFECTO, lambda: env(buena()), lambda: (ll.append(1), True)[1], mal)
        self.assertFalse(ok); self.assertEqual(ll, [1]); self.assertNotIn("secreto-en-mensaje", json.dumps(res)); self.assertIn("portapapeles.limpiado", {i for i, e, _ in res}); self.assertTrue(lim)
    def test_limpieza_fallida_en_error_de_lectura_se_informa(self): ok, res, ll = self._ejecutar("", falla=True, limpia=False); self.assertIn(("portapapeles.limpiado", "FAIL"), [(i, e) for i, e, _ in res])
    def test_limpiador_que_lanza_excepcion_es_fail(self):
        def boom(): raise OSError("x")
        ok, res, _ = V.ejecutar(self.RO, self.RN, HOST, V.RAIZ_POR_DEFECTO, lambda: env(buena()), boom, lambda r: {self.RO: env(ORIG), self.RN: NUEVO_JSON}[r]); self.assertFalse(ok); self.assertIn(("portapapeles.limpiado", "FAIL"), [(i, e) for i, e, _ in res])
    def test_marcador_no_secreto(self): self.assertEqual(V.MARCADOR, "Portapapeles limpiado")
    # ---- rutas de entrada
    def test_rutas_ok(self): self.assertEqual(fallos(V.validar_rutas(self.RO, self.RN)), set())
    def test_ruta_original_comodin(self): self.assertIn("rutas_entrada.original_explicita", fallos(V.validar_rutas(self.RO.replace("2027-01-01", "*"), self.RN)))
    def test_ruta_original_carpeta_o_relativa(self):
        self.assertIn("rutas_entrada.original_explicita", fallos(V.validar_rutas("C:\\Users\\x\\AppData\\Local\\AHT-Seguridad\\Configuracion-Local", self.RN))); self.assertIn("rutas_entrada.original_explicita", fallos(V.validar_rutas("Frankfurt-1.dpapi", self.RN)))
    def test_ruta_original_otra_carpeta(self): self.assertIn("rutas_entrada.original_explicita", fallos(V.validar_rutas("C:\\Temp\\Frankfurt-1.dpapi", self.RN)))
    def test_ruta_nuevo_nombre_erroneo(self): self.assertIn("rutas_entrada.nuevo_explicito", fallos(V.validar_rutas(self.RO, self.RN.replace("PRO020-Credenciales", "otro"))))
    def test_rutas_directorios_distintos(self): self.assertIn("rutas_entrada.mismo_directorio", fallos(V.validar_rutas(self.RO, self.RN.replace("Configuracion-Local", "Configuracion-Local2"))))
    def test_ejecutar_rutas_invalidas_falla(self): ok, res, _ = V.ejecutar("C:\\Temp\\x.dpapi", self.RN, HOST, V.RAIZ_POR_DEFECTO, lambda: env(buena()), lambda: True, lambda r: {"C:\\Temp\\x.dpapi": env(ORIG), self.RN: NUEVO_JSON}[r]); self.assertFalse(ok)
    def test_sha_original_fijado(self):
        ok, res, _ = self._ejecutar(env(buena()), sha_original="ab" * 32, sha_de=lambda r: "ab" * 32); self.assertTrue(ok, [x for x in res if x[1] != "PASS"])
        ok, res, _ = self._ejecutar(env(buena()), sha_original="ab" * 32, sha_de=lambda r: "cd" * 32); self.assertFalse(ok); self.assertIn("original.sha256_fijado", fallos(res))
    # ---- rotación solo de la seed
    def _rot(self, seed_old=SEED_O, pw="PassNuevaFicticia#2", mfa=MFA_N_B32):
        ant = json.dumps({"password": pw, "mfa": mfa, "seed": seed_old}); return self._ejecutar(env(buena()), dp={self.RO: env(ORIG), self.RN: NUEVO_JSON, "ANT": ant}, ruta_seed_anterior="ANT")
    def test_rotacion_solo_seed_ok(self): ok, res, _ = self._rot(); self.assertTrue(ok, [x for x in res if x[1] != "PASS"])
    def test_rotacion_seed_igual_a_expuesta(self): ok, res, _ = self._rot(seed_old=SEED_N); self.assertFalse(ok); self.assertIn("rotacion.seed_distinta_de_la_expuesta", fallos(res))
    def test_rotacion_password_regenerada(self): ok, res, _ = self._rot(pw="OtraFicticia#7"); self.assertFalse(ok); self.assertIn("rotacion.password_sin_cambios", fallos(res))
    def test_rotacion_mfa_regenerado(self): ok, res, _ = self._rot(mfa=K32("z")); self.assertFalse(ok); self.assertIn("rotacion.mfa_sin_cambios", fallos(res))
    def test_seed_vieja_expuesta_en_config_guardada(self): g = buena(); g["AMAZON_PRO_SEED_KEY"] = SEED_O; self.assertIn("secretos.AMAZON_PRO_SEED_KEY_igual_a_nuevo", fallos(run(g)))
    def test_ningun_fail_filtra_valores(self):
        g = buena(); g["AMAZON_PRO_SEED_KEY"] = "v1:" + base64.b64encode(b"Z" * 32).decode(); g["AMAZON_PRO_EXTRA_SECRETA"] = "ValorX#1"; ok, res, _ = self._ejecutar(env(g)); salida = json.dumps(res)
        for v in (g["AMAZON_PRO_SEED_KEY"], "ValorX#1", SEED_N, SEED_O, MFA_N_B32, "PassNuevaFicticia#2", "PassOriginalFicticia#1"): self.assertNotIn(v, salida)
@unittest.skipUnless(os.name == "nt", "prueba real de PowerShell SecureString solo en Windows (NO PROBADO en este entorno)")
class TWindows(unittest.TestCase):
    """Con datos FICTICIOS: crea .dpapi con ConvertFrom-SecureString en un directorio temporal y los lee con leer_dpapi."""
    def test_roundtrip_securestring(self):
        import tempfile, subprocess
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "ficticio.dpapi"); subprocess.run(["powershell", "-NoProfile", "-Command", "$env:AHT_T | ConvertTo-SecureString -AsPlainText -Force | ConvertFrom-SecureString | Set-Content -LiteralPath '%s'" % ruta], env=dict(os.environ, AHT_T=NUEVO_JSON), check=True)
            self.assertEqual(json.loads(V.leer_dpapi(ruta)), json.loads(NUEVO_JSON))
    def test_limpiar_portapapeles_real(self): self.assertTrue(V.limpiar_portapapeles())
if __name__ == "__main__": unittest.main(verbosity=1)
