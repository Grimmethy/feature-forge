"""Tests for server.core.license_overrides.

All I/O targets a temporary directory; no real feature dir is touched.
"""

import datetime
import json
import os
import stat
import tempfile
import unittest

from server.core.license_overrides import (
    VALID_LABELS,
    read_overrides,
    remove_override,
    write_override,
)


def _tmp_feature():
    """Return (tmp_dir, feature_dir) where feature_dir is a subdir created on demand."""
    tmp = tempfile.TemporaryDirectory()
    feature = os.path.join(tmp.name, "my-feature")
    return tmp, feature


# ---------------------------------------------------------------------------
# Read path
# ---------------------------------------------------------------------------


class ReadOverridesTests(unittest.TestCase):
    def test_missing_file_returns_empty(self):
        tmp, feature = _tmp_feature()
        try:
            self.assertEqual(read_overrides(feature), {})
        finally:
            tmp.cleanup()

    def test_malformed_json_returns_empty(self):
        tmp, feature = _tmp_feature()
        try:
            os.makedirs(feature, exist_ok=True)
            with open(os.path.join(feature, "license-overrides.json"), "w") as fh:
                fh.write("{not valid json")
            self.assertEqual(read_overrides(feature), {})
        finally:
            tmp.cleanup()

    def test_non_dict_top_level_returns_empty(self):
        tmp, feature = _tmp_feature()
        try:
            os.makedirs(feature, exist_ok=True)
            with open(os.path.join(feature, "license-overrides.json"), "w") as fh:
                json.dump(["a", "list"], fh)
            self.assertEqual(read_overrides(feature), {})
        finally:
            tmp.cleanup()

    def test_row_with_invalid_label_is_dropped(self):
        tmp, feature = _tmp_feature()
        try:
            os.makedirs(feature, exist_ok=True)
            data = {
                "https://x/y": {
                    "label": "bogus",
                    "at": "2026-01-01T00:00:00+00:00",
                    "reason": "ok",
                }
            }
            with open(os.path.join(feature, "license-overrides.json"), "w") as fh:
                json.dump(data, fh)
            self.assertEqual(read_overrides(feature), {})
        finally:
            tmp.cleanup()

    def test_row_missing_keys_is_dropped(self):
        tmp, feature = _tmp_feature()
        try:
            os.makedirs(feature, exist_ok=True)
            data = {
                "https://x/y": {"label": "allow-use"}  # missing at, reason
            }
            with open(os.path.join(feature, "license-overrides.json"), "w") as fh:
                json.dump(data, fh)
            self.assertEqual(read_overrides(feature), {})
        finally:
            tmp.cleanup()

    def test_non_dict_row_value_is_dropped(self):
        tmp, feature = _tmp_feature()
        try:
            os.makedirs(feature, exist_ok=True)
            data = {"https://x/y": "just a string"}
            with open(os.path.join(feature, "license-overrides.json"), "w") as fh:
                json.dump(data, fh)
            self.assertEqual(read_overrides(feature), {})
        finally:
            tmp.cleanup()


# ---------------------------------------------------------------------------
# Write path
# ---------------------------------------------------------------------------


