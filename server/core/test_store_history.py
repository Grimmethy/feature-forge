import tempfile
import unittest
from pathlib import Path
from unittest import mock

from server.core import store

FIXED = "20260101T000000"


class SameSecondHistoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.slug = store.create_feature("Demo feature", "req", self.root)
        self.hist = store.feature_dir(self.slug, self.root) / ".history"
        (store.feature_dir(self.slug, self.root) / "checklist.md").unlink()
        self.clock = mock.patch("server.core.store.time")
        fake_time = self.clock.start()
        fake_time.strftime.return_value = FIXED

    def tearDown(self):
        self.clock.stop()
        self._tmp.cleanup()

    def _write(self, text):
        store.write_file(self.slug, "checklist.md", text, self.root)

    def _history_texts(self):
        return sorted(p.read_text(encoding="utf-8") for p in self.hist.iterdir() if p.is_file())

    def test_two_saves_in_one_second_keep_both_prior_versions(self):
        self._write("version one")
        self._write("version two")
        self._write("version three")
        files = sorted(p.name for p in self.hist.iterdir())
        self.assertEqual(len(files), 2, files)
        self.assertEqual(self._history_texts(), ["version one", "version two"])
        self.assertIn(f"checklist.md.{FIXED}", files)

    def test_existing_base_name_copy_is_untouched_and_new_copy_is_suffixed(self):
        self.hist.mkdir(exist_ok=True)
        old = self.hist / f"checklist.md.{FIXED}"
        old.write_text("OLD", encoding="utf-8")
        self._write("version one")
        self._write("version two")
        self.assertEqual(old.read_text(encoding="utf-8"), "OLD")
        self.assertEqual(
            (self.hist / f"checklist.md.{FIXED}-2").read_text(encoding="utf-8"),
            "version one",
        )


if __name__ == "__main__":
    unittest.main()
