"""Tests for server/core/filing.py: the polling lint, the task text, filing an item through a fake queue script and a fake
dashboard, the dependency order, and the premium and cloud flags. Plain unittest, standard library only."""
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import checklist, filing, grill, store

CHECKLIST = """# Checklist: Thing

- [x] FF-1 Scaffold <!-- manual: true merged: abc1234 -->
- [ ] FF-2 Build the core <!-- premium: true deps: FF-1 -->
  Write core.py with tests.
- [ ] FF-3 Wire it <!-- deps: FF-2 -->
- [ ] FF-4 Watch things <!-- deps: FF-1 -->
  Check the folder every 5 minutes.
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        self.slug = store.create_feature("Thing", "build a thing\nrepo: alpha", self.root)
        store.write_file(self.slug, "checklist.md", CHECKLIST, self.root)
        store.write_file(self.slug, "plan.md", "# Plan\n\nBuild it in two steps.", self.root)
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline", "domainsPath": "/p/alpha-pipeline/d.json", "label": "alpha"}]))
        self.calls, self.posts = [], []

        def fake_run(cmd, **kw):
            self.calls.append((cmd, kw))
            n = len(self.calls)
            if self.should_fail or n == self.fail_on_call:
                return SimpleNamespace(returncode=1, stdout="", stderr="boom")
            return SimpleNamespace(returncode=0, stdout=f"queued adhoc task: /p/alpha-pipeline/queue/adhoc/adhoc-task-{n}.json\n", stderr="")

        def fake_open(req, timeout=None):
            self.posts.append((req.full_url, json.loads(req.data.decode())))
            if self.post_fail:
                raise OSError("down")
            return io.BytesIO(b"{}")
        self.should_fail = self.post_fail = False
        self.fail_on_call = None
        saved = (filing.runner, filing._urlopen, os.environ.get("FEATUREFORGE_PROJECTS"))
        filing.runner, filing._urlopen = fake_run, fake_open
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)

        def restore():
            filing.runner, filing._urlopen = saved[0], saved[1]
            if saved[2] is None:
                os.environ.pop("FEATUREFORGE_PROJECTS", None)
            else:
                os.environ["FEATUREFORGE_PROJECTS"] = saved[2]
        self.addCleanup(restore)

    def items(self):
        return {i["id"]: i for i in checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root)))}

    def file(self, item, **kw):
        return filing.file_item(self.slug, item, root=self.root, **kw)


class LintTests(unittest.TestCase):
    def test_polling_language_is_found(self):
        for text in ("use setInterval to refresh", "poll the queue", "check every 5 minutes", "run from cron", "while True: sleep(1)", "sleep(3)"):
            with self.subTest(text=text):
                self.assertTrue(filing.lint(text), text)

    def test_a_files_part_that_is_prose_warns_and_is_named(self):
        r = filing.lint("Files: src/a.js, src/a.test.js. Pure function x")
        self.assertTrue(any("src/a.test.js. Pure function x" in w for w in r), r)

    def test_a_files_line_with_new_mark_and_paths_does_not_warn(self):
        self.assertEqual(filing.lint("Files: src/a.js (new), src/b.py"), [])

    def test_a_text_without_a_files_line_gives_no_files_warning(self):
        self.assertEqual(filing.lint("Do the thing in core.py. Pure function x"), [])

    def test_a_files_line_with_a_full_stop_after_the_last_path_does_not_warn(self):
        self.assertEqual(filing.lint("Files: src/a.js, src/b.py."), [])

    def test_trigger_language_is_clean(self):
        self.assertEqual(filing.lint("wake on the task-state event and write the file"), [])

    def test_the_standard_clause_does_not_trip_the_lint(self):
        self.assertEqual(filing.lint("do the thing. " + filing.STANDARD_CLAUSE), [])

    def test_a_negated_polling_word_is_not_flagged(self):
        for text in ("do not add a new sleep loop", "add no new timer", "never poll the queue", "without cron", "instead of a sleep loop, wake on the event"):
            with self.subTest(text=text):
                self.assertEqual(filing.lint(text), [])

    def test_negated_no_poll_is_not_flagged(self):
        self.assertEqual(filing.lint("add no poll to the worker"), [])

    def test_negated_nothing_polls_is_not_flagged(self):
        self.assertEqual(filing.lint("nothing polls the queue"), [])

    def test_negated_not_poll_is_not_flagged(self):
        self.assertEqual(filing.lint("do not poll the queue"), [])

    def test_negated_never_poll_is_not_flagged(self):
        self.assertEqual(filing.lint("never poll the queue"), [])

    def test_negated_without_polling_is_not_flagged(self):
        self.assertEqual(filing.lint("without polling, wake on the event"), [])

    def test_negated_does_not_poll_is_not_flagged(self):
        self.assertEqual(filing.lint("the worker does not poll the queue"), [])

    def test_double_negation_not_never_poll(self):
        # Double-negation edge case: "do not never poll the queue" contains two
        # negation words ("not", "never") before "poll". The current implementation
        # only checks for the FIRST negation word in the clause, so it treats the
        # clause as negated and suppresses the warning -- even though a strict
        # reading of double negation would imply the opposite. This test pins the
        # current behavior so the edge case is explicit and ready for a decision
        # on whether to handle it.
        self.assertEqual(filing.lint("do not never poll the queue"), [])

    def test_a_negated_phrase_and_an_unnegated_poll_in_one_clause_still_warns(self):
        # One clause, no comma or full stop: 'instead of' negates only what comes after it, so the poll before it still warns.
        self.assertTrue(filing.lint("poll every 5 minutes instead of a trigger"))
        self.assertTrue(filing.lint("the worker polls the queue instead of waiting"))

    def test_negated_no_polling_is_not_flagged(self):
        self.assertEqual(filing.lint("no polling, the file is read on demand"), [])

    def test_negated_instead_of_polling_is_not_flagged(self):
        self.assertEqual(filing.lint("wake on events instead of polling the queue"), [])

    def test_affirmative_polls_every_5_seconds_warns(self):
        self.assertTrue(filing.lint("polls the file every 5 seconds"))

    def test_affirmative_worker_polls_the_queue_warns(self):
        self.assertTrue(filing.lint("the worker polls the queue"))

    def test_affirmative_polls_then_sleeps_warns(self):
        self.assertTrue(filing.lint("it polls and then sleeps"))

    def test_negation_in_an_earlier_clause_does_not_exempt_a_later_poll(self):
        self.assertTrue(filing.lint("Nothing else changes; the worker polls the queue"))

    def test_an_unnegated_match_still_warns_beside_a_negated_one(self):
        self.assertTrue(filing.lint("do not add a sleep loop, but poll every 5 minutes"))
        self.assertTrue(filing.lint("run a cron job"))
        self.assertTrue(filing.lint("poll every 5 minutes"))


class RecordTextTests(Base):
    def test_text_has_the_job_the_deps_the_plan_and_the_clause(self):
        t = filing.record_text(self.slug, "FF-2", self.root)
        for needle in ("FF-2 of feature 'thing': Build the core", "Repo: alpha.", "Write core.py with tests.", "waits for: FF-1",
                       "Build it in two steps.", filing.STANDARD_CLAUSE):
            with self.subTest(needle=needle):
                self.assertIn(needle, t)

    def test_a_plan_of_exactly_the_cut_length_is_not_cut(self):
        store.write_file(self.slug, "plan.md", "x" * 3500, self.root)
        t = filing.record_text(self.slug, "FF-2", self.root)
        self.assertNotIn("[plan cut here]", t)

    def test_a_plan_one_character_over_the_cut_length_is_cut(self):
        store.write_file(self.slug, "plan.md", "x" * 3501, self.root)
        t = filing.record_text(self.slug, "FF-2", self.root)
        self.assertIn("[plan cut here]", t)

    def test_a_long_plan_is_cut(self):
        store.write_file(self.slug, "plan.md", "x" * 9000, self.root)
        t = filing.record_text(self.slug, "FF-2", self.root)
        self.assertIn("[plan cut here]", t)
        self.assertLess(len(t), 5200)


class FileItemTests(Base):
    def test_a_filed_item_and_every_filed_piece_carry_the_features_slug(self):
        self.file("FF-2")
        cmd = self.calls[0][0]
        self.assertEqual(cmd[cmd.index("--feature-slug") + 1], self.slug)
        self.assertEqual(cmd.count("--feature-slug"), 1)

    def test_queue_task_adds_no_feature_slug_when_none_is_given(self):
        filing._queue_task({"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline", "domainsPath": "/p/alpha-pipeline/d.json"}, "T", "text", "from", [])
        self.assertNotIn("--feature-slug", self.calls[0][0])

    def test_filing_runs_the_queue_script_in_the_target_pipeline_and_stamps_the_item(self):
        r = self.file("FF-2")
        cmd, kw = self.calls[0]
        self.assertTrue(cmd[1].endswith("queue-adhoc-task.js"))
        self.assertEqual(cmd[cmd.index("--title") + 1], "FF-2 Build the core")
        self.assertNotIn("--depends-on", cmd)                    # FF-1 was done by hand: nothing to wait for
        self.assertEqual(kw["env"]["AGENT_MANAGER_PIPELINE_DIR"], "/p/alpha-pipeline")
        self.assertEqual(kw["env"]["AGENT_MANAGER_REPO_ROOT"], "/r/alpha")
        it = self.items()["FF-2"]
        self.assertEqual(it["meta"]["task"], "adhoc-task-1")
        self.assertTrue(it["meta"]["filed"])
        self.assertTrue(checklist.is_locked(it))
        self.assertEqual(r["task"], "adhoc-task-1")

    def test_the_prompt_context_file_holds_the_task_text(self):
        seen = {}
        orig = filing.runner

        def spy(cmd, **kw):
            seen["pc"] = json.loads(Path(cmd[cmd.index("--prompt-context-file") + 1]).read_text())
            return orig(cmd, **kw)
        filing.runner = spy
        self.file("FF-2")
        self.assertIn(filing.STANDARD_CLAUSE, seen["pc"]["rawText"])
        self.assertEqual(seen["pc"]["raisedFrom"], "feature-forge:thing/FF-2")

    def test_premium_is_set_through_the_dashboard_after_filing(self):
        r = self.file("FF-2")
        self.assertTrue(r["premium"])
        url, body = self.posts[0]
        self.assertIn("/api/task-anywhere/adhoc-task-1/premium-priority?project=/r/alpha", url)
        self.assertEqual(body["enabled"], True)

    def test_an_item_that_is_not_premium_files_without_a_premium_call(self):
        self.file("FF-2")
        self.assertEqual(len(self.posts), 1)
        r = self.file("FF-3")
        self.assertFalse(r["premium"])
        self.assertEqual(len(self.posts), 1)
        cmd = self.calls[1][0]
        self.assertEqual(cmd[cmd.index("--depends-on") + 1], "adhoc-task-1")

    def test_a_dashboard_failure_keeps_the_filing_and_reports_it(self):
        self.post_fail = True
        r = self.file("FF-2")
        self.assertIn("premiumError", r)
        self.assertEqual(self.items()["FF-2"]["meta"]["task"], "adhoc-task-1")

    def test_an_item_can_only_be_filed_after_the_items_it_waits_for(self):
        with self.assertRaisesRegex(filing.FilingError, "file FF-2 first"):
            self.file("FF-3")
        self.assertEqual(self.calls, [])
        self.file("FF-2")
        self.file("FF-3")
        cmd = self.calls[1][0]
        self.assertEqual(cmd[cmd.index("--depends-on") + 1], "adhoc-task-1")

    def test_filing_by_hand_warns_about_an_unmerged_prerequisite_in_another_repo_and_files(self):
        store.write_file(self.slug, "checklist.md", "# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-x filed: 2026-12-01T00:00:00Z -->\n  Repo: beta\n- [ ] FF-2 Two <!-- deps: FF-1 -->\n", self.root)
        r = self.file("FF-2")
        self.assertTrue(any("FF-1" in w and "beta" in w and "not merged" in w and "will not wait" in w for w in r["warnings"]), r["warnings"])
        self.assertTrue(self.items()["FF-2"]["meta"]["task"])

    def test_a_same_repo_prerequisite_gives_no_such_warning(self):
        store.write_file(self.slug, "checklist.md", "# Checklist: Thing\n\n- [ ] FF-1 One <!-- task: t-x filed: 2026-12-01T00:00:00Z -->\n- [ ] FF-2 Two <!-- deps: FF-1 -->\n", self.root)
        r = self.file("FF-2")
        self.assertFalse(any("not merged" in w for w in r["warnings"]), r["warnings"])

    def test_polling_language_needs_an_explicit_accept(self):
        with self.assertRaisesRegex(filing.FilingError, "polling language"):
            self.file("FF-4")
        self.assertEqual(self.calls, [])
        r = self.file("FF-4", accept_lint=True)
        self.assertIn("'every N <unit>'", r["warnings"])
        self.assertTrue(set(r["warnings"]) <= {"'every N <unit>'", "size not checked"}, r["warnings"])
        self.assertEqual(len(self.calls), 1)

    def test_refusals_leave_the_checklist_untouched(self):
        before = store.read_file(self.slug, "checklist.md", self.root)
        self.file("FF-2")
        for item, msg in (("FF-2", "already filed"), ("FF-1", "already done"), ("FF-9", "no such item")):
            with self.subTest(item=item):
                with self.assertRaisesRegex(filing.FilingError, msg):
                    self.file(item)
        self.should_fail = True
        with self.assertRaisesRegex(filing.FilingError, "could not be queued: boom"):
            self.file("FF-3")
        self.assertNotIn("FF-3 Wire it <!-- task", store.read_file(self.slug, "checklist.md", self.root))
        self.assertNotEqual(before, store.read_file(self.slug, "checklist.md", self.root))

    def test_no_repo_or_unregistered_repo_is_refused(self):
        store.write_file(self.slug, "request.md", "# Thing\n\nno repo here", self.root)
        with self.assertRaisesRegex(filing.FilingError, "choose the repo"):
            self.file("FF-2")
        store.write_file(self.slug, "request.md", "# Thing\n\nrepo: gamma", self.root)
        with self.assertRaisesRegex(filing.FilingError, "not a registered"):
            self.file("FF-2")


PIECES_CHECKLIST = """# Checklist: Thing

