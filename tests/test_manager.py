"""Tests for server/core/manager.py: the pure decision table, then ticks over a temp project queue with a fake queue script and
dashboard: modes, the write-ahead ledger, no repeats, each action. Plain unittest, standard library only."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist, filing, manager, manager_ledger, store

NOW = datetime(2026, 11, 14, 12, 0, 0, tzinfo=timezone.utc)
# No test reads the real stalled-task ledger: the default points at a file that does not exist; OutcomeTests points it at its own file.
os.environ[manager.STALLED_LEDGER_ENV] = '/nonexistent/stalled-ledger.jsonl'


class DecideTests(unittest.TestCase):
    def d(self, label, rec=None, age=5, meta=None, deadline=None):
        return manager.decide(label, rec, age, meta or {}, deadline)["outcome"]

    def test_the_closed_outcomes(self):
        self.assertEqual(self.d(None), "refile")
        self.assertEqual(self.d("done", {"mergedAt": "x"}), "tick")
        self.assertEqual(self.d("done", {}), "flag")
        self.assertEqual(self.d("archived"), "flag")
        self.assertEqual(self.d("review"), "ok")
        self.assertEqual(self.d("approved", age=9999), "ok")

    def test_an_archived_item_is_ticked_only_when_its_replacement_merged(self):
        r = manager.decide("archived", {}, 5, {}, None, {"replacedTicked": True, "replacedReason": "REPLACES t-new, merged"})
        self.assertEqual(r["outcome"], "tick")
        self.assertTrue(r["reason"].startswith("replaced by merged work:"))
        self.assertEqual(manager.decide("archived", {}, 5, {}, None, {"replacedTicked": False})["outcome"], "flag")

    def test_bump_only_when_unclaimed_long_enough_not_premium_and_not_bumped_before(self):
        self.assertEqual(self.d("pending", age=31), "bump")
        self.assertEqual(self.d("adhoc", age=31), "bump")
        self.assertEqual(self.d("pending", age=29), "ok")
        self.assertEqual(self.d("pending", age=999, meta={"premium": "true"}), "ok")
        self.assertEqual(self.d("pending", age=999, meta={"bumped": "2026-11-14T00:00:00Z"}), "ok")
        self.assertEqual(self.d("pending", age=None), "ok")

    def test_stalled_states_are_flagged_after_two_hours(self):
        for label in ("blocked", "needs-clarification", "awaiting-confirm"):
            self.assertEqual(self.d(label, age=121), "flag", label)
            self.assertEqual(self.d(label, age=119), "ok", label)

    def test_a_deadline_flags_a_moving_task_that_runs_over(self):
        self.assertEqual(self.d("review", age=61, deadline=60), "flag")
        self.assertEqual(self.d("review", age=59, deadline=60), "ok")
        self.assertEqual(self.d("review", age=999, deadline=None), "ok")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.pipe = self.tmp / "pipe"
        for s in ("adhoc", "pending", "review", "blocked", "done"):
            (self.pipe / "queue" / s).mkdir(parents=True)
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"}]))
        self.posts, self.calls = [], []
        none_managed = self.tmp / "no-managed.txt"                     # hermetic: no order.json in the tmp store, so feed nothing and record nothing unless a test asks
        none_managed.write_text("")
        patcher = mock.patch.dict(os.environ, {"FEATUREFORGE_MANAGED_FEATURES": str(none_managed)})
        patcher.start()
        self.addCleanup(patcher.stop)

        def run(cmd, **kw):
            self.calls.append(cmd)
            return SimpleNamespace(returncode=0, stdout="queued adhoc task: /q/adhoc/t-new.json\n", stderr="")

        def opener(req, timeout=None):
            if req.full_url.endswith("/api/critical"):                 # read by every wake-up; empty unless a test says otherwise
                return io.BytesIO(b'{"items": []}')
            self.posts.append(req.full_url)
            return io.BytesIO(b"{}")
        saved = (filing.runner, filing._urlopen, os.environ.get("FEATUREFORGE_PROJECTS"), os.environ.get("FEATUREFORGE_MANAGER_MODE"))
        filing.runner, filing._urlopen = run, opener
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        os.environ.pop("FEATUREFORGE_MANAGER_MODE", None)

        def restore():
            filing.runner, filing._urlopen = saved[0], saved[1]
            for k, v in (("FEATUREFORGE_PROJECTS", saved[2]), ("FEATUREFORGE_MANAGER_MODE", saved[3])):
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.addCleanup(restore)
        self.slug = store.create_feature("Thing", "x\nrepo: alpha", self.root)
        filed = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-pend filed: {filed} deps: -->\n", self.root)

    def put(self, state, tid, rec):
        (self.pipe / "queue" / state / f"{tid}.json").write_text(json.dumps(rec))

    def items(self):
        return {i["id"]: i for i in checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root)))}

    def ledger(self):
        p = self.root / ".manager-ledger.jsonl"
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

    def tick(self, mode=None, env_overrides=None):
        saved = {}
        if env_overrides:
            for k, v in env_overrides.items():
                if v is None:
                    saved[k] = os.environ.pop(k, None)
                else:
                    saved[k] = os.environ.get(k)
                    os.environ[k] = v
        try:
            return manager.tick(self.root, NOW, mode)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


class GatherTests(Base):
    def test_an_archived_item_is_ticked_only_when_the_dry_run_ticks_its_own_key(self):
        sibling = {"ticked": ["FF-4a"], "states": {"FF-4a": {"state": "done", "status": "done", "reason": "merged"}}}
        with mock.patch.object(manager.status, "sync", return_value=sibling) as sync:
            facts = manager.gather_facts(self.slug, "FF-4", "t-old", "archived", self.root, {})
        self.assertFalse(facts["replacedTicked"])
        self.assertTrue(sync.call_args.kwargs["dry_run"])
        self.assertEqual(manager.decide("archived", {}, 5, {}, None, facts)["outcome"], "flag")
        own = {"ticked": ["FF-4"], "states": {"FF-4": {"state": "done", "status": "done", "reason": "REPLACES t-new merged"}}}
        with mock.patch.object(manager.status, "sync", return_value=own):
            facts = manager.gather_facts(self.slug, "FF-4", "t-old", "archived", self.root, {})
        self.assertTrue(facts["replacedTicked"])
        self.assertEqual(manager.decide("archived", {}, 5, {}, None, facts)["outcome"], "tick")


class TickTests(Base):
    def test_idle_when_the_task_is_moving(self):
        self.put("review", "t-pend", {"status": "review"})
        self.assertEqual(self.tick("on")["result"], "idle")
        self.assertEqual(self.ledger(), [])

    def test_dry_run_is_the_default_and_only_writes_the_ledger(self):
        self.put("pending", "t-pend", {"status": "pending"})
        r = self.tick()
        self.assertEqual((r["result"], r["outcome"], r["done"]), ("handled", "bump", "dry-run: nothing done"))
        self.assertEqual([x["kind"] for x in self.ledger()], ["intent", "result"])
        self.assertEqual(self.posts, [])
        self.assertNotIn("premium", self.items()["FF-1"]["meta"])

    def test_the_intent_is_written_before_the_action_runs(self):
        self.put("pending", "t-pend", {"status": "pending"})
        seen = []
        orig = filing.set_flag

        def spy(*a, **k):
            seen.append([x["kind"] for x in self.ledger()])
            return orig(*a, **k)
        filing.set_flag = spy
        self.addCleanup(lambda: setattr(filing, "set_flag", orig))
        self.tick("on", env_overrides={"FEATUREFORGE_MANAGER_BUMP": "on"})
        self.assertEqual(seen, [["intent"]])

    def test_on_bumps_an_unclaimed_task_to_premium_once(self):
        self.put("pending", "t-pend", {"status": "pending"})
        r = self.tick("on", env_overrides={"FEATUREFORGE_MANAGER_BUMP": "on"})
        self.assertEqual(r["outcome"], "bump")
        meta = self.items()["FF-1"]["meta"]
        self.assertEqual(meta["premium"], "true")
        self.assertEqual(meta["bumped"], "2026-11-14T12:00:00Z")
        self.assertIn("t-pend/premium-priority", self.posts[0])
        self.assertEqual(self.tick("on", env_overrides={"FEATUREFORGE_MANAGER_BUMP": "on"})["result"], "idle")             # premium now, and never bumped twice

    # The fingerprint includes the round count and deliberately excludes time (see 1b09a48).
    def test_the_same_decision_is_repeated_only_after_another_round(self):
        self.put("blocked", "t-pend", {"status": "blocked"})
        self.assertEqual(self.tick("dry-run")["outcome"], "flag")
        self.assertEqual(self.tick("dry-run")["result"], "idle")
        later = manager.tick(self.root, NOW + timedelta(hours=25), "dry-run")
        self.assertEqual(later["result"], "idle")
        self.put("blocked", "t-pend", {"status": "blocked", "history": [{"stage": manager.ROUND_STAGES[1], "at": "2026-12-22T11:00:00Z"}]})
        again = manager.tick(self.root, NOW + timedelta(hours=25), "dry-run")
        self.assertEqual(again["outcome"], "flag")

    def test_flag_writes_a_note(self):
        self.put("blocked", "t-pend", {"status": "blocked"})
        self.tick("on")
        text = (self.root / self.slug / "notes.md").read_text()
        self.assertIn("FF-1: blocked for 150 minutes", text)
        self.assertTrue(text.startswith("# Manager notes"))

    def test_a_vanished_task_is_filed_again(self):
        r = self.tick("on")
        self.assertEqual((r["outcome"], r["done"]), ("refile", "filed again as t-new"))
        self.assertEqual(self.items()["FF-1"]["meta"]["task"], "t-new")
        self.assertIn("filed again as t-new", (self.root / self.slug / "notes.md").read_text())

    def test_a_merged_task_is_ticked(self):
        self.put("done", "t-pend", {"status": "done", "mergedAt": "2026-11-14T11:30:00+00:00"})
        r = self.tick("on")
        self.assertEqual(r["outcome"], "tick")
        self.assertTrue(self.items()["FF-1"]["ticked"])

    def test_a_failing_action_is_recorded_not_raised(self):
        self.put("pending", "t-pend", {"status": "pending"})

        def down(req, timeout=None):
            raise OSError("down")
        filing._urlopen = down
        r = self.tick("on", env_overrides={"FEATUREFORGE_MANAGER_BUMP": "on"})
        self.assertTrue(r["done"].startswith("error: "))
        self.assertEqual(self.ledger()[-1]["kind"], "result")

    def test_off_mode_and_the_marker_file_stop_everything(self):
        r = self.tick("off")
        self.assertEqual(r["result"], "off")
        self.assertEqual(set(r["modes"]), set(manager.OUTCOMES))
        self.assertTrue(all(v == "off" for v in r["modes"].values()))
        (self.root / ".manager-disabled").write_text("")
        r = self.tick("on")
        self.assertEqual(r["result"], "off")
        self.assertEqual(set(r["modes"]), set(manager.OUTCOMES))
        self.assertEqual(self.ledger(), [])

    def test_the_mode_comes_from_the_environment_and_unknown_values_fall_back_to_dry_run(self):
        self.assertEqual(manager.mode(), "dry-run")
        os.environ["FEATUREFORGE_MANAGER_MODE"] = "on"
        self.assertEqual(manager.mode(), "on")
        os.environ["FEATUREFORGE_MANAGER_MODE"] = "banana"
        self.assertEqual(manager.mode(), "dry-run")

    def test_one_item_per_tick_oldest_filing_first(self):
        old = (NOW - timedelta(minutes=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
        new = (NOW - timedelta(minutes=130)).strftime("%Y-%m-%dT%H:%M:%SZ")
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 A <!-- task: t-a filed: {new} deps: -->\n- [ ] FF-2 B <!-- task: t-b filed: {old} deps: -->\n", self.root)
        self.put("blocked", "t-a", {"status": "blocked"})
        self.put("blocked", "t-b", {"status": "blocked"})
        self.assertEqual(self.tick("dry-run")["item"], "FF-2")
        self.assertEqual(self.tick("dry-run")["item"], "FF-1")
        self.assertEqual(self.tick("dry-run")["result"], "idle")

    def test_unregistered_or_repo_less_features_are_skipped(self):
        store.write_file(self.slug, "request.md", "# Thing\n\nrepo: gamma", self.root)
        self.assertEqual(self.tick("on")["result"], "idle")


class PieceManagerTests(Base):
    def setUp(self):
        super().setUp()
        filed = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.write_pieces(filed)

    def write_pieces(self, filed, premium=""):
        store.write_file(self.slug, "checklist.md",
                         f"# Checklist: Thing\n\n- [ ] FF-1 Step <!-- {premium}filed: {filed} deps: -->\n  Context.\n"
                         f"  - [ ] 1a First <!-- task: p-a filed: {filed} -->\n    text a\n"
                         f"  - [ ] 1b Second <!-- task: p-b filed: {filed} -->\n", self.root)

    def piece(self, pid):
        return {p["id"]: p for p in checklist.pieces(self.items()["FF-1"])}[pid]

    def test_drain_decides_every_item_once_and_stops_when_idle(self):
        self.put("pending", "p-a", {"status": "pending"})
        self.put("blocked", "p-b", {"status": "blocked"})
        out = manager.drain(self.root, now=NOW, run_mode="dry-run")
        self.assertEqual((out["result"], out["handled"], out["stopped"]), ("drained", 2, "idle"))
        self.assertEqual(out["ticks"], 3, "two decisions and the idle tick that ends it")
        self.assertEqual(out["outcomes"], {"bump": 1, "flag": 1})
        self.assertEqual([(x["kind"], x["task"]) for x in self.ledger()], [("intent", "p-a"), ("result", "p-a"), ("intent", "p-b"), ("result", "p-b")])
        again = manager.drain(self.root, now=NOW, run_mode="dry-run")
        self.assertEqual((again["handled"], again["ticks"], again["stopped"]), (0, 1, "idle"), "the same decisions are not repeated")
        self.assertEqual(self.posts, [])

    def test_drain_stops_at_its_limit_and_when_the_manager_is_off(self):
        self.put("pending", "p-a", {"status": "pending"})
        self.put("blocked", "p-b", {"status": "blocked"})
        capped = manager.drain(self.root, max_ticks=1, now=NOW, run_mode="dry-run")
        self.assertEqual((capped["handled"], capped["ticks"], capped["stopped"]), (1, 1, "max"))
        self.assertEqual(manager.drain(self.root, max_ticks=0, now=NOW, run_mode="dry-run")["ticks"], 1, "a limit below one still takes one tick")
        (self.root / ".manager-disabled").write_text("")
        off = manager.drain(self.root, now=NOW, run_mode="dry-run")
        self.assertEqual((off["handled"], off["stopped"]), (0, "off"))
        self.assertEqual(manager.drain(self.root, now=NOW, run_mode="off")["stopped"], "off")

    def test_a_pieces_task_is_watched_under_its_own_key(self):
        self.put("blocked", "p-a", {"status": "blocked"})
        self.put("review", "p-b", {"status": "review"})
        r = self.tick("dry-run")
        self.assertEqual((r["item"], r["outcome"]), ("FF-1/1a", "flag"))
        self.assertEqual(self.ledger()[0]["item"], "FF-1/1a")
        self.assertEqual(self.tick("dry-run")["result"], "idle")                 # 1b is moving, 1a was already decided

    def test_bumping_one_piece_raises_only_its_own_task_and_stamps_only_its_line(self):
        self.put("pending", "p-a", {"status": "pending"})
        self.put("review", "p-b", {"status": "review"})
        r = self.tick("on", env_overrides={"FEATUREFORGE_MANAGER_BUMP": "on"})
        self.assertEqual((r["item"], r["outcome"], r["done"]), ("FF-1/1a", "bump", "premium set"))
        self.assertEqual(len(self.posts), 1)
        self.assertIn("p-a/premium-priority", self.posts[0])
        self.assertEqual(self.piece("1a")["meta"]["bumped"], "2026-11-14T12:00:00Z")
        self.assertNotIn("bumped", self.piece("1b")["meta"])
        self.assertNotIn("premium", self.items()["FF-1"]["meta"])                # the step's own flag is not touched
        self.assertEqual(self.piece("1a")["body"], "text a")
        self.assertEqual(self.tick("on", env_overrides={"FEATUREFORGE_MANAGER_BUMP": "on"})["result"], "idle")                      # never bumped twice

    def test_a_step_that_is_already_premium_is_not_bumped_through_its_pieces(self):
        self.write_pieces((NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ"), premium="premium: true ")
        self.put("pending", "p-a", {"status": "pending"})
        self.put("review", "p-b", {"status": "review"})
        self.assertEqual(self.tick("on")["result"], "idle")

    def test_a_merged_piece_is_ticked_through_the_status_sync(self):
        self.put("done", "p-a", {"status": "done", "mergedAt": "2026-11-14T11:30:00+00:00"})
        self.put("review", "p-b", {"status": "review"})
        r = self.tick("on")
        self.assertEqual((r["item"], r["outcome"]), ("FF-1/1a", "tick"))
        self.assertTrue(self.piece("1a")["ticked"])
        self.assertFalse(self.items()["FF-1"]["ticked"])

    def test_a_vanished_piece_task_is_filed_again_for_that_piece_only(self):
        self.put("review", "p-b", {"status": "review"})
        r = self.tick("on")
        self.assertEqual((r["item"], r["outcome"], r["done"]), ("FF-1/1a", "refile", "filed again as t-new"))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.piece("1a")["meta"]["task"], "t-new")
        self.assertEqual(self.piece("1b")["meta"]["task"], "p-b")
        self.assertIn("FF-1/1a: task vanished, filed again as t-new", (self.root / self.slug / "notes.md").read_text())

    def test_refiling_one_piece_does_not_file_the_pieces_that_were_never_filed(self):
        filed = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 Step <!-- filed: {filed} deps: -->\n"
                         f"  - [ ] 1a First <!-- task: p-a filed: {filed} -->\n  - [ ] 1b Second\n", self.root)
        self.tick("on")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.piece("1a")["meta"]["task"], "t-new")
        self.assertNotIn("task", self.piece("1b")["meta"])

    def test_notes_name_the_piece(self):
        self.put("blocked", "p-a", {"status": "blocked"})
        self.put("review", "p-b", {"status": "review"})
        self.tick("on")
        self.assertIn("FF-1/1a: blocked for 150 minutes", (self.root / self.slug / "notes.md").read_text())

    def test_ticked_pieces_are_not_candidates(self):
        self.put("review", "p-b", {"status": "review"})
        text = store.read_file(self.slug, "checklist.md", self.root).replace("- [ ] 1a First", "- [x] 1a First")
        store.write_file(self.slug, "checklist.md", text, self.root)
        self.assertEqual([c["item"] for c in manager.candidates(self.root)], ["FF-1/1b"])

    def test_items_and_pieces_are_ordered_together_oldest_first(self):
        old = (NOW - timedelta(minutes=300)).strftime("%Y-%m-%dT%H:%M:%SZ")
        mid = (NOW - timedelta(minutes=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
        new = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
        store.write_file(self.slug, "checklist.md",
                         f"# Checklist: Thing\n\n- [ ] FF-1 Step <!-- filed: {new} deps: -->\n  - [ ] 1a A <!-- task: p-a filed: {new} -->\n"
                         f"- [ ] FF-2 Plain <!-- task: t-plain filed: {old} deps: -->\n  - [ ] 2a B <!-- task: p-b filed: {mid} -->\n", self.root)
        self.assertEqual([c["item"] for c in manager.candidates(self.root)], ["FF-2", "FF-2/2a", "FF-1/1a"])


class DeadlineTests(Base):
    def test_no_deadline_before_ten_samples_then_twice_the_median(self):
        self.assertIsNone(manager.deadline_minutes(self.root))
        log = self.root / ".timing.jsonl"
        log.write_text("".join(json.dumps({"minutes": m}) + "\n" for m in (10, 20, 30, 40, 50, 60, 70, 80, 90)))
        self.assertIsNone(manager.deadline_minutes(self.root))
        log.write_text("".join(json.dumps({"minutes": m}) + "\n" for m in (10, 20, 30, 40, 50, 60, 70, 80, 90, 100)))
        self.assertEqual(manager.deadline_minutes(self.root), 110)


class WatchAndDueTests(Base):
    def set_filed(self, minutes_ago, ticked=False, with_task=True):
        filed = (NOW - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        box = "x" if ticked else " "
        task = "task: t-pend " if with_task else ""
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [{box}] FF-1 One <!-- {task}filed: {filed} deps: -->\n", self.root)

    def snapshot(self):
        return sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in self.tmp.rglob("*") if p.is_file())

    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = manager.main(list(args))
        return code, buf.getvalue()

    def test_watch_paths_lists_checklists_queues_and_marker(self):
        paths = manager.watch_paths(self.root)
        self.assertIn(str(self.root / self.slug / "checklist.md"), paths)
        # watch_paths() now returns specific task files, not whole queue folders
        # Verify it does NOT contain whole queue folders
        for q in ("adhoc", "pending", "blocked", "needs-clarification", "done"):
            self.assertNotIn(str(self.pipe / "queue" / q), paths,
                           f"Should not return whole queue folder: {q}")
        self.assertIn(str(self.root / ".manager-disabled"), paths)
        self.assertEqual(paths, sorted(set(paths)))

    def test_watch_paths_lists_only_filed_task_files_among_thousands_of_done_records(self):
        self.put("pending", "t-pend", {"status": "pending"})
        for i in range(3000):
            self.put("done", f"unrelated-{i:04d}", {"id": f"unrelated-{i:04d}", "status": "done"})
        paths = manager.watch_paths(self.root)
        self.assertIn(str(self.pipe / "queue" / "pending" / "t-pend.json"), paths)
        self.assertIn(str(self.root / self.slug / "checklist.md"), paths)
        self.assertIn(str(self.root / ".manager-disabled"), paths)
        self.assertEqual([p for p in paths if "/queue/done/" in p], [])
        self.assertEqual(len([p for p in paths if p.endswith(".json")]), 1)

    def test_a_filed_id_with_no_exact_file_adds_no_path(self):
        paths = manager.watch_paths(self.root)
        self.assertEqual([p for p in paths if p.endswith(".json")], [])

    def test_touching_a_filed_task_file_changes_the_signature_and_an_unrelated_done_record_does_not(self):
        self.put("pending", "t-pend", {"status": "pending"})
        filed_file = self.pipe / "queue" / "pending" / "t-pend.json"
        unrelated = self.pipe / "queue" / "done" / "unrelated.json"
        unrelated.write_text(json.dumps({"id": "unrelated", "status": "done"}))

        def mtime_cache():
            # the same cache the drain builds from watch_paths and refreshes per tick
            out = {}
            for p in manager.watch_paths(self.root):
                try:
                    out[p] = os.stat(p).st_mtime_ns
                except OSError:
                    out[p] = None
            return out

        before = mtime_cache()
        os.utime(unrelated, ns=(1, 1))
        self.assertEqual(mtime_cache(), before)
        new = os.stat(filed_file).st_mtime_ns + 5_000_000_000
        os.utime(filed_file, ns=(new, new))
        after = mtime_cache()
        self.assertNotEqual(after, before)
        changed = [p for p in after if after[p] != before.get(p)]
        self.assertEqual(changed, [str(filed_file)])

    def test_watch_paths_writes_nothing(self):
        before = self.snapshot()
        manager.watch_paths(self.root)
        self.assertEqual(before, self.snapshot())

    def test_next_due_future_threshold(self):
        self.set_filed(10)
        self.put("pending", "t-pend", {"status": "pending"})
        self.assertEqual(manager.next_due(self.root, NOW), "2026-11-14T12:20:00Z")

    def test_next_due_earliest_wins(self):
        self.set_filed(10)
        self.put("pending", "t-pend", {"status": "pending"})
        (self.root / ".timing.jsonl").write_text("".join(json.dumps({"minutes": 10}) + "\n" for _ in range(10)))
        self.assertEqual(manager.next_due(self.root, NOW), "2026-11-14T12:10:00Z")

    def test_next_due_null_when_no_tasks(self):
        self.set_filed(10, with_task=False)
        self.assertIsNone(manager.next_due(self.root, NOW))

    def test_next_due_null_when_all_ticked(self):
        self.set_filed(10, ticked=True)
        self.put("pending", "t-pend", {"status": "pending"})
        self.assertIsNone(manager.next_due(self.root, NOW))

    def test_next_due_all_past_is_null(self):
        self.set_filed(150)
        self.put("pending", "t-pend", {"status": "pending"})
        self.assertIsNone(manager.next_due(self.root, NOW))

    def test_next_due_past_threshold_skipped(self):
        self.set_filed(50)
        self.put("blocked", "t-pend", {"status": "blocked"})
        self.assertEqual(manager.next_due(self.root, NOW), "2026-11-14T13:10:00Z")
        (self.root / ".timing.jsonl").write_text("".join(json.dumps({"minutes": 20}) + "\n" for _ in range(10)))   # deadline 40: already past
        self.assertEqual(manager.next_due(self.root, NOW), "2026-11-14T13:10:00Z")

    def test_next_due_writes_nothing(self):
        self.set_filed(10)
        self.put("pending", "t-pend", {"status": "pending"})
        before = self.snapshot()
        manager.next_due(self.root, NOW)
        self.assertEqual(before, self.snapshot())

    def test_cli_tick_one_json_line_exit_0(self):
        code, out = self.run_cli("--tick", str(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(out.count("\n"), 1)
        self.assertTrue(out.endswith("\n"))
        self.assertIn(json.loads(out)["result"], ("handled", "idle", "off"))

    def test_cli_watch_paths_one_json_line(self):
        code, out = self.run_cli("--watch-paths", str(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(out.count("\n"), 1)
        self.assertEqual(json.loads(out), manager.watch_paths(self.root))

    def test_cli_next_due_one_json_line(self):
        filed = (datetime.now(timezone.utc) - timedelta(minutes=10)).replace(microsecond=0)
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-pend filed: {filed.strftime('%Y-%m-%dT%H:%M:%SZ')} deps: -->\n", self.root)
        self.put("pending", "t-pend", {"status": "pending"})
        code, out = self.run_cli("--next-due", str(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(out.count("\n"), 1)
        self.assertEqual(json.loads(out), (filed + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def test_cli_next_due_null_prints_null(self):
        self.set_filed(10, with_task=False)
        code, out = self.run_cli("--next-due", str(self.root))
        self.assertEqual((code, out), (0, "null\n"))

    def test_cli_tick_expected_error_exit_0_with_error_key(self):
        # Domain errors (StoreError/FilingError/ChecklistError) are still
        # swallowed and returned as JSON with exit 0 -- that is the contract
        # these functions have for their callers.
        with mock.patch.object(manager, "tick", side_effect=store.StoreError("boom")):
            code, out = self.run_cli("--tick", str(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(out.count("\n"), 1)
        self.assertIn("boom", json.loads(out)["error"])

    def test_cli_unexpected_error_propagates(self):
        # Unexpected errors (RuntimeError, FileNotFoundError, PermissionError,
        # ...) must NOT be swallowed: the caller needs to know the CLI crashed.
        with mock.patch.object(manager, "tick", side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.run_cli("--tick", str(self.root))

    def test_cli_file_not_found_error_propagates(self):
        with mock.patch.object(manager, "tick", side_effect=FileNotFoundError("nope")):
            with self.assertRaises(FileNotFoundError):
                self.run_cli("--tick", str(self.root))

    def test_main_unknown_flag_returns_nonzero(self):
        code, _ = self.run_cli("--bogus-flag", str(self.root))
        self.assertEqual(code, 2)

    def test_main_unknown_flag_stderr_contains_flag_name(self):
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            self.run_cli("--unknown-xyz", str(self.root))
        self.assertIn("--unknown-xyz", buf.getvalue())

    def test_main_drain_prints_one_json_line_and_honours_max(self):
        code, out = self.run_cli("--drain", "--max", "1", str(self.root))
        got = json.loads(out)
        self.assertEqual((code, got["result"]), (0, "drained"))
        self.assertLessEqual(got["ticks"], 1)
        self.assertEqual(len(out.strip().split("\n")), 1)
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                manager.main(["--drain", "--tick", str(self.root)])

    def test_main_known_flag_still_works(self):
        self.set_filed(10)
        self.put("done", "t-pend", {"status": "done", "mergedAt": "2026-11-14T11:30:00+00:00"})
        code, out = self.run_cli("--tick", str(self.root))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["outcome"], "tick")

    def test_mutual_exclusion_still_errors(self):
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            with self.assertRaises(SystemExit) as ctx:
                self.run_cli("--tick", "--watch-paths", str(self.root))
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn(
            "not allowed with argument",
            buf.getvalue(),
            "argparse's mutual-exclusion error message should be printed to stderr",
        )



class NewDecideTests(unittest.TestCase):
    """The outcomes added for the overseer (FF-1/1c, reduced: the manager tracks fixes, it files none)."""

    def d(self, label, facts, age=5, rec=None):
        return manager.decide(label, rec, age, {}, None, facts)

    def test_a_stalled_task_with_a_filed_fix_is_linked_once_then_tracked_and_left_alone_once_the_fix_merged(self):
        fix = {"fix": "fix-1", "fixProject": "alpha", "fixMerged": False, "linked": False, "refiled": 0}
        for label in ("blocked", "needs-clarification", "awaiting-confirm"):
            got = self.d(label, fix)
            self.assertEqual((got["outcome"], got["evidence"]), ("link", {"fix": "fix-1", "fixProject": "alpha"}), label)
            self.assertEqual(self.d(label, dict(fix, linked=True))["outcome"], "track-fix", label)
            merged = self.d(label, dict(fix, linked=True, fixMerged=True), age=9999)
            self.assertEqual(merged["outcome"], "ok", label)
            self.assertIn("fix-1 is merged", merged["reason"])
        self.assertEqual(self.d("review", fix)["outcome"], "ok")                      # a moving task is not linked, whatever the facts say
        self.assertEqual(self.d("blocked", dict(fix, fix=None), age=121)["outcome"], "flag")   # no fix known: the flag of before

    def test_a_task_that_vanished_is_filed_again_once_and_then_goes_to_the_owner(self):
        self.assertEqual(self.d(None, {"refiled": 0})["outcome"], "refile")
        again = self.d(None, {"refiled": 1})
        self.assertEqual((again["outcome"], again["evidence"]), ("ask-owner", {"refiled": 1}))
        self.assertIn("press File", again["click"])

    def test_a_confirmation_that_waits_is_the_owners_click(self):
        got = self.d("awaiting-confirm", {"refiled": 0}, age=121)
        self.assertEqual(got["outcome"], "ask-owner")
        self.assertIn("confirm or reject", got["click"])
        self.assertEqual(self.d("awaiting-confirm", {"refiled": 0}, age=119)["outcome"], "ok")
        self.assertEqual(manager.decide("awaiting-confirm", None, 121, {}, None)["outcome"], "flag")       # without facts: the decision of before

    def test_every_outcome_decide_can_return_is_in_the_closed_list(self):
        fix = {"fix": "f", "fixProject": "alpha", "fixMerged": False, "linked": False, "refiled": 0}
        seen = set()
        for label in (None, "done", "archived", "pending", "blocked", "awaiting-confirm", "review"):
            for facts in (None, {"refiled": 0}, {"refiled": 2}, fix, dict(fix, linked=True), dict(fix, linked=True, fixMerged=True)):
                for rec in ({}, {"mergedAt": "x"}):
                    for age in (5, 9999):
                        seen.add(manager.decide(label, rec, age, {}, 60, facts)["outcome"])
        self.assertEqual(seen, set(manager.OUTCOMES) - {"file-next"})      # file-next comes from file_next.decide (a feature to feed), not from a filed task's state
        self.assertIn("file-next", manager.OUTCOMES)
        self.assertNotIn("file-fix", manager.OUTCOMES)


class FingerprintTests(Base):
    def test_volatile_facts_do_not_change_the_fingerprint(self):
        a = manager_ledger.fingerprint("flag", "thing", {"label": "blocked", "fix": "t-1", "age": 61, "elapsedMinutes": 5, "at": "2026-11-14T00:00:00Z"})
        b = manager_ledger.fingerprint("flag", "thing", {"label": "blocked", "fix": "t-1", "age": 999, "elapsedMinutes": 400, "at": "2026-12-01T00:00:00Z"})
        self.assertEqual(a, b)

    def test_different_facts_give_a_different_fingerprint(self):
        a = manager_ledger.fingerprint("flag", "thing", {"label": "blocked"})
        self.assertNotEqual(a, manager_ledger.fingerprint("flag", "thing", {"label": "review"}))
        self.assertNotEqual(a, manager_ledger.fingerprint("bump", "thing", {"label": "blocked"}))
        self.assertNotEqual(a, manager_ledger.fingerprint("flag", "other", {"label": "blocked"}))

    def test_a_flag_row_carries_fp(self):
        self.put("blocked", "t-pend", {"title": "x"})
        self.assertEqual(self.tick("dry-run")["outcome"], "flag")
        row = [x for x in self.ledger() if x.get("kind") == "intent" and x.get("outcome") == "flag"][-1]
        self.assertIsInstance(row.get("fp"), str)
        self.assertIn(row["fp"], manager_ledger.load_fingerprints(self.root / ".manager-ledger.jsonl"))

    def test_a_bump_row_carries_fp(self):
        self.put("pending", "t-pend", {"title": "x"})
        self.assertEqual(self.tick("dry-run", env_overrides={"FEATUREFORGE_MANAGER_BUMP": "on"})["outcome"], "bump")
        row = [x for x in self.ledger() if x.get("kind") == "intent" and x.get("outcome") == "bump"][-1]
        self.assertIsInstance(row.get("fp"), str)

    def test_load_fingerprints_raises_when_the_ledger_cannot_be_read(self):
        with self.assertRaises(OSError):
            manager_ledger.load_fingerprints(self.tmp / "missing" / ".manager-ledger.jsonl")


class OutcomeTests(Base):
    def setUp(self):
        super().setUp()
        self.stalled = self.tmp / "stalled-ledger.jsonl"
        saved = os.environ.get(manager.STALLED_LEDGER_ENV)
        os.environ[manager.STALLED_LEDGER_ENV] = str(self.stalled)
        self.addCleanup(lambda: os.environ.__setitem__(manager.STALLED_LEDGER_ENV, saved))
        self.put("blocked", "t-pend", {"status": "blocked"})

    def escalated(self, task="t-pend", fix="fix-1", **over):
        row = {"at": "2026-11-14T10:00:00Z", "project": "alpha", "taskId": task, "outcome": "ESCALATE-MECHANISM", "phase": "result", "filedTaskId": fix}
        row.update(over)
        with self.stalled.open("a") as f:
            f.write(json.dumps(row) + "\n")

    def mrows(self):
        from server.core import manager_ledger
        return manager_ledger.rows(self.slug, self.root)

    def later(self, days):
        return manager.tick(self.root, NOW + timedelta(days=days), "on")

    def test_fix_for_reads_only_a_result_row_of_that_task_that_names_a_filed_task_and_the_newest_wins(self):
        self.assertIsNone(manager.fix_for("t-pend"))                                   # no ledger file
        self.escalated(phase="intent")
        self.escalated(task="t-pend-2")
        self.escalated(outcome="HOLD-FOR-OWNER")
        self.escalated(fix="")
        self.stalled.open("a").write("t-pend ESCALATE-MECHANISM not json\n")
        self.assertIsNone(manager.fix_for("t-pend"))
        self.escalated(fix="fix-old")
        self.escalated(fix="fix-new")
        self.assertEqual(manager.fix_for("t-pend"), {"fix": "fix-new", "project": "alpha"})

    def test_link_records_the_friction_and_the_dependency_once_and_dry_run_records_nothing(self):
        self.escalated()
        dry = self.tick("dry-run")
        self.assertEqual((dry["outcome"], dry["done"]), ("link", "dry-run: nothing done"))
        self.assertEqual(self.mrows(), [])
        r = self.later(2)
        self.assertEqual((r["outcome"], r["done"]), ("link", "recorded: waits on fix-1"))
        rows = self.mrows()
        self.assertEqual([(x["kind"], x.get("id"), x.get("state"), x.get("outcome")) for x in rows], [("friction", "fix-1", "open", None), ("decision", None, None, "LINK")])
        self.assertEqual(rows[1]["evidence"], {"key": "FF-1", "fix": "fix-1", "fixProject": "alpha"})
        self.assertEqual(self.posts, [])

    def test_track_fix_adds_a_hit_per_wake_and_sets_the_FIX_task_premium_at_the_third_hit_only(self):
        self.escalated()
        self.assertEqual(self.later(0)["outcome"], "link")
        done = [self.later(n)["done"] for n in (2, 4, 6, 8)]
        self.assertEqual(done, ["hit 1 on fix-1", "hit 2 on fix-1", "hit 3: the fix fix-1 set premium", "hit 4 on fix-1"])
        self.assertEqual(len(self.posts), 1)
        self.assertIn("/api/task-anywhere/fix-1/premium-priority?project=/r/alpha", self.posts[0])
        self.assertNotIn("premium", self.items()["FF-1"]["meta"])                    # the piece itself is not touched
        self.assertEqual(self.later(8)["result"], "idle")                             # the same decision is not repeated within a day

    def test_once_the_fix_is_merged_the_manager_leaves_the_piece_to_the_stalled_task_worker(self):
        self.escalated()
        self.assertEqual(self.later(0)["outcome"], "link")
        self.put("done", "fix-1", {"status": "done", "mergedAt": "2026-11-15T00:00:00Z"})
        self.assertEqual(self.later(2)["result"], "idle")
        self.assertEqual([x["kind"] for x in self.mrows()], ["friction", "decision"])

    def test_refile_is_ledgered_and_a_second_vanishing_goes_to_the_owner_as_a_gate_with_a_mirror_note(self):
        (self.pipe / "queue" / "blocked" / "t-pend.json").unlink()
        first = self.later(0)
        self.assertEqual(first["outcome"], "refile")
        self.assertEqual([(x["kind"], x["outcome"], x["evidence"]["key"]) for x in self.mrows()], [("decision", "REFILE", "FF-1")])
        second = self.later(2)                                                         # the new task id is in no queue folder either
        self.assertEqual((second["outcome"], second["done"]), ("ask-owner", "owner gate recorded"))
        gate = self.mrows()[-1]
        self.assertEqual((gate["kind"], gate["id"], gate["gateKind"], gate["evidence"]["refiled"]), ("gate", "FF-1", "owner-click", 1))
        self.assertIn("press File", gate["click"])
        notes = (self.root / self.slug / "notes.md").read_text()
        self.assertEqual(notes.count("OWNER: the task vanished again"), 1)
        self.assertEqual(len(self.calls), 1)                                           # filed again exactly once

    def test_a_carried_task_that_left_the_queue_is_not_filed_again(self):
        checklist.set_carried(self.slug, "FF-1", True, self.root, now=NOW.strftime("%Y-%m-%dT%H:%M:%SZ"))
        (self.pipe / "queue" / "blocked" / "t-pend.json").unlink()
        self.later(0)
        self.assertEqual((self.mrows(), self.calls), ([], []))

    def test_an_outcome_outside_the_closed_list_is_logged_and_held(self):
        acted = []
        orig = manager._act
        manager._act = lambda *a, **k: acted.append(a) or "x"
        self.addCleanup(lambda: setattr(manager, "_act", orig))
        r = manager.tick(self.root, NOW, "on", decider=lambda *a: {"outcome": "merge-it", "reason": "invented"})
        self.assertEqual((r["outcome"], r["done"]), ("merge-it", "error: unknown outcome, held (nothing done)"))
        self.assertEqual(acted, [])
        self.assertEqual([x["kind"] for x in self.ledger()], ["intent", "result"])
        self.assertEqual(manager.tick(self.root, NOW, "on", decider=lambda *a: {"outcome": "merge-it", "reason": "invented"})["result"], "idle")


class HardLimitTests(unittest.TestCase):
    SRC = (Path(__file__).resolve().parents[1] / "server" / "core" / "manager.py").read_text(encoding="utf-8")

    def act_source(self):
        start = self.SRC.index("def _act(")
        return self.SRC[start:self.SRC.index("\ndef ", start + 10)]

    def test_the_actions_act_can_take_are_exactly_the_listed_ones(self):
        import re
        calls = set(re.findall(r"\b(status\.\w+|filing\.\w+|store\.\w+|manager_ledger\.\w+|checklist\.\w+|grill\.\w+|_note)\(", self.act_source()))
        reads = {"store.read_file", "checklist.parse", "checklist.items", "checklist.pieces", "checklist.render", "checklist.update_piece", "grill.target_repo",
                 "filing.project_for", "filing.filed_repo", "manager_ledger.friction_state", "manager_ledger.premium_due"}
        writes = calls - reads
        self.assertEqual(writes, {"status.sync", "filing.set_flag", "filing._post", "filing.file_item", "store.write_file", "manager_ledger.append", "manager_ledger.add_hit", "_note"})
        self.assertEqual(len(manager.ACTIONS), len(writes))
        posts = set(re.findall(r"filing\._post\(f\"([^\"{]*\{[^}]*\}[^\"?]*)", self.act_source()))
        self.assertTrue(posts and all(p.endswith("/premium-priority") for p in posts), posts)   # the only route _act posts to

    def test_the_module_has_no_way_to_run_a_command_merge_discard_archive_push_restart_or_record_a_verdict(self):
        code = "\n".join(l.split("#")[0] for l in self.SRC.split('"""', 2)[2].splitlines())       # the code, without the module docstring and comments
        for word in ("subprocess", "os.system", "/merge", "/verdicts", "/archive", "/discard", "git ", "restart", "/requeue", "unlink(", "rmtree"):
            self.assertNotIn(word, code, word)


