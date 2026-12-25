import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from peoples_charts import create_app, updater

GOOD = {"run.py": "new", "requirements.txt": "Flask", "peoples_charts/__init__.py": "new", "data/charts.db": "bad"}


def release_zip(files, folder="ThePeoplesCharts"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, text in files.items():
            archive.writestr(f"{folder}/{name}", text)
    return out.getvalue()


class Updating(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "data").mkdir()
        (self.root / "data" / "charts.db").write_text("mine")
        (self.root / "run.py").write_text("old")
        self.updater = updater.Updater("1.1.0", self.root)

    def offer(self, body, version="1.2.0", digest=None):
        release = {"version": version, "notes": "", "url": updater.DOWNLOADS + "v/x.zip",
                   "digest": digest or "sha256:" + hashlib.sha256(body).hexdigest()}
        for name, value in (("latest_release", release), ("fetch", body)):
            patch = mock.patch.object(updater, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_versions(self):
        self.assertGreater(updater.parse_version("v2.10"), updater.parse_version("2.9.9"))
        self.assertIsNone(updater.parse_version("nightly"))

    def test_install_keeps_data(self):
        self.offer(release_zip(GOOD))
        self.assertEqual(self.updater.install(), "1.2.0")
        self.assertEqual((self.root / "run.py").read_text(), "new")
        self.assertEqual((self.root / "data" / "charts.db").read_text(), "mine")
        self.assertFalse(self.updater.status()["available"])

    def test_same_version_is_not_offered(self):
        self.offer(release_zip(GOOD), version="1.1.0")
        self.assertFalse(self.updater.status()["available"])

    def test_refused(self):
        bad = [(release_zip(GOOD), "sha256:00"), (release_zip(GOOD, "Other"), None),
               (release_zip({**GOOD, "../evil": "x"}), None), (release_zip({"run.py": "new"}), None), (b"junk", None)]
        for body, digest in bad:
            with self.subTest(digest=digest, size=len(body)):
                self.offer(body, digest=digest)
                with self.assertRaises(updater.UpdateError):
                    updater.Updater("1.1.0", self.root).install()
                self.assertEqual((self.root / "run.py").read_text(), "old")

    def test_failed_write_is_rolled_back(self):
        real = updater.os.replace

        def fail_on_last(source, target):
            if Path(target).name == "__init__.py":
                raise OSError("disk full")
            real(source, target)

        self.offer(release_zip(GOOD))
        with mock.patch.object(updater.os, "replace", fail_on_last), self.assertRaises(updater.UpdateError):
            self.updater.install()
        self.assertEqual((self.root / "run.py").read_text(), "old")
        self.assertFalse((self.root / "requirements.txt").exists())

    def test_git_checkout_is_left_alone(self):
        (self.root / ".git").mkdir()
        self.offer(release_zip(GOOD))
        with self.assertRaises(updater.UpdateError):
            self.updater.install()

    def test_routes(self):
        app = create_app(self.root / "data" / "app", check_updates=False)
        client = app.test_client()
        with mock.patch.object(updater, "latest_release", return_value=None) as asked:
            self.assertFalse(client.get("/update/status").json["available"])
            asked.assert_not_called()
            self.assertEqual(client.get("/update/status?force=1").json["current"], "1.1.0")
        self.assertEqual(client.post("/update/install").status_code, 400)  # needs the CSRF token


if __name__ == "__main__":
    unittest.main()