- [x] FF-1 By hand <!-- manual: true -->
- [ ] FF-2 Step with pieces <!-- premium: true deps: FF-1 -->
  Context line about the step.
  - [ ] 2a First piece
    Do the first thing in core.py.
  - [ ] 2b Second piece
    Do the second thing in app.py.
  - [ ] 2c Third piece
- [ ] FF-3 After the step <!-- deps: FF-2 -->
"""


class PieceFilingTests(Base):
    def setUp(self):
        super().setUp()
        store.write_file(self.slug, "checklist.md", PIECES_CHECKLIST, self.root)

    def pieces(self, item="FF-2"):
        return {p["id"]: p for p in checklist.pieces(self.items()[item])}

    def deps_of(self, call):
        cmd = call[0]
        return cmd[cmd.index("--depends-on") + 1] if "--depends-on" in cmd else None

    def test_an_item_with_pieces_files_one_task_per_piece_in_a_chain(self):
        r = self.file("FF-2")
        self.assertEqual([x["piece"] for x in r["pieces"]], ["2a", "2b", "2c"])
        self.assertEqual(r["task"], "adhoc-task-3")
        self.assertEqual([self.deps_of(c) for c in self.calls], [None, "adhoc-task-1", "adhoc-task-2"])       # FF-1 was done by hand
        self.assertEqual([c[0][c[0].index("--title") + 1] for c in self.calls], ["FF-2/2a First piece", "FF-2/2b Second piece", "FF-2/2c Third piece"])
        self.assertEqual([c[0][c[0].index("--feature-slug") + 1] for c in self.calls], [self.slug] * 3)          # every piece carries the feature's slug

    def test_each_piece_line_is_stamped_and_the_item_is_locked_without_an_item_task(self):
        self.file("FF-2")
        ps = self.pieces()
        self.assertEqual([ps[k]["meta"]["task"] for k in "2a 2b 2c".split()], ["adhoc-task-1", "adhoc-task-2", "adhoc-task-3"])
        self.assertTrue(all(p["meta"]["filed"].endswith("Z") for p in ps.values()))
        it = self.items()["FF-2"]
        self.assertNotIn("task", it["meta"])
        self.assertTrue(checklist.is_locked(it))
        self.assertEqual(ps["2a"]["body"], "Do the first thing in core.py.")                       # the piece text survived the stamp

    def test_the_task_text_is_the_pieces_own_text_with_the_step_for_context(self):
        seen = []
        orig = filing.runner

        def spy(cmd, **kw):
            seen.append(json.loads(Path(cmd[cmd.index("--prompt-context-file") + 1]).read_text())["rawText"])
            return orig(cmd, **kw)
        filing.runner = spy
        self.file("FF-2")
        self.assertIn("Do the first thing in core.py.", seen[0])
        self.assertIn("part of FF-2 (Step with pieces): Context line about the step.", seen[0])
        self.assertNotIn("Do the second thing", seen[0])
        self.assertIn("comes after 2a (First piece)", seen[1])
        self.assertIn("(no further detail in the checklist piece)", seen[2])
        self.assertTrue(all(filing.STANDARD_CLAUSE in t for t in seen))

    def test_the_steps_premium_flag_reaches_every_piece_task(self):
        r = self.file("FF-2")
        self.assertTrue(r["premium"])
        self.assertEqual(len(self.posts), 3)
        self.assertEqual(sorted(u.split("/api/task-anywhere/")[1].split("/")[0] for u, _ in self.posts), ["adhoc-task-1", "adhoc-task-2", "adhoc-task-3"])

    def test_one_piece_can_be_filed_alone_but_only_in_order(self):
        with self.assertRaisesRegex(filing.FilingError, "file 2a first"):
            self.file("FF-2", piece="2b")
        self.assertEqual(self.calls, [])
        self.assertEqual([x["piece"] for x in self.file("FF-2", piece="2a")["pieces"]], ["2a"])
        self.file("FF-2", piece="2b")
        self.assertEqual(self.deps_of(self.calls[1]), "adhoc-task-1")
        with self.assertRaisesRegex(filing.FilingError, "2a is already filed as adhoc-task-1"):
            self.file("FF-2", piece="2a")

    def test_filing_again_files_only_what_is_left_and_chains_to_the_last_filed_piece(self):
        self.file("FF-2", piece="2a")
        r = self.file("FF-2")
        self.assertEqual([x["piece"] for x in r["pieces"]], ["2b", "2c"])
        self.assertEqual(self.deps_of(self.calls[1]), "adhoc-task-1")
        with self.assertRaisesRegex(filing.FilingError, "no unfiled pieces"):
            self.file("FF-2")

    def test_a_piece_added_to_a_filed_item_can_be_filed(self):
        self.file("FF-2")
        checklist.apply(self.slug, {"ops": [{"op": "change", "id": "FF-2", "pieces": ["Late piece"]}]}, None, self.root)
        r = self.file("FF-2")
        self.assertEqual([x["piece"] for x in r["pieces"]], ["2d"])
        self.assertEqual(self.deps_of(self.calls[-1]), "adhoc-task-3")

    def test_a_step_waiting_on_a_step_with_pieces_waits_for_its_last_piece(self):
        with self.assertRaisesRegex(filing.FilingError, "file FF-2 first"):
            self.file("FF-3")
        self.file("FF-2")
        self.calls.clear()
        self.file("FF-3")
        self.assertEqual(self.deps_of(self.calls[0]), "adhoc-task-3")

    def test_pieces_done_by_hand_add_no_dependency(self):
        store.write_file(self.slug, "checklist.md", PIECES_CHECKLIST.replace("- [ ] 2a First piece", "- [x] 2a First piece <!-- merged: abc1234 -->"), self.root)
        r = self.file("FF-2")
        self.assertEqual([x["piece"] for x in r["pieces"]], ["2b", "2c"])
        self.assertIsNone(self.deps_of(self.calls[0]))
        self.assertEqual(self.deps_of(self.calls[1]), "adhoc-task-1")

    def test_a_done_earlier_piece_means_the_step_dependencies_are_met_too(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-1 Base <!-- task: t-base filed: 2026-11-14T00:00:00Z deps: -->\n"
                "- [ ] FF-2 Step <!-- deps: FF-1 -->\n  - [x] 2a Done <!-- merged: abc1234 -->\n  - [ ] 2b Next\n    text\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        self.file("FF-2")
        self.assertIsNone(self.deps_of(self.calls[0]))
        store.write_file(self.slug, "checklist.md", text.replace("- [x] 2a Done <!-- merged: abc1234 -->", "- [ ] 2a Done"), self.root)
        self.calls.clear()
        self.file("FF-2")
        self.assertEqual(self.deps_of(self.calls[0]), "t-base")                  # the first piece of a fresh step waits for what the step waits for

    def test_polling_language_in_a_piece_is_refused_before_anything_is_queued(self):
        store.write_file(self.slug, "checklist.md", PIECES_CHECKLIST.replace("Do the second thing in app.py.", "Check it every 5 minutes."), self.root)
        with self.assertRaisesRegex(filing.FilingError, "polling language"):
            self.file("FF-2")
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.file("FF-2", accept_lint=True)["pieces"]), 3)

    def test_a_failure_midway_keeps_what_was_filed_and_says_so(self):
        self.fail_on_call = 2
        with self.assertRaisesRegex(filing.FilingError, r"could not be queued: boom \(filed so far: adhoc-task-1\)"):
            self.file("FF-2")
        ps = self.pieces()
        self.assertEqual(ps["2a"]["meta"]["task"], "adhoc-task-1")
        self.assertNotIn("task", ps["2b"]["meta"])
        self.fail_on_call = None
        self.assertEqual([x["piece"] for x in self.file("FF-2")["pieces"]], ["2b", "2c"])

    def test_piece_arguments_are_checked(self):
        with self.assertRaisesRegex(filing.FilingError, "no such piece 2z"):
            self.file("FF-2", piece="2z")
        with self.assertRaisesRegex(filing.FilingError, "FF-3 has no pieces"):
            self.file("FF-3", piece="3a")
        with self.assertRaisesRegex(filing.FilingError, "no such piece"):
            filing.record_text(self.slug, "FF-2", self.root, "9z")

    def test_premium_on_a_filed_step_changes_every_unfinished_piece_task(self):
        self.file("FF-2")
        self.posts.clear()
        filing.set_flag(self.slug, "FF-2", "premium", False, self.root)
        self.assertEqual(len(self.posts), 3)
        self.assertTrue(all(body == {"enabled": False} for _, body in self.posts))
        self.assertEqual(self.items()["FF-2"]["meta"]["premium"], "false")

    def test_independent_pieces_with_after_none_get_no_inter_piece_deps(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-1 Base <!-- task: t-base filed: 2026-11-14T00:00:00Z -->\n"
                "- [ ] FF-2 Step <!-- deps: FF-1 -->\n"
                "  - [ ] 2a First <!-- after: none -->\n"
                "    Do the first thing.\n"
                "  - [ ] 2b Second <!-- after: none -->\n"
                "    Do the second thing.\n"
                "  - [ ] 2c Third <!-- after: none -->\n"
                "    Do the third thing.\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        r = self.file("FF-2")
        self.assertEqual([x["piece"] for x in r["pieces"]], ["2a", "2b", "2c"])
        self.assertEqual([self.deps_of(c) for c in self.calls], ["t-base", "t-base", "t-base"])

    def test_after_with_a_piece_label_cites_that_piece_only(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-1 Base <!-- task: t-base filed: 2026-11-14T00:00:00Z -->\n"
                "- [ ] FF-2 Step <!-- deps: FF-1 -->\n"
                "  - [ ] 2a First <!-- after: none -->\n"
                "    Do the first thing.\n"
                "  - [ ] 2b Second <!-- after: 2a -->\n"
                "    Do the second thing.\n"
                "  - [ ] 2c Third <!-- after: 2a -->\n"
                "    Do the third thing.\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        self.file("FF-2")
        self.assertEqual(self.deps_of(self.calls[0]), "t-base")
        self.assertEqual(self.deps_of(self.calls[1]), "adhoc-task-1")
        self.assertEqual(self.deps_of(self.calls[2]), "adhoc-task-1")

    def test_after_with_multiple_labels_cites_all_of_them(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-1 Base <!-- task: t-base filed: 2026-11-14T00:00:00Z -->\n"
                "- [ ] FF-2 Step <!-- deps: FF-1 -->\n"
                "  - [ ] 2a First\n"
                "    Do the first thing.\n"
                "  - [ ] 2b Second\n"
                "    Do the second thing.\n"
                "  - [ ] 2c Third <!-- after: 2a 2b -->\n"
                "    Do the third thing.\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        self.file("FF-2")
        self.assertEqual(self.deps_of(self.calls[0]), "t-base")
        self.assertEqual(self.deps_of(self.calls[1]), "adhoc-task-1")
        self.assertEqual(self.deps_of(self.calls[2]), "adhoc-task-1,adhoc-task-2")

    def test_after_referencing_an_unfiled_piece_raises(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-1 Base <!-- task: t-base filed: 2026-11-14T00:00:00Z -->\n"
                "- [ ] FF-2 Step <!-- deps: FF-1 -->\n"
                "  - [ ] 2a First <!-- after: 2b -->\n"
                "    Do the first thing.\n"
                "  - [ ] 2b Second\n"
                "    Do the second thing.\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        with self.assertRaisesRegex(filing.FilingError, "piece 2b in FF-2/2a has no task yet"):
            self.file("FF-2")
        self.assertEqual(self.calls, [])

    def test_after_referencing_an_unknown_piece_raises(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-1 Base <!-- task: t-base filed: 2026-11-14T00:00:00Z -->\n"
                "- [ ] FF-2 Step <!-- deps: FF-1 -->\n"
                "  - [ ] 2a First <!-- after: 9z -->\n"
                "    Do the first thing.\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        with self.assertRaisesRegex(filing.FilingError, "piece 9z in FF-2/2a refers to an unknown piece"):
            self.file("FF-2")
        self.assertEqual(self.calls, [])

    def test_no_after_keeps_the_chain(self):
        r = self.file("FF-2")
        self.assertEqual([x["piece"] for x in r["pieces"]], ["2a", "2b", "2c"])
        self.assertEqual([self.deps_of(c) for c in self.calls], [None, "adhoc-task-1", "adhoc-task-2"])

    def test_task_text_shows_declared_after_peers(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-1 Base <!-- task: t-base filed: 2026-11-14T00:00:00Z -->\n"
                "- [ ] FF-2 Step <!-- deps: FF-1 -->\n"
                "  - [ ] 2a First\n"
                "    Do the first thing.\n"
                "  - [ ] 2b Second <!-- after: 2a -->\n"
                "    Do the second thing.\n")
        store.write_file(self.slug, "checklist.md", text, self.root)
        seen = []
        orig = filing.runner
        def spy(cmd, **kw):
            seen.append(json.loads(Path(cmd[cmd.index("--prompt-context-file") + 1]).read_text())["rawText"])
            return orig(cmd, **kw)
        filing.runner = spy
        self.file("FF-2")
        self.assertNotIn("comes after", seen[0])
        self.assertIn("comes after 2a (First)", seen[1])
        filing.runner = orig

    def test_after_round_trips_through_checklist_parse_and_render(self):
        text = ("# Checklist: Thing\n\n- [ ] FF-2 Step\n"
                "  - [ ] 2a First <!-- after: 2b none -->\n"
                "    Do the first thing.\n"
                "  - [ ] 2b Second <!-- after: none -->\n"
                "    Do the second thing.\n")
        entries = checklist.parse(text)
        rendered = checklist.render(entries)
        self.assertIn("after: 2b none", rendered)
        self.assertIn("after: none", rendered)
        reparsed = checklist.parse(rendered)
        ps = checklist.pieces(checklist.items(reparsed)[0])
        self.assertEqual(ps[0]["meta"]["after"], "2b none")
        self.assertEqual(ps[1]["meta"]["after"], "none")


class FlagTests(Base):
    def flag(self, item, flag, value):
        return filing.set_flag(self.slug, item, flag, value, self.root)

    def test_flags_change_on_an_unfiled_item_and_nothing_is_posted(self):
        self.flag("FF-3", "premium", True)
        self.flag("FF-3", "cloud", True)
        m = self.items()["FF-3"]["meta"]
        self.assertEqual((m["premium"], m["cloud"], m["deps"]), ("true", "true", "FF-2"))
        self.flag("FF-3", "premium", False)
        self.assertEqual(self.items()["FF-3"]["meta"]["premium"], "false")
        self.assertEqual(self.posts, [])

    def test_premium_on_a_filed_item_goes_through_the_dashboard(self):
        self.file("FF-2")
        self.posts.clear()
        self.flag("FF-2", "premium", False)
        self.assertEqual(self.posts[0][1], {"enabled": False})
        self.assertEqual(self.items()["FF-2"]["meta"]["premium"], "false")
        self.assertNotIn("changed", self.items()["FF-2"]["meta"])

    def test_a_dashboard_failure_leaves_the_flag_unchanged(self):
        self.file("FF-2")
        self.post_fail = True
        with self.assertRaises(filing.FilingError):
            self.flag("FF-2", "premium", False)
        self.assertEqual(self.items()["FF-2"]["meta"]["premium"], "true")

    def test_cloud_is_fixed_once_filed_and_done_items_are_refused(self):
        self.file("FF-2")
        with self.assertRaisesRegex(filing.FilingError, "lane was fixed"):
            self.flag("FF-2", "cloud", True)
        with self.assertRaisesRegex(filing.FilingError, "is done"):
            self.flag("FF-1", "premium", True)
        with self.assertRaisesRegex(filing.FilingError, "premium or cloud"):
            self.flag("FF-3", "weird", True)


class RegistryTests(Base):
    def test_a_project_is_found_by_label_or_folder_name(self):
        self.assertEqual(filing.project_for("alpha")["pipelineDir"], "/p/alpha-pipeline")
        reg = self.tmp / "p2.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/beta", "pipelineDir": "/p/b", "domainsPath": "/p/b/d.json", "label": "other"}]))
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        self.assertEqual(filing.project_for("beta")["pipelineDir"], "/p/b")

    def test_a_missing_registry_is_an_error(self):
        os.environ["FEATUREFORGE_PROJECTS"] = str(self.tmp / "nope.json")
        with self.assertRaisesRegex(filing.FilingError, "cannot read the project registry"):
            filing.project_for("alpha")


class TwoRepoFilingTests(Base):
    """Each piece routes to the pipeline of its own repo."""

    def _make_two_repo(self, extra):
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([
            {"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline", "domainsPath": "/p/alpha-pipeline/d.json", "label": "alpha"},
            {"repoRoot": "/r/beta", "pipelineDir": "/p/beta-pipeline", "domainsPath": "/p/beta-pipeline/d.json", "label": "beta"},
        ]))
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        store.write_file(self.slug, "plan.md", "# Plan\n\nTwo repos.", self.root)
        store.write_file(self.slug, "checklist.md", extra, self.root)

    def test_each_piece_queues_to_its_own_repo_pipeline(self):
        """Two pieces, two repos: each task runs in the right pipeline env."""
        self._make_two_repo(
            "# Checklist: Thing\n\n"
            "- [ ] FF-1 Step\n"
            "  - [ ] 1a Alpha piece\n"
            "    Repo: alpha\n"
            "    Work for alpha.\n"
            "  - [ ] 1b Beta piece\n"
            "    Repo: beta\n"
            "    Work for beta.\n"
        )
        self.file("FF-1")
        pipelines = [c[1]["env"]["AGENT_MANAGER_PIPELINE_DIR"] for c in self.calls]
        self.assertEqual(pipelines, ["/p/alpha-pipeline", "/p/beta-pipeline"])

    def test_unknown_repo_blocks_the_whole_filing(self):
        """A piece naming an unregistered repo blocks before any task is queued."""
        self._make_two_repo(
            "# Checklist: Thing\n\n"
            "- [ ] FF-1 Step\n"
            "  - [ ] 1a Good\n"
            "    Repo: alpha\n"
            "    Work.\n"
            "  - [ ] 1b Bad\n"
            "    Repo: ghost\n"
            "    Work.\n"
        )
        with self.assertRaises(filing.FilingError) as ctx:
            self.file("FF-1")
        self.assertIn("unknown repo 'ghost' for piece 1b", str(ctx.exception))
        self.assertEqual(self.calls, [])

    def test_repo_header_swapped_once_for_cross_repo_piece(self):
        """When a piece targets a different repo, its 'Repo: <name>.' header replaces the feature header exactly once."""
        self._make_two_repo(
            "# Checklist: Thing\n\n"
            "- [ ] FF-1 Step\n"
            "  - [ ] 1a Alpha piece\n"
            "    Repo: alpha\n"
            "    Work for alpha.\n"
            "  - [ ] 1b Beta piece\n"
            "    Repo: beta\n"
            "    Work for beta.\n"
        )
        seen = []
        orig = filing.runner
        def spy(cmd, **kw):
            seen.append(json.loads(Path(cmd[cmd.index("--prompt-context-file") + 1]).read_text())["rawText"])
            return orig(cmd, **kw)
        filing.runner = spy
        try:
            self.file("FF-1")
            self.assertIn("Repo: alpha.", seen[0])
            self.assertNotIn("Repo: beta.", seen[0])
            self.assertIn("Repo: beta.", seen[1])
            self.assertNotIn("Repo: alpha.", seen[1])
        finally:
            filing.runner = orig

    def test_checklist_records_task_id_and_repo_per_piece(self):
        """Each piece entry in the response records the task id and the repo it was filed to."""
        self._make_two_repo(
            "# Checklist: Thing\n\n"
            "- [ ] FF-1 Step\n"
            "  - [ ] 1a Alpha piece\n"
            "    Repo: alpha\n"
            "    Work for alpha.\n"
            "  - [ ] 1b Beta piece\n"
            "    Repo: beta\n"
            "    Work for beta.\n"
        )
        r = self.file("FF-1")
        by_piece = {p["piece"]: p for p in r["pieces"]}
        self.assertEqual(by_piece["1a"]["task"], "adhoc-task-1")
        self.assertEqual(by_piece["1a"]["repo"], "alpha")
        self.assertEqual(by_piece["1b"]["task"], "adhoc-task-2")
        self.assertEqual(by_piece["1b"]["repo"], "beta")
        # The checklist now carries the repo alongside task/filed.
        entries = checklist.parse(store.read_file(self.slug, "checklist.md", self.root))
        it = next(i for i in checklist.items(entries) if i["id"] == "FF-1")
        ps = checklist.pieces(it)
        self.assertEqual(next(p for p in ps if p["id"] == "1a")["meta"]["repo"], "alpha")
        self.assertEqual(next(p for p in ps if p["id"] == "1b")["meta"]["repo"], "beta")


class ItemRepoLineTests(Base):
    """FF-3: an item with no pieces honours its own Repo line.

    The item-level Repo line is read BEFORE piece routing, so an unknown repo
    here raises NotRegisteredError (not FilingError) with the exact message
    produced by project_for. Items with pieces keep routing per-piece and the
    item-level Repo line is the default for a piece that names none. The File
    button result names the repo it filed to.
    """

    def _item_no_pieces(self, body_lines: list[str]) -> str:
        """Add an item with no pieces to the checklist and return its id."""
        item_id = "FF-99"
        body = "\n".join(body_lines)
        checklist_line = f"- [ ] {item_id} Repo-honour item"
        if body:
            checklist_line += "\n  " + body.replace("\n", "\n  ")
        checklist_md = store.read_file(self.slug, "checklist.md", self.root)
        if not checklist_md.endswith("\n"):
            checklist_md += "\n"
        store.write_file(self.slug, "checklist.md", checklist_md + checklist_line + "\n", self.root)
        return item_id

    def test_item_with_repo_line_files_to_that_repo(self):
        # Add a second project so "beta" is known.
        reg = Path(os.environ["FEATUREFORGE_PROJECTS"])
        reg.write_text(json.dumps([
            {"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline", "domainsPath": "/p/alpha-pipeline/d.json", "label": "alpha"},
            {"repoRoot": "/r/beta", "pipelineDir": "/p/beta-pipeline", "domainsPath": "/p/beta-pipeline/d.json", "label": "beta"},
        ]))
        item_id = self._item_no_pieces(["Repo: beta."])
        r = self.file(item_id)
        self.assertEqual(r["repo"], "beta")
        _cmd, kw = self.calls[0]
        self.assertEqual(kw["env"]["AGENT_MANAGER_PIPELINE_DIR"], "/p/beta-pipeline")

    def test_item_with_lowercase_repo_line_files_to_that_repo(self):
        reg = Path(os.environ["FEATUREFORGE_PROJECTS"])
        reg.write_text(json.dumps([
            {"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline", "domainsPath": "/p/alpha-pipeline/d.json", "label": "alpha"},
            {"repoRoot": "/r/beta", "pipelineDir": "/p/beta-pipeline", "domainsPath": "/p/beta-pipeline/d.json", "label": "beta"},
        ]))
        item_id = self._item_no_pieces(["repo: beta", "REPO: gamma."])
        r = self.file(item_id)
        self.assertEqual(r["repo"], "beta")
        _cmd, kw = self.calls[0]
        self.assertEqual(kw["env"]["AGENT_MANAGER_PIPELINE_DIR"], "/p/beta-pipeline")

    def test_item_without_repo_line_inherits_feature_repo(self):
        item_id = self._item_no_pieces(["Do the thing."])
        r = self.file(item_id)
        self.assertEqual(r["repo"], "alpha")
        _cmd, kw = self.calls[0]
        self.assertEqual(kw["env"]["AGENT_MANAGER_PIPELINE_DIR"], "/p/alpha-pipeline")

    def test_a_piece_with_no_repo_line_takes_the_items_repo(self):
        # Until 2026-12-21 the item's Repo line was ignored for pieces, so they were filed into the feature repo and the lane got the wrong checkout.
        reg = Path(os.environ["FEATUREFORGE_PROJECTS"])
        reg.write_text(json.dumps([
            {"repoRoot": "/r/alpha", "pipelineDir": "/p/alpha-pipeline", "domainsPath": "/p/alpha-pipeline/d.json", "label": "alpha"},
            {"repoRoot": "/r/beta", "pipelineDir": "/p/beta-pipeline", "domainsPath": "/p/beta-pipeline/d.json", "label": "beta"},
        ]))
        item_id = "FF-98"
        checklist_md = (
            f"- [ ] {item_id} Piecey item\n"
            f"  Repo: beta.\n"
            f"  - [ ] {item_id}/P1 First piece\n"
            f"  - [ ] {item_id}/P2 Second piece\n"
        )
        checklist_raw = store.read_file(self.slug, "checklist.md", self.root)
        if not checklist_raw.endswith("\n"):
            checklist_raw += "\n"
        store.write_file(self.slug, "checklist.md", checklist_raw + checklist_md, self.root)
        r = self.file(item_id)
        self.assertIn("pieces", r)
        self.assertEqual([entry["repo"] for entry in r["pieces"]], ["beta", "beta"])
        self.assertEqual([kw["env"]["AGENT_MANAGER_PIPELINE_DIR"] for _cmd, kw in self.calls], ["/p/beta-pipeline"] * 2)

    def test_unknown_repo_raises_not_registered_error(self):
        # Only "alpha" is registered; "ghost" is not. The item has no pieces,
        # so the item-level Repo line is honoured and project_for raises
        # NotRegisteredError (not FilingError).
        item_id = self._item_no_pieces(["Repo: ghost."])
        with self.assertRaises(filing.NotRegisteredError) as ctx:
            self.file(item_id)
        self.assertEqual(str(ctx.exception), "ghost is not a registered Agent Manager project (create it first)")
        # No task should have been queued.
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
