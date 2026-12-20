import os
import tempfile
import unittest
from pathlib import Path

from app import BASE
from cloud_config import cloud_database_path, authentication_database_path


class CloudConfigTests(unittest.TestCase):
    def test_explicit_external_path_does_not_create_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "synthetic.db"
            self.assertEqual(cloud_database_path({"PRESUPUESTO_CLOUD_DB": str(path)}), path)
            self.assertFalse(path.exists())

    def test_rejects_missing_relative_and_repository_paths(self):
        for settings in ({}, {"PRESUPUESTO_CLOUD_DB": "relative.db"},
                         {"PRESUPUESTO_CLOUD_DB": str(Path(BASE) / "presupuesto.db")}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                cloud_database_path(settings)

    def test_rejects_missing_parent_and_non_database_filename(self):
        with tempfile.TemporaryDirectory() as directory:
            for path in (Path(directory) / "missing" / "test.db",
                         Path(directory) / "test.txt"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    cloud_database_path({"PRESUPUESTO_CLOUD_DB": str(path)})

    def test_rejects_hardlinked_database_files(self):
        with tempfile.TemporaryDirectory() as directory:
            cloud = Path(directory).resolve() / "cloud.sqlite"
            original = cloud.with_name("original.sqlite")
            original.write_bytes(b"synthetic")
            auth = cloud.with_name(cloud.name + ".auth.sqlite")
            os.link(original, cloud)
            with self.assertRaises(ValueError):
                cloud_database_path({"PRESUPUESTO_CLOUD_DB": str(cloud)})
            cloud.unlink()
            os.link(original, auth)
            with self.assertRaises(ValueError):
                authentication_database_path(cloud)
            self.assertEqual(original.read_bytes(), b"synthetic")

    def test_rejects_symbolic_database_aliases(self):
        with tempfile.TemporaryDirectory() as directory:
            cloud = Path(directory).resolve() / "cloud.sqlite"
            original = cloud.with_name("original.sqlite")
            original.write_bytes(b"synthetic")
            try:
                cloud.symlink_to(original)
            except OSError as error:
                self.skipTest(f"Symbolic links unavailable: {error}")
            with self.assertRaises(ValueError):
                cloud_database_path({"PRESUPUESTO_CLOUD_DB": str(cloud)})
            cloud.unlink()
            auth = cloud.with_name(cloud.name + ".auth.sqlite")
            auth.symlink_to(original)
            with self.assertRaises(ValueError):
                authentication_database_path(cloud)
