import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dr1.setup import (
    ensure_catalog,
    ensure_certificates,
    ensure_writable_delta_config,
    find_steam_game,
    normalize_game_dir,
    runtime_paths,
)


class SetupTests(unittest.TestCase):
    def test_runtime_paths_custom_data_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "userdata"
            paths = runtime_paths(data_root=base)
            self.assertEqual(paths["data"], base.resolve() / "persistent")
            self.assertEqual(paths["catalog"], base.resolve() / "catalog")
            self.assertEqual(paths["certs"], base.resolve() / "certs")
            self.assertEqual(paths["registry"], base.resolve() / "issued-events.json")
            self.assertEqual(paths["delta_config"], base.resolve() / "delta-model-config.json")
            self.assertTrue(paths["schema"].is_file())

    def test_normalize_game_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(normalize_game_dir(root))
            (root / "drt.exe").write_bytes(b"exe")
            self.assertIsNone(normalize_game_dir(root))
            (root / "game.bin").write_bytes(b"bin")
            self.assertEqual(normalize_game_dir(root), root.resolve())
            self.assertEqual(normalize_game_dir(root / "drt.exe"), root.resolve())

    def test_standalone_certificates_generated_and_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            cert_dir = Path(tmp) / "certs"
            out = ensure_certificates(cert_dir, reuse_dirtforever=False)
            self.assertEqual(out, cert_dir.resolve())
            for name in ("server-cert.pem", "server-key.pem", "issuer.der", "issuer.pem", "ca-key.pem"):
                self.assertTrue((cert_dir / name).is_file(), name)
            first_leaf = (cert_dir / "server-cert.pem").read_bytes()
            # Second call is idempotent and keeps existing valid certs
            ensure_certificates(cert_dir, reuse_dirtforever=False)
            self.assertEqual((cert_dir / "server-cert.pem").read_bytes(), first_leaf)

    def test_ensure_writable_delta_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundled = ROOT / "outputs/delta-model/model-config.json"
            target = Path(tmp) / "delta-config.json"
            ensure_writable_delta_config(bundled, target)
            self.assertTrue(target.is_file())
            self.assertEqual(
                json.loads(target.read_text(encoding="utf-8")),
                json.loads(bundled.read_text(encoding="utf-8")),
            )

    def test_pure_python_catalog_extraction_if_game_installed(self):
        game = find_steam_game()
        if game is None:
            self.skipTest("DiRT Rally not installed on this machine")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "catalog"
            ensure_catalog(game, out, ROOT / "outputs/catalog/schemaDirtRally.xml")
            summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(summary["rally_stages"], 70)
            self.assertGreaterEqual(summary["cars"], 40)
            self.assertTrue((out / "selected-tables.json").is_file())
            self.assertTrue((out / "language.json").is_file())


if __name__ == "__main__":
    unittest.main()
