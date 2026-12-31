"""Who moved a feature (server/core/order_moves.py): one line per moved entry for each saved order. No network: filing._urlopen is faked."""
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import filing, order_moves, rank_changes, store  # noqa: E402
try:
    from server import app as appmod
except ImportError:
    appmod = None


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "features"
        for title in ("Apple", "Banana", "Cherry", "Date"):
            store.create_feature(title, "x", self.root)
        saved = filing._urlopen
        filing._urlopen = lambda req, timeout=None: io.BytesIO(b'{"ok": true}')
        self.addCleanup(lambda: setattr(filing, "_urlopen", saved))
        store.write_order(self.root, ["apple", "banana", "cherry", "date"])

    def rows(self):
        p = self.root / order_moves.MOVES_FILE
        return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


class MovedTests(unittest.TestCase):
    def test_only_the_dragged_entry_counts_not_the_ones_it_pushed_aside(self):
        self.assertEqual(order_moves.moved(list("abcdef"), list("eabcdf")), ["e"])
        self.assertEqual(order_moves.moved(list("abcdef"), list("bcdaef")), ["a"])
        self.assertEqual(order_moves.moved(list("abc"), list("abc")), [])

    def test_an_entry_that_is_added_or_taken_out_is_not_a_move(self):
        self.assertEqual(order_moves.moved(list("abc"), list("xac")), [])

    def test_what_is_left_kept_its_order_and_a_single_drag_is_one_move(self):
        rnd = random.Random(7)
        for _ in range(300):
            old = list(range(rnd.randint(2, 12)))
            new = old[:]
            rnd.shuffle(new)
            rest = [s for s in new if s not in order_moves.moved(old, new)]
            self.assertEqual(rest, sorted(rest))
            one = old[:]
            one.insert(rnd.randrange(len(one)), one.pop(rnd.randrange(len(one))))
            self.assertLessEqual(len(order_moves.moved(old, one)), 1)


@unittest.skipIf(appmod is None, "flask or markdown is not installed")
class RouteTests(Base):
    def post(self, **body):
        return appmod.create_app(self.root).test_client().post("/api/features/order", json=body)

    def test_the_caller_is_recorded_and_anything_else_is_unknown(self):
        first, second = ["date", "apple", "banana", "cherry"], ["apple", "banana", "cherry", "date"]
        for n, by in enumerate(("screen", "ranking", "session", None, "owner", ["screen"])):
            self.assertEqual(self.post(order=first if n % 2 == 0 else second, by=by).status_code, 200)
        rows = self.rows()
        self.assertEqual([r["by"] for r in rows], ["screen", "ranking", "session", "unknown", "unknown", "unknown"])
        self.assertEqual({k: rows[0][k] for k in ("slug", "from", "to")}, {"slug": "date", "from": 4, "to": 1})
        self.assertRegex(rows[0]["at"], r"^\d{4}-\d\d-\d\dT[\d:.]+Z$")

    def test_no_change_and_a_refused_order_write_no_line(self):
        self.post(order=["apple", "banana", "cherry", "date"], by="screen")
        self.assertEqual(self.post(order=["durian"], by="screen").status_code, 400)
        self.assertEqual(self.rows(), [])

    def test_a_log_that_cannot_be_written_never_blocks_the_save(self):
        (self.root / order_moves.MOVES_FILE).mkdir()
        with self.assertLogs(order_moves.log, "WARNING"):
            self.assertEqual(self.post(order=["date", "apple", "banana", "cherry"], by="screen").status_code, 200)
        self.assertEqual(store.read_order(self.root)[0], "date")

    def test_the_page_says_it_is_the_screen(self):
        page = (Path(__file__).resolve().parents[1] / "web" / "index.html").read_text(encoding="utf-8")
        self.assertIn("post('/api/features/order',{order:next,by:'screen'})", page)


class UndoTests(Base):
    def test_an_undo_on_the_page_is_a_screen_move(self):
        rank_changes.undo_move(self.root, "date", old_rank=1)
        self.assertEqual([(r["slug"], r["to"], r["by"]) for r in self.rows()], [("date", 1, "screen")])


if __name__ == "__main__":
    unittest.main()
