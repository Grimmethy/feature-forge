"""Change ops apply derived piece titles and refuse a piece with no title and no body."""
import unittest

from server.core import checklist as c


def _base():
    return [{"kind": "item", "raw": None, "ticked": False, "id": "FF-4", "title": "Base",
             "meta": {}, "body": [], "dirty": False}]


class DerivedPieceTitleTests(unittest.TestCase):
    def test_empty_title_takes_title_from_body(self):
        entries = _base()
        c._do_change(entries, {"id": "FF-4", "pieces": [{"title": "", "body": "Add the helper. More detail."}]})
        self.assertIn("- [ ] 4a Add the helper", entries[0]["body"])

    def test_refusal_names_piece_id_and_cause(self):
        entries = _base()
        with self.assertRaises(c.ChecklistError) as ctx:
            c._do_change(entries, {"id": "FF-4", "pieces": [{"body": ""}]})
        self.assertIn("piece 4a", str(ctx.exception))
        self.assertIn("yields no title", str(ctx.exception))

    def test_explicit_title_written_unchanged(self):
        entries = _base()
        c._do_change(entries, {"id": "FF-4", "pieces": ["Explicit title"]})
        self.assertEqual(entries[0]["body"], ["- [ ] 4a Explicit title"])


if __name__ == "__main__":
    unittest.main()
