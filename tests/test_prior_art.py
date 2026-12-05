import datetime
import os
import tempfile
import unittest

from server.core.prior_art import parse_prior_art, PriorArtError


def _write_and_parse(text):
    """Write text to prior-art.md under a temp dir, read it back, and parse it."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "prior-art.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        with open(path, encoding="utf-8") as fh:
            return parse_prior_art(fh.read())


DONE_TEXT = "\n".join([
    "searched: 2026-03-01 status: done",
    "query own-repos: prior art parser",
    "query github-code: def parse_prior_art",
    "query npm: yaml-frontmatter",
    "query pypi: markdown-sections",
    "query huggingface: markdown parser",
    "",
    "result use: pyyaml",
    "result adapt: markdown-it-py",
    "result learn: tree-sitter-query",
    "result ignore: old-fork",
    "",
])


class PriorArtParserTests(unittest.TestCase):
    def test_done_with_mixed_labels(self):
        parsed = _write_and_parse(DONE_TEXT)
        self.assertEqual(parsed["searched"], datetime.date(2026, 3, 1))
        self.assertEqual(parsed["status"], "done")
        self.assertEqual(
            [(q["source"], q["lineno"]) for q in parsed["queries"]],
            [("own-repos", 2), ("github-code", 3), ("npm", 4), ("pypi", 5), ("huggingface", 6)],
        )
        self.assertEqual(
            [(r["label"], r["name"], r["lineno"]) for r in parsed["results"]],
            [("use", "pyyaml", 8), ("adapt", "markdown-it-py", 9),
             ("learn", "tree-sitter-query", 10), ("ignore", "old-fork", 11)],
        )

    def test_failed_has_no_results(self):
        parsed = _write_and_parse("searched: 2026-03-02 status: failed\nquery npm: anything\n")
        self.assertEqual(parsed["status"], "failed")
        self.assertEqual(parsed["searched"], datetime.date(2026, 3, 2))
        self.assertEqual(parsed["results"], [])

    def test_nothing_found_has_zero_results(self):
        parsed = _write_and_parse("searched: 2026-03-03 status: nothing-found\nquery pypi: obscure-thing\n")
        self.assertEqual(parsed["status"], "nothing-found")
        self.assertEqual(parsed["results"], [])
        self.assertEqual(len(parsed["queries"]), 1)

    def test_unknown_label_raises_with_line_number(self):
        text = "searched: 2026-03-04 status: done\nquery npm: x\nresult maybe: something\n"
        with self.assertRaises(PriorArtError) as cm:
            _write_and_parse(text)
        self.assertEqual(cm.exception.lineno, 3)
        self.assertTrue(str(cm.exception).startswith("line 3:"))

    def test_unknown_source_raises_with_line_number(self):
        text = "searched: 2026-03-05 status: done\nquery gitlab: x\n"
        with self.assertRaises(PriorArtError) as cm:
            _write_and_parse(text)
        self.assertEqual(cm.exception.lineno, 2)
        self.assertTrue(str(cm.exception).startswith("line 2:"))

    def test_malformed_line_one_raises(self):
        with self.assertRaises(PriorArtError) as cm:
            _write_and_parse("searched: 2026-02-30 status: done\n")
        self.assertEqual(cm.exception.lineno, 1)
        self.assertTrue(str(cm.exception).startswith("line 1:"))


if __name__ == "__main__":
    unittest.main()