class ScanSessionTickTests(Base):
    """2026-12-24: one drain pass parsed 184,515 records because tick() judged outside a resolve_task scan session. The judging part of a tick
    (candidates, file_next.decide, gather_facts + decider) runs inside ONE session; the session is closed before _act runs."""

    def archived_fixture(self):
        filed = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")
        arch = self.pipe / "queue" / "done" / "_archived_no_action"
        arch.mkdir(parents=True)
        for tid in ("t-arch-1", "t-arch-2"):
            (arch / f"{tid}.json").write_text(json.dumps({"id": tid, "title": tid, "status": "done"}))
        for n in range(3):                                           # records whose titles a missed id has to read
            self.put("done", f"other-{n}", {"id": f"other-{n}", "title": f"Other {n}", "status": "done"})
        store.write_file(self.slug, "checklist.md",
                         f"# Checklist: Thing\n\n- [ ] FF-1 A <!-- task: t-arch-1 filed: {filed} deps: -->\n"
                         f"- [ ] FF-2 B <!-- task: t-arch-2 filed: {filed} deps: -->\n"
                         f"- [ ] FF-3 C <!-- task: t-gone filed: {filed} deps: -->\n", self.root)

    def counting_title(self):
        from server.core import resolve_task
        reads: dict[str, int] = {}
        real = resolve_task._title

        def counting(path):
            key = str(path)
            if resolve_task._SCAN is None or key not in resolve_task._SCAN["titles"]:     # a real read of the record, not a cache hit
                reads[key] = reads.get(key, 0) + 1
            return real(path)
        patcher = mock.patch.object(resolve_task, "_title", counting)
        patcher.start()
        self.addCleanup(patcher.stop)
        return reads

    def test_tick_reads_each_record_once(self):
        from server.core import resolve_task
        self.archived_fixture()
        labels = {c["item"]: c["label"] for c in manager.candidates(self.root)}
        self.assertEqual((labels["FF-1"], labels["FF-2"], labels["FF-3"]), ("archived", "archived", None))
        reads = self.counting_title()
        gathered = []
        real_gather = manager.gather_facts

        def spy(*a, **k):
            gathered.append(a[3])
            return real_gather(*a, **k)
        with mock.patch.object(manager, "gather_facts", spy):
            r = manager.tick(self.root, NOW, "dry-run", decider=lambda *a: {"outcome": "ok", "reason": ""})
        self.assertEqual(r["result"], "idle")
        self.assertEqual(gathered.count("archived"), 2, "both archived candidates were judged (status.sync dry run)")
        self.assertTrue(reads, "the missed id needed the title lookup")
        self.assertEqual({k: v for k, v in reads.items() if v > 1}, {}, "every record title is read at most once per tick")
        self.assertIsNone(resolve_task._SCAN)

    def test_act_runs_outside_scan_session(self):
        from server.core import resolve_task
        self.put("blocked", "t-pend", {"status": "blocked"})
        seen = []
        real_act = manager._act

        def rec(*a, **k):
            seen.append(resolve_task._SCAN)
            return real_act(*a, **k)
        judged = []

        def decider(*a):
            judged.append(resolve_task._SCAN is not None)
            return manager.decide(*a)
        with mock.patch.object(manager, "_act", rec):
            r = manager.tick(self.root, NOW, "on", decider=decider)
        self.assertEqual(r["outcome"], "flag")
        self.assertEqual(judged, [True], "judging runs inside the session")
        self.assertEqual(seen, [None], "_act runs with no session open")
        self.assertIsNone(resolve_task._SCAN)

    def test_file_next_action_runs_after_session(self):
        from server.core import file_next, resolve_task
        seen, decided = [], []

        def fake_decide(cands, root=None, env=None, seen=frozenset(), critical=()):
            decided.append(resolve_task._SCAN is not None)
            return {"slug": self.slug, "key": "FF-1", "outcome": "file-next", "reason": "next item"}

        def rec(*a, **k):
            seen.append(resolve_task._SCAN)
            return "filed FF-1 as t-x"
        with mock.patch.object(file_next, "decide", fake_decide), mock.patch.object(manager, "_act", rec):
            r = self.tick("on", env_overrides={"FEATUREFORGE_MANAGER_FILE_NEXT": "on"})
        self.assertEqual((r["result"], r["outcome"], r["done"]), ("handled", "file-next", "filed FF-1 as t-x"))
        self.assertEqual(decided, [True])
        self.assertEqual(seen, [None])
        self.assertEqual([x["kind"] for x in self.ledger()], ["intent", "result"])
        self.assertIsNone(resolve_task._SCAN)

    def test_decider_raises_session_closed_earlier_actions_kept(self):
        from server.core import resolve_task
        old = (NOW - timedelta(minutes=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
        new = (NOW - timedelta(minutes=130)).strftime("%Y-%m-%dT%H:%M:%SZ")
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 A <!-- task: t-a filed: {old} deps: -->\n- [ ] FF-2 B <!-- task: t-b filed: {new} deps: -->\n", self.root)
        self.put("blocked", "t-a", {"status": "blocked"})
        self.put("blocked", "t-b", {"status": "blocked"})
        seen = []

        def rec(*a, **k):
            seen.append((a[2], resolve_task._SCAN))
            return "note written"

        def decider(label, record, *a):                               # candidate 1 (t-a) gets a flag, candidate 2 (t-b) raises
            if record.get("status") == "blocked" and decider.calls:
                raise RuntimeError("decider broke")
            decider.calls += 1
            return {"outcome": "flag", "reason": "blocked"}
        decider.calls = 0
        with mock.patch.object(manager, "_act", rec):
            r = manager.tick(self.root, NOW, "on", decider=decider)
        self.assertEqual((r["item"], r["outcome"]), ("FF-1", "flag"))
        self.assertEqual(seen, [("FF-1", None)], "candidate 1 is acted on, outside the session")
        self.assertIsNone(resolve_task._SCAN)
        # The next tick judges candidate 2 first (1 is on record): the decider raises, the session is closed, the abort is said, nothing acted.
        err = io.StringIO()
        with mock.patch.object(manager, "_act", rec), contextlib.redirect_stderr(err):
            with self.assertRaises(RuntimeError):
                manager.tick(self.root, NOW, "on", decider=decider)
        self.assertIsNone(resolve_task._SCAN)
        self.assertIn("manager.judge_aborted: RuntimeError", err.getvalue())
        self.assertEqual(seen, [("FF-1", None)])


if __name__ == "__main__":
    unittest.main()


class UnitsFiledToAnotherRepo(Base):
    """2026-12-02 (carried by hand): the manager looks each item/piece task up in the pipeline it was filed to (the item's Repo line, the piece's repo),
    not always the feature's -- 'Critical state' FF-10 (Repo: feature-forge) was re-filed because its task was looked for in agent-manager."""

    def setUp(self):
        super().setUp()
        self.pipe2 = self.tmp / "pipe2"
        for s in ("adhoc", "pending", "review", "blocked", "done"):
            (self.pipe2 / "queue" / s).mkdir(parents=True)
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"},
                                   {"repoRoot": "/r/beta", "pipelineDir": str(self.pipe2), "domainsPath": "y", "label": "beta"}]))
        self.filed = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def put2(self, state, tid, rec):
        (self.pipe2 / "queue" / state / f"{tid}.json").write_text(json.dumps(rec))

    def test_an_item_with_its_own_repo_line_is_found_in_that_repo_and_not_refiled(self):
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-beta filed: {self.filed} deps: -->\n  Repo: beta\n  the text\n", self.root)
        self.put2("pending", "t-beta", {"status": "pending"})
        [c] = manager.candidates(self.root)
        self.assertEqual((c["item"], c["label"]), ("FF-1", "pending"))
        self.tick("on")
        self.assertEqual(self.calls, [], "nothing re-filed")
        self.assertEqual(self.items()["FF-1"]["meta"]["task"], "t-beta")

    def test_a_piece_with_its_own_repo_is_found_in_that_repo(self):
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 Step <!-- filed: {self.filed} deps: -->\n"
                         f"  - [ ] 1a First <!-- task: p-beta filed: {self.filed} -->\n    Repo: beta\n", self.root)
        self.put2("review", "p-beta", {"status": "review"})
        [c] = manager.candidates(self.root)
        self.assertEqual((c["item"], c["label"]), ("FF-1/1a", "review"))

    def test_an_item_without_a_repo_line_is_still_looked_up_in_the_feature_repo(self):
        self.put2("pending", "t-pend", {"status": "pending"})          # the same id in ANOTHER repo must not count
        [c] = manager.candidates(self.root)
        self.assertEqual(c["label"], None)
        self.put("pending", "t-pend", {"status": "pending"})
        [c] = manager.candidates(self.root)
        self.assertEqual(c["label"], "pending")

    def test_an_unregistered_repo_line_falls_back_to_the_feature_repo(self):
        store.write_file(self.slug, "checklist.md", f"# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-x filed: {self.filed} deps: -->\n  Repo: nowhere\n", self.root)
        self.put("pending", "t-x", {"status": "pending"})
        [c] = manager.candidates(self.root)
        self.assertEqual(c["label"], "pending")