class WriteOverrideTests(unittest.TestCase):
    def test_round_trip_single_row(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://example.com/a", "allow-use", "permitted")
            data = read_overrides(feature)
            self.assertEqual(len(data), 1)
            row = data["https://example.com/a"]
            self.assertEqual(row["label"], "allow-use")
            self.assertEqual(row["reason"], "permitted")
            self.assertIsInstance(row["at"], str)
            self.assertTrue(row["at"])
        finally:
            tmp.cleanup()

    def test_round_trip_multiple_rows(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://example.com/a", "allow-use", "r1")
            write_override(feature, "https://example.com/b", "allow-adapt", "r2")
            data = read_overrides(feature)
            self.assertEqual(len(data), 2)
            self.assertEqual(data["https://example.com/a"]["label"], "allow-use")
            self.assertEqual(data["https://example.com/b"]["label"], "allow-adapt")
        finally:
            tmp.cleanup()

    def test_invalid_label_rejected(self):
        tmp, feature = _tmp_feature()
        try:
            with self.assertRaises(ValueError):
                write_override(feature, "https://x/y", "bogus", "r")
            self.assertFalse(
                os.path.exists(os.path.join(feature, "license-overrides.json"))
            )
        finally:
            tmp.cleanup()

    def test_empty_url_rejected(self):
        tmp, feature = _tmp_feature()
        try:
            with self.assertRaises(ValueError):
                write_override(feature, "", "allow-use", "r")
        finally:
            tmp.cleanup()

    def test_whitespace_url_rejected(self):
        tmp, feature = _tmp_feature()
        try:
            with self.assertRaises(ValueError):
                write_override(feature, "   ", "allow-use", "r")
        finally:
            tmp.cleanup()

    def test_empty_reason_rejected(self):
        tmp, feature = _tmp_feature()
        try:
            with self.assertRaises(ValueError):
                write_override(feature, "https://x/y", "allow-use", "")
        finally:
            tmp.cleanup()

    def test_none_reason_rejected(self):
        tmp, feature = _tmp_feature()
        try:
            with self.assertRaises(ValueError):
                write_override(feature, "https://x/y", "allow-use", None)
        finally:
            tmp.cleanup()

    def test_replace_same_url(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/y", "allow-use", "first")
            write_override(feature, "https://x/y", "allow-adapt", "second")
            data = read_overrides(feature)
            self.assertEqual(len(data), 1)
            self.assertEqual(data["https://x/y"]["label"], "allow-adapt")
            self.assertEqual(data["https://x/y"]["reason"], "second")
        finally:
            tmp.cleanup()

    def test_timestamp_defaulted_to_utc_now(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/y", "allow-use", "r")
            data = read_overrides(feature)
            self.assertIn("+00:00", data["https://x/y"]["at"])
        finally:
            tmp.cleanup()

    def test_at_is_timezone_aware_iso(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/y", "allow-use", "r")
            at = read_overrides(feature)["https://x/y"]["at"]
            parsed = datetime.datetime.fromisoformat(at)
            self.assertIsNotNone(parsed.tzinfo)
        finally:
            tmp.cleanup()

    def test_invalid_label_leaves_existing_file_untouched(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/keep", "allow-use", "keep")
            path = os.path.join(feature, "license-overrides.json")
            with open(path, "rb") as fh:
                before = fh.read()
            with self.assertRaises(ValueError):
                write_override(feature, "https://x/new", "bogus", "r")
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), before)
        finally:
            tmp.cleanup()

    def test_timestamp_preserved_when_provided(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(
                feature, "https://x/y", "allow-use", "r",
                at="2026-06-15T12:00:00+00:00",
            )
            data = read_overrides(feature)
            self.assertEqual(data["https://x/y"]["at"], "2026-06-15T12:00:00+00:00")
        finally:
            tmp.cleanup()

    def test_corrupt_file_not_overwritten(self):
        tmp, feature = _tmp_feature()
        try:
            os.makedirs(feature, exist_ok=True)
            path = os.path.join(feature, "license-overrides.json")
            corrupt = b"{not valid json"
            with open(path, "wb") as fh:
                fh.write(corrupt)
            with self.assertRaises(ValueError):
                write_override(feature, "https://x/new", "allow-use", "r")
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), corrupt)
        finally:
            tmp.cleanup()

    def test_failed_write_leaves_old_file_intact(self):
        """A read-only feature dir must not destroy an existing overrides file."""
        tmp, feature = _tmp_feature()
        try:
            os.makedirs(feature, exist_ok=True)
            existing = {
                "https://x/y": {
                    "label": "allow-use",
                    "at": "2026-01-01T00:00:00+00:00",
                    "reason": "keep me",
                }
            }
            with open(
                os.path.join(feature, "license-overrides.json"), "w"
            ) as fh:
                json.dump(existing, fh)

            # Make the directory read-only (no write bit for owner or group)
            # so the write cannot complete.
            os.chmod(feature, stat.S_IRUSR | stat.S_IXUSR)

            with self.assertRaises(OSError):
                write_override(feature, "https://x/new", "allow-use", "r")

            # Old file must be untouched.
            data = read_overrides(feature)
            self.assertEqual(data, existing)
        finally:
            # Restore perms so cleanup can remove the tree.
            try:
                os.chmod(feature, stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP)
            except OSError:
                pass
            tmp.cleanup()


# ---------------------------------------------------------------------------
# Remove path
# ---------------------------------------------------------------------------


class RemoveOverrideTests(unittest.TestCase):
    def test_remove_existing_row(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/a", "allow-use", "r1")
            write_override(feature, "https://x/b", "allow-adapt", "r2")
            remove_override(feature, "https://x/a")
            data = read_overrides(feature)
            self.assertEqual(len(data), 1)
            self.assertIn("https://x/b", data)
        finally:
            tmp.cleanup()

    def test_remove_nonexistent_row_is_noop(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/a", "allow-use", "r1")
            remove_override(feature, "https://x/missing")
            data = read_overrides(feature)
            self.assertEqual(len(data), 1)
        finally:
            tmp.cleanup()

    def test_remove_keeps_other_rows(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/a", "allow-use", "r1")
            write_override(feature, "https://x/b", "allow-adapt", "r2")
            write_override(feature, "https://x/c", "learn", "r3")
            remove_override(feature, "https://x/b")
            data = read_overrides(feature)
            self.assertEqual(set(data.keys()), {"https://x/a", "https://x/c"})
        finally:
            tmp.cleanup()

    def test_remove_last_row_deletes_file(self):
        tmp, feature = _tmp_feature()
        try:
            write_override(feature, "https://x/a", "allow-use", "r1")
            path = os.path.join(feature, "license-overrides.json")
            self.assertTrue(os.path.exists(path))
            remove_override(feature, "https://x/a")
            self.assertFalse(os.path.exists(path))
        finally:
            tmp.cleanup()


# ---------------------------------------------------------------------------
# Valid labels
# ---------------------------------------------------------------------------


class ValidLabelsTests(unittest.TestCase):
    def test_valid_labels_set(self):
        self.assertEqual(VALID_LABELS, {"allow-use", "allow-adapt", "learn"})


if __name__ == "__main__":
    unittest.main()
