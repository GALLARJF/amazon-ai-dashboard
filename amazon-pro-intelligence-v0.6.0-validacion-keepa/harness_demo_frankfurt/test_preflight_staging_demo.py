import copy, datetime, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preflight_staging_demo as P
SHA = "364aaabf66fb105f893a922699d95952c513fa8f"
AHORA = datetime.datetime(2026, 12, 30, 8, 0, tzinfo=datetime.timezone.utc)
S = {"nombre": "amazon-pro-intelligence-staging-fra", "region": "frankfurt", "autoDeploy": False, "rootDir": "amazon-pro-intelligence-v0.6.0-validacion-keepa", "disco": {"mountPath": "/data", "sizeGB": 1}, "workers": 0, "cron": 0}
ANT = {"AMAZON_PRO_DB": "/data/demo/amazon_pro.db", "AMAZON_PRO_BACKUP_DIR": "/data/demo/backups", "AMAZON_PRO_SEED_VIEWERS": "SET", "AMAZON_PRO_ADMIN_PASSWORD": "SET"}
DEM = {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_AI_ENABLE": "0", "AMAZON_PRO_KEEPA_ENABLE": "0", "AMAZON_PRO_NO_WORKER": "1", "AMAZON_PRO_ONBOARDING": "1",
       "AMAZON_PRO_DB": "/data/demo-pro020/amazon_pro_demo.db", "AMAZON_PRO_BACKUP_DIR": "/data/demo-pro020/backups", "AMAZON_PRO_INVENTARIO_DB": "/data/demo-pro020/inventario020.db",
       "AMAZON_PRO_ADMIN_PASSWORD": "SET", "AMAZON_PRO_MFA_CONFIG": "SET", "AMAZON_PRO_SEED_KEY": "SET"}
def run(s=S, a=ANT, d=DEM, cab=SHA, t="2026-12-30T07:58:00Z"):
    return P.verificar(s, a, d, SHA, cab, t, 300, AHORA)
def fallos(r): return {i for i, e, _ in r[1] if e == "FAIL"}
class T(unittest.TestCase):
    def test_ok(self): self.assertTrue(run()[0], fallos(run()))
    def test_sha_distinto(self): self.assertIn("P1.sha_aprobado_igual_cabeza_remota", fallos(run(cab="0" * 40)))
    def test_lectura_antigua(self): self.assertIn("P1.lectura_reciente", fallos(run(t="2026-12-30T07:00:00Z")))
    def test_autodeploy(self): s = dict(S, autoDeploy=True); self.assertIn("P3.autodeploy_off", fallos(run(s=s)))
    def test_region(self): s = dict(S, region="oregon"); self.assertIn("P3.region_frankfurt", fallos(run(s=s)))
    def test_misma_bd_real(self): d = dict(DEM, AMAZON_PRO_DB="/data/demo/amazon_pro.db"); f = fallos(run(d=d)); self.assertTrue({"P4.DB_bajo_raiz_nueva", "P4.BD_distinta_de_la_anterior", "P4.restore_pendiente_separado"} <= f)
    def test_ruta_real_demo_amazon_pro_demo_rechazada(self): d = dict(DEM, AMAZON_PRO_DB="/data/demo/amazon_pro_demo.db"); f = fallos(run(d=d)); self.assertTrue({"P4.DB_bajo_raiz_nueva", "P4.restore_pendiente_separado"} <= f)
    def test_copias_reales_compartidas(self): d = dict(DEM, AMAZON_PRO_BACKUP_DIR="/data/demo/backups"); f = fallos(run(d=d)); self.assertTrue({"P4.BACKUP_DIR_bajo_raiz_nueva", "P4.copias_no_compartidas"} <= f)
    def test_inventario_en_raiz_anterior(self): d = dict(DEM, AMAZON_PRO_INVENTARIO_DB="/data/demo/inventario020.db"); self.assertIn("P4.INVENTARIO_DB_bajo_raiz_nueva", fallos(run(d=d)))
    def test_raiz_anterior_como_raiz_nueva(self): d = dict(DEM, AMAZON_PRO_DB="/data/demo/n/a.db", AMAZON_PRO_BACKUP_DIR="/data/demo/n/b", AMAZON_PRO_INVENTARIO_DB="/data/demo/n/i.db"); r = P.verificar(S, ANT, d, SHA, SHA, "2026-12-30T07:58:00Z", 300, AHORA, raiz="/data/demo/n"); self.assertIn("P4.raiz_independiente_de_anterior_real", {i for i, e, _ in r[1] if e == "FAIL"})
    def test_raiz_hermana_no_se_confunde_por_prefijo(self): self.assertNotIn("P4.raiz_independiente_de_anterior_real", fallos(run()))
    def test_raiz_peligrosa(self): r = P.verificar(S, ANT, DEM, SHA, SHA, "2026-12-30T07:58:00Z", 300, AHORA, raiz="/data"); self.assertIn("P4.raiz_valida", {i for i, e, _ in r[1] if e == "FAIL"})
    def test_rollback_no_exacto_sin_rutas_anteriores(self): a = {k: v for k, v in ANT.items() if k not in ("AMAZON_PRO_DB", "AMAZON_PRO_BACKUP_DIR")}; self.assertIn("P4.rutas_anteriores_declaradas_rollback_exacto", fallos(run(a=a)))
    def test_viewer_heredado(self): d = dict(DEM, AMAZON_PRO_SEED_VIEWERS="SET"); self.assertIn("P3.viewer_coherente", fallos(run(d=d)))
    def test_credencial_prohibida(self): d = dict(DEM, AMAZON_PRO_SPAPI_REFRESH_TOKEN="SET"); self.assertIn("P3.sin_credenciales_externas", fallos(run(d=d)))
    def test_staging_off(self): d = dict(DEM, AMAZON_PRO_STAGING="0"); self.assertIn("P3.STAGING_1", fallos(run(d=d)))
    def test_workers(self): d = dict(DEM, AMAZON_PRO_NO_WORKER="0"); self.assertIn("P3.workers_off", fallos(run(d=d)))
    def test_factor_ausente(self): d = {k: v for k, v in DEM.items() if k != "AMAZON_PRO_SEED_KEY"}; self.assertIn("P4.AMAZON_PRO_SEED_KEY_presente", fallos(run(d=d)))
    def test_sanitizar_no_filtra_secretos(self):
        m = P.sanitizar_env("AMAZON_PRO_ADMIN_PASSWORD=abc123456789\nAMAZON_PRO_STAGING=1\nAMAZON_PRO_SEED_KEY=zzz\nOTRA=algo\nAMAZON_PRO_DB=/data/x.db\n")
        self.assertEqual(m["AMAZON_PRO_ADMIN_PASSWORD"], "SET"); self.assertEqual(m["AMAZON_PRO_SEED_KEY"], "SET"); self.assertEqual(m["OTRA"], "SET"); self.assertEqual(m["AMAZON_PRO_STAGING"], "1")
        self.assertNotIn("abc123456789", str(m)); self.assertNotIn("zzz", str(m))
if __name__ == "__main__": unittest.main(verbosity=1)
