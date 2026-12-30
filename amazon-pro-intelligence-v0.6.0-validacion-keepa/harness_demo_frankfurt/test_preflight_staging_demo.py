import copy, datetime, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preflight_staging_demo as P
SHA = "364aaabf66fb105f893a922699d95952c513fa8f"
AHORA = datetime.datetime(2026, 12, 30, 8, 0, tzinfo=datetime.timezone.utc)
S = {"nombre": "amazon-pro-intelligence-staging-fra", "region": "frankfurt", "autoDeploy": False, "rootDir": "amazon-pro-intelligence-v0.6.0-validacion-keepa", "disco": {"mountPath": "/data", "sizeGB": 1}, "workers": 0, "cron": 0}
ANT = {"AMAZON_PRO_DB": "/data/amazon_pro_staging.db", "AMAZON_PRO_BACKUP_DIR": "/data/backups", "AMAZON_PRO_SEED_VIEWERS": "SET", "AMAZON_PRO_ADMIN_PASSWORD": "SET"}
DEM = {"AMAZON_PRO_STAGING": "1", "AMAZON_PRO_AI_ENABLE": "0", "AMAZON_PRO_KEEPA_ENABLE": "0", "AMAZON_PRO_NO_WORKER": "1", "AMAZON_PRO_ONBOARDING": "1",
       "AMAZON_PRO_DB": "/data/demo/amazon_pro_demo.db", "AMAZON_PRO_BACKUP_DIR": "/data/demo/backups", "AMAZON_PRO_INVENTARIO_DB": "/data/demo/inventario020.db",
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
    def test_misma_bd(self): d = dict(DEM, AMAZON_PRO_DB="/data/amazon_pro_staging.db"); self.assertTrue({"P4.DB_bajo_data_demo", "P4.BD_distinta_de_la_anterior"} & fallos(run(d=d)))
    def test_copias_compartidas(self): d = dict(DEM, AMAZON_PRO_BACKUP_DIR="/data/backups"); f = fallos(run(d=d)); self.assertIn("P4.BACKUP_DIR_bajo_data_demo", f)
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
