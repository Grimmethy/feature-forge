"""File with its dependencies: an item refused for 'file FF-x first' files FF-x first and then itself (friction 2427)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_filing import Base, store                      # the temp feature, fake queue script and dashboard
from server.core import filing

CHAIN = """# Checklist: Thing

- [x] FF-1 Scaffold <!-- manual: true merged: abc1234 -->
- [ ] FF-2 Build the core <!-- deps: FF-1 -->
  Write core.py with tests.
- [ ] FF-3 Wire it <!-- deps: FF-2 -->
- [ ] FF-4 Ship it <!-- deps: FF-3 -->
"""


class WithDepsTests(Base):
    def setUp(self):
        super().setUp()
        store.write_file(self.slug, "checklist.md", CHAIN, self.root)

    def go(self, item, **kw):
        return filing.file_item_with_deps(self.slug, item, root=self.root, **kw)

    def test_a_chain_is_filed_in_dependency_order_and_reports_what_it_filed_first(self):
        r = self.go("FF-4")
        self.assertEqual([x["id"] for x in r["alsoFiled"]], ["FF-2", "FF-3"])
        self.assertEqual(r["id"], "FF-4")
        items = self.items()
        self.assertTrue(all(items[i]["meta"].get("task") for i in ("FF-2", "FF-3", "FF-4")))
        self.assertEqual(len(self.calls), 3)

    def test_an_item_that_needs_nothing_first_files_alone(self):
        r = self.go("FF-2")
        self.assertEqual(r["alsoFiled"], [])
        self.assertEqual(len(self.calls), 1)

    def test_plain_file_still_refuses_and_files_nothing(self):
        with self.assertRaisesRegex(filing.FilingError, "file FF-3 first"):
            self.file("FF-4")
        self.assertEqual(self.calls, [])

    def test_a_dependency_that_cannot_be_filed_stops_the_chain_with_its_own_error(self):
        store.write_file(self.slug, "checklist.md", CHAIN.replace("Write core.py with tests.", "Check the folder every 5 minutes."), self.root)
        with self.assertRaisesRegex(filing.FilingError, "polling language"):
            self.go("FF-4")
        self.assertEqual(self.calls, [])
        self.assertFalse(self.items()["FF-4"]["meta"].get("task"))

    def test_a_dependency_cycle_ends_in_the_refusal(self):
        store.write_file(self.slug, "checklist.md", "# Checklist: Thing\n\n- [ ] FF-1 A <!-- deps: FF-2 -->\n- [ ] FF-2 B <!-- deps: FF-1 -->\n", self.root)
        with self.assertRaises(filing.FilingError):
            self.go("FF-1")
        self.assertEqual(self.calls, [])

    def test_the_route_files_the_chain_only_when_asked(self):
        from server.app import create_app
        client = create_app(self.root).test_client()
        self.assertEqual(client.post(f"/api/features/{self.slug}/checklist/FF-4/file", json={}).status_code, 400)
        r = client.post(f"/api/features/{self.slug}/checklist/FF-4/file", json={"withDeps": True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([x["id"] for x in r.get_json()["alsoFiled"]], ["FF-2", "FF-3"])
        self.assertEqual(client.post(f"/api/features/{self.slug}/checklist/FF-4/file", json={"withDeps": "yes"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
