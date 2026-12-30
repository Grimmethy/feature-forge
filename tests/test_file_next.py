"""Tests for server/core/file_next.py and the manager's file-next outcome: which unit is fed next, per managed feature, and what a tick does with it
(dry-run by default, filing when the outcome is switched on, an owner gate for lint, no repeats). Plain unittest, standard library only."""
import json
import os
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))
from test_manager import NOW, Base                              # the temp project, fake queue script and dashboard
from server.core import checklist, file_next, filing, manager, stall, store

FILED = (NOW - timedelta(minutes=150)).strftime("%Y-%m-%dT%H:%M:%SZ")


class FeedBase(Base):
    def setUp(self):
        super().setUp()
        self.managed = self.tmp / "managed.txt"
        self.managed.write_text(f"# managed\n\n{self.slug}\n")
        patcher = mock.patch.dict(os.environ, {"FEATUREFORGE_MANAGED_FEATURES": str(self.managed)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def checklist(self, text):
        store.write_file(self.slug, "checklist.md", "# Checklist: Thing\n\n" + text, self.root)

    def fed(self):
        return [r for r in self.ledger() if r.get("outcome") == "file-next" and r.get("kind") == "result"]


class ManagedListTests(FeedBase):
    def test_the_list_skips_comments_and_blank_lines_and_a_missing_file_means_none(self):
        self.managed.write_text("# c\n\na\n  b  \n#d\n")
        self.assertEqual(file_next.managed_slugs({"FEATUREFORGE_MANAGED_FEATURES": str(self.managed)}), ["a", "b"])
        self.assertEqual(file_next.managed_slugs({"FEATUREFORGE_MANAGED_FEATURES": str(self.tmp / "nope.txt")}), [])

    def test_the_forge_setting_wins_over_the_overseer_setting(self):
        other = self.tmp / "o.txt"
        other.write_text("x\n")
        env = {"FEATUREFORGE_MANAGED_FEATURES": str(self.managed), "OVERSEER_MANAGED_FEATURES": str(other)}
        self.assertEqual(file_next.managed_slugs(env), [self.slug])
        self.assertEqual(file_next.managed_slugs({"OVERSEER_MANAGED_FEATURES": str(other)}), ["x"])


class OrderFileTests(FeedBase):
    """The default source is features/order.json of the store root (the file the server reads), hermetic: tmp root, no real home folder."""
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("FEATUREFORGE_MANAGED_FEATURES", None)
        os.environ.pop("OVERSEER_MANAGED_FEATURES", None)
        self.checklist("- [ ] FF-1 One <!-- -->\n")

    def test_every_entry_in_order_json_is_in_scope_in_that_order(self):
        store.write_order(self.root, ["zzz-other", self.slug])
        self.assertEqual(file_next.managed_slugs({}, self.root), ["zzz-other", self.slug])

    def test_an_entry_not_named_in_a_managed_txt_is_fed_when_order_json_names_it(self):
        store.write_order(self.root, [self.slug])
        d = file_next.decide([], self.root, env={})
        self.assertEqual((d["slug"], d["key"]), (self.slug, "FF-1"))

    def test_no_managed_features_txt_fallback_is_read(self):
        home = self.tmp / "home" / ".config" / "feature-manager"
        home.mkdir(parents=True)
        (home / "managed-features.txt").write_text(self.slug + "\n")
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home")}):
            self.assertEqual(file_next.managed_slugs({}, self.root), [])
            self.assertIsNone(file_next.decide([], self.root, env={}))

    def test_an_entry_with_no_checklist_items_gets_nothing(self):
        slug = store.create_feature("Placeholder", "x\nrepo: alpha", self.root)
        store.write_order(self.root, [slug])
        self.assertIsNone(file_next.decide([], self.root, env={}))

    def test_a_missing_or_corrupt_order_file_feeds_nothing_and_never_raises(self):
        self.assertIn("missing", file_next.order_problem(self.root, {}))
        self.assertEqual(file_next.managed_slugs({}, self.root), [])
        (self.root / "order.json").write_text("{not json")
        self.assertIn("unreadable", file_next.order_problem(self.root, {}))
        self.assertIsNone(file_next.decide([], self.root, env={}))
        (self.root / "order.json").write_text('{"a": 1}')
        self.assertIn("not a list", file_next.order_problem(self.root, {}))
        (self.root / "order.json").write_text("[]")
        self.assertIn("names no entries", file_next.order_problem(self.root, {}))

    def test_a_usable_order_has_no_problem_and_an_override_skips_the_check(self):
        self.assertIsNone(file_next.order_problem(self.root, {"FEATUREFORGE_MANAGED_FEATURES": "x"}))   # no order.json here: an override is not a problem
        store.write_order(self.root, [self.slug])
        self.assertIsNone(file_next.order_problem(self.root, {}))

    def test_a_tick_with_an_unreadable_order_records_the_reason_once_and_files_nothing(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"}
        (self.root / "order.json").write_text("[[[")
        self.assertEqual(self.tick(env_overrides=env)["result"], "idle")
        self.assertEqual(self.tick(env_overrides=env)["result"], "idle")
        rows = [r for r in self.fed() if r.get("item") == "order.json"]
        self.assertEqual(len(rows), 1)
        self.assertIn("unreadable", rows[0]["done"])
        self.assertEqual(self.calls, [])

    def test_a_tick_feeds_one_unit_per_decision_from_order_json(self):
        other = store.create_feature("Other", "x\nrepo: alpha", self.root)
        store.write_file(other, "checklist.md", "# Checklist: Other\n\n- [ ] FF-1 First <!-- -->\n", self.root)
        store.write_order(self.root, [self.slug, other])
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": None}
        a = self.tick(env_overrides=env)
        self.assertEqual((a["outcome"], a["slug"]), ("file-next", self.slug))
        self.assertEqual(len(self.fed()), 1)


class NextUnitTests(FeedBase):
    def test_the_first_unfiled_item_is_next_and_filed_or_ticked_ones_are_skipped(self):
        self.checklist(f"- [x] FF-1 Done <!-- -->\n- [ ] FF-2 Filed <!-- task: t-a filed: {FILED} -->\n- [ ] FF-3 Three <!-- -->\n- [ ] FF-4 Four <!-- -->\n")
        u = file_next.next_unit(self.slug, self.root)
        self.assertEqual((u["item"], u["piece"], u["key"]), ("FF-3", None, "FF-3"))

    def test_an_item_whose_dependency_is_unfiled_is_skipped_for_the_next_free_one(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n- [ ] FF-2 Two <!-- deps: FF-1 -->\n- [ ] FF-3 Three <!-- -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-1")
        self.checklist(f"- [ ] FF-1 One <!-- task: t-a filed: {FILED} -->\n- [ ] FF-2 Two <!-- deps: FF-1 -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2")
        self.checklist("- [ ] FF-2 Two <!-- deps: FF-9 -->\n")
        self.assertIsNone(file_next.next_unit(self.slug, self.root))

    def test_an_item_marked_later_or_out_is_never_fed_and_what_depends_on_it_waits(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n- [ ] FF-2 Two <!-- -->\n  Milestone 2: later (documented now, not wanted yet)\n- [ ] FF-3 Three <!-- deps: FF-2 -->\n- [ ] FF-4 Four <!-- -->\n  milestone 3: OUT\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-1")
        self.checklist(f"- [ ] FF-1 One <!-- task: t-a filed: {FILED} -->\n- [ ] FF-2 Two <!-- -->\n  Milestone 2: later (documented now, not wanted yet)\n- [ ] FF-3 Three <!-- deps: FF-2 -->\n- [ ] FF-4 Four <!-- -->\n  milestone 3: OUT\n")
        self.assertIsNone(file_next.next_unit(self.slug, self.root), "held items and their dependants give nothing")
        self.checklist(f"- [ ] FF-1 One <!-- task: t-a filed: {FILED} -->\n- [ ] FF-2 Two <!-- -->\n  Milestone 2: in\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2", "released: the line says in")

    def test_the_earliest_open_milestone_is_fed_first_inside_one_feature(self):
        self.checklist("- [ ] FF-1 One <!-- milestone: 2:in -->\n- [ ] FF-2 Two <!-- milestone: 1:in -->\n- [ ] FF-3 Three <!-- milestone: 1:in -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2", "milestone 1 before milestone 2; file order breaks the tie")

    def test_the_milestone_is_read_from_the_body_line_too_and_a_later_one_never_jumps_the_queue(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n  Milestone 3: in\n- [ ] FF-2 Two <!-- -->\n  Milestone 2: in\n- [ ] FF-3 Three <!-- -->\n  Milestone 1: later\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2", "the held milestone 1 item stays held; 2 comes before 3")

    def test_dependency_order_still_wins_over_the_milestone(self):
        self.checklist("- [ ] FF-1 One <!-- milestone: 2:in -->\n- [ ] FF-2 Two <!-- milestone: 1:in deps: FF-1 -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-1", "FF-2 waits for FF-1 although its milestone is earlier")

    def test_an_item_with_no_milestone_comes_after_the_numbered_ones_and_keeps_file_order_among_itself(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n- [ ] FF-2 Two <!-- -->\n- [ ] FF-3 Three <!-- milestone: 7:in -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-3")
        self.checklist("- [ ] FF-1 One <!-- -->\n- [ ] FF-2 Two <!-- -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-1", "no milestones anywhere: file order, as before")

    def test_a_piece_of_an_item_follows_the_items_milestone(self):
        self.checklist("- [ ] FF-1 One <!-- milestone: 2:in -->\n  - [ ] 1a first\n- [ ] FF-2 Two <!-- milestone: 1:in -->\n  - [ ] 2a first\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2/2a")

    def test_the_held_flag_is_set_on_the_item_and_only_by_its_own_body_lines(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n  Milestone 1: in\n- [ ] FF-2 Two <!-- -->\n  Milestone 2: later\n- [ ] FF-3 Three <!-- -->\n  notes: Milestone 2: later is mentioned here\n")
        held = {i["id"]: checklist.is_held(i) for i in checklist.items(checklist.parse(store.read_file(self.slug, "checklist.md", self.root)))}
        self.assertEqual(held, {"FF-1": False, "FF-2": True, "FF-3": False})

    def test_an_item_with_pieces_gives_its_first_unfiled_piece(self):
        self.checklist(f"- [ ] FF-1 One <!-- -->\n  - [x] 1a first\n  - [ ] 1b second <!-- task: t-b filed: {FILED} -->\n  - [ ] 1c third\n  - [ ] 1d fourth\n")
        u = file_next.next_unit(self.slug, self.root)
        self.assertEqual((u["item"], u["piece"], u["key"]), ("FF-1", "1c", "FF-1/1c"))

    def test_nothing_is_next_when_everything_is_filed_or_done(self):
        self.checklist(f"- [x] FF-1 Done <!-- -->\n- [ ] FF-2 Filed <!-- task: t-a filed: {FILED} -->\n")
        self.assertIsNone(file_next.next_unit(self.slug, self.root))

    def test_no_repo_means_nothing_to_file(self):
        slug = store.create_feature("Norepo", "x", self.root)
        store.write_file(slug, "checklist.md", "# Checklist: Norepo\n\n- [ ] FF-1 One <!-- -->\n", self.root)
        self.assertIsNone(file_next.next_unit(slug, self.root))


class BuiltByCarryTests(FeedBase):
    """Friction 2758: an item that a merged carry (named for several items) already built is not filed again."""
    def carry(self, name, merged=True, title="Carried by hand: FF-1 and FF-2 of Thing, the two together", text="Feature Forge entry 'Thing' items FF-1 and FF-2."):
        rec = {"id": name, "title": title, "promptContext": {"rawText": text}}
        if merged:
            rec["mergedAt"] = "2026-12-14T21:51:14+00:00"
        (self.pipe / "queue" / "done" / f"{name}.json").write_text(json.dumps(rec))

    def test_an_item_named_by_a_merged_carry_of_this_feature_is_not_next(self):
        self.checklist("- [x] FF-1 One <!-- -->\n- [ ] FF-2 Two <!-- -->\n- [ ] FF-3 Three <!-- -->\n")
        self.carry("adhoc-carried-by-hand-ff-1-and-ff-2-of-thing-the-two-together-17")
        u = file_next.next_unit(self.slug, self.root)
        self.assertEqual(u["key"], "FF-3")

    def test_without_the_merged_carry_the_item_is_next(self):
        self.checklist("- [x] FF-1 One <!-- -->\n- [ ] FF-2 Two <!-- -->\n")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2")

    def test_a_carry_that_never_merged_does_not_hold_the_item(self):
        self.checklist("- [ ] FF-2 Two <!-- -->\n")
        self.carry("adhoc-carried-by-hand-ff-1-and-ff-2-of-thing-the-two-together-17", merged=False)
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2")

    def test_a_merged_carry_of_another_feature_does_not_hold_the_item(self):
        self.checklist("- [ ] FF-2 Two <!-- -->\n")
        self.carry("adhoc-carried-by-hand-ff-1-and-ff-2-of-other-17", text="Feature Forge entry 'Other' items FF-1 and FF-2.", title="Carried by hand: FF-1 and FF-2 of Other")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2")

    def test_the_tick_files_nothing_for_an_item_a_carry_built(self):
        self.checklist("- [ ] FF-2 Two <!-- -->\n")
        self.carry("adhoc-carried-by-hand-ff-1-and-ff-2-of-thing-the-two-together-17")
        self.assertIsNone(file_next.decide([], self.root, env={"FEATUREFORGE_MANAGED_FEATURES": str(self.managed)}))


class ForeignPrereqTests(FeedBase):
    def two_repos(self, merged="", dep_repo="beta"):
        m = f" merged: abc1234" if merged else ""
        self.checklist(f"- [ ] FF-1 One <!-- task: t-a filed: {FILED}{m} -->\n  Repo: {dep_repo}\n- [ ] FF-2 Two <!-- deps: FF-1 -->\n- [ ] FF-3 Three <!-- -->\n")

    def test_an_item_with_an_open_prerequisite_in_another_repo_is_skipped_and_a_later_free_item_is_picked(self):
        self.two_repos()
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-3")

    def test_the_item_is_picked_once_the_prerequisite_carries_merged(self):
        self.two_repos(merged="x")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2")

    def test_a_same_repo_dependency_does_not_hold_the_item(self):
        self.two_repos(dep_repo="alpha")
        self.assertEqual(file_next.next_unit(self.slug, self.root)["key"], "FF-2")

    def test_the_row_says_what_it_waits_for(self):
        self.two_repos()
        entries = checklist.parse(store.read_file(self.slug, "checklist.md", self.root))
        by_id = {i["id"]: i for i in checklist.items(entries)}
        holds = filing.open_foreign_prereqs(self.slug, by_id, by_id["FF-2"], None, self.root)
        self.assertEqual(filing.waits_line(holds), "waits for FF-1 in beta: filed, not merged")


class DecideTests(FeedBase):
    def cand(self, label, slug=None):
        return {"slug": slug or self.slug, "item": "FF-1", "task": "t", "label": label}

    def test_a_feature_with_a_moving_task_is_not_fed(self):
        self.checklist(f"- [ ] FF-1 One <!-- task: t-a filed: {FILED} -->\n- [ ] FF-2 Two <!-- -->\n")
        for label in ("adhoc", "pending", "review", "approved", "blocked", "needs-clarification"):
            self.assertIsNone(file_next.decide([self.cand(label)], self.root), label)

    def test_a_feature_whose_filed_units_are_all_finished_is_fed(self):
        self.checklist(f"- [ ] FF-1 One <!-- task: t-a filed: {FILED} -->\n- [ ] FF-2 Two <!-- -->\n")
        for labels in ([], ["done"], ["archived"], ["done", "archived"]):
            d = file_next.decide([self.cand(l) for l in labels], self.root)
            self.assertEqual((d["outcome"], d["slug"], d["key"]), ("file-next", self.slug, "FF-2"), labels)

    def test_a_managed_name_that_is_not_a_feature_is_ignored(self):
        self.managed.write_text("no-such-feature\n")
        self.assertIsNone(file_next.decide([], self.root))

    def test_a_unit_already_decided_is_skipped_so_the_next_feature_is_fed(self):
        other = store.create_feature("Other", "x\nrepo: alpha", self.root)
        store.write_file(other, "checklist.md", "# Checklist: Other\n\n- [ ] FF-1 First <!-- -->\n", self.root)
        self.managed.write_text(f"{self.slug}\n{other}\n")
        self.checklist("- [ ] FF-1 One <!-- -->\n")
        first = file_next.decide([], self.root)
        self.assertEqual(first["slug"], self.slug)
        seen = {(self.slug, "FF-1", "", "file-next")}
        self.assertEqual(file_next.decide([], self.root, seen=seen)["slug"], other)
        seen.add((other, "FF-1", "", "file-next"))
        self.assertIsNone(file_next.decide([], self.root, seen=seen))

    def test_an_unmanaged_feature_is_never_fed(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n")
        self.managed.write_text("some-other-feature\n")
        self.assertIsNone(file_next.decide([], self.root))

    def test_only_the_features_with_moving_work_are_skipped_the_next_managed_one_is_fed(self):
        other = store.create_feature("Other", "x\nrepo: alpha", self.root)
        store.write_file(other, "checklist.md", "# Checklist: Other\n\n- [ ] FF-1 First <!-- -->\n", self.root)
        self.managed.write_text(f"{self.slug}\n{other}\n")
        self.checklist(f"- [ ] FF-1 One <!-- task: t-a filed: {FILED} -->\n- [ ] FF-2 Two <!-- -->\n")
        d = file_next.decide([self.cand("pending")], self.root)
        self.assertEqual((d["slug"], d["key"]), (other, "FF-1"))


class TickTests(FeedBase):
    def setUp(self):
        super().setUp()
        self.checklist(f"- [x] FF-1 One <!-- task: t-pend filed: {FILED} -->\n- [ ] FF-2 Two\n  body of two\n")

    def test_the_default_is_dry_run_it_writes_what_it_would_file_and_files_nothing(self):
        r = self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": None})
        self.assertEqual((r["result"], r["outcome"], r["mode"]), ("handled", "file-next", "dry-run"))
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.items()["FF-2"]["meta"].get("task"))
        self.assertEqual(self.fed()[0]["done"], "dry-run: nothing done")

    def test_switched_on_it_files_the_next_item_and_stamps_it(self):
        r = self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"})
        self.assertEqual((r["outcome"], r["mode"]), ("file-next", "on"))
        self.assertTrue(r["done"].startswith("filed FF-2 as "), r["done"])
        self.assertTrue(self.calls)
        self.assertTrue(self.items()["FF-2"]["meta"].get("task"))
        self.assertTrue(self.items()["FF-2"]["meta"].get("filed"))

    def test_a_filed_unit_leaves_a_note_for_the_owner_to_read(self):
        self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"})
        notes = (self.root / self.slug / "notes.md").read_text()
        self.assertIn("FF-2: filed automatically as ", notes)

    def test_an_item_with_pieces_files_exactly_one_piece_per_decision(self):
        self.checklist(f"- [x] FF-0 Done <!-- task: t-old filed: {FILED} -->\n- [ ] FF-1 One <!-- -->\n  - [ ] 1a first\n  - [ ] 1b second\n")
        r = self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"})
        self.assertEqual(r["item"], "FF-1/1a")
        pieces = {p["id"]: p for p in checklist.pieces(self.items()["FF-1"])}
        self.assertTrue(pieces["1a"]["meta"].get("task"))
        self.assertIsNone(pieces["1b"]["meta"].get("task"))
        self.assertEqual(len(self.calls), 1)

    def test_the_same_unit_is_not_decided_twice_inside_the_dedup_window(self):
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": None}
        self.assertEqual(self.tick(env_overrides=env)["result"], "handled")
        self.assertEqual(self.tick(env_overrides=env)["result"], "idle")

    def test_a_stuck_feature_does_not_starve_the_next_one_across_ticks(self):
        other = store.create_feature("Other", "x\nrepo: alpha", self.root)
        store.write_file(other, "checklist.md", "# Checklist: Other\n\n- [ ] FF-1 First <!-- -->\n", self.root)
        self.managed.write_text(f"{self.slug}\n{other}\n")
        env = {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": None}
        a = self.tick(env_overrides=env)
        b = self.tick(env_overrides=env)
        self.assertEqual((a["result"], b["result"]), ("handled", "handled"))
        self.assertEqual({a["slug"], b["slug"]}, {self.slug, other})
        self.assertEqual(self.tick(env_overrides=env)["result"], "idle")

    def test_polling_language_goes_to_the_owner_and_nothing_is_filed(self):
        self.checklist(f"- [x] FF-1 One <!-- task: t-pend filed: {FILED} -->\n- [ ] FF-2 Two\n  poll the queue every 5 minutes\n")
        r = self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"})
        self.assertEqual(r["done"], "owner gate recorded")
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.items()["FF-2"]["meta"].get("task"))
        self.assertTrue(any(row.get("kind") == "gate" for row in (json.loads(l) for l in (self.root / self.slug / "manager.jsonl").read_text().splitlines())))

    def test_a_refusal_is_kept_on_the_item_and_shown_on_the_list_card(self):
        def refuse(cmd, **kw):
            raise filing.FilingError("Failure states: none needs a reason --> see the line")
        saved, filing.runner = filing.runner, refuse
        try:
            r = self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"})
        finally:
            filing.runner = saved
        self.assertTrue(r["done"].startswith("error:"), r["done"])                    # a refusal that is not the owner's stays an error on the ledger
        meta = self.items()["FF-2"]["meta"]
        self.assertIn("Failure states, none needs a reason", meta["refused"])
        self.assertNotIn("Failure", [k for k in meta])                                # a ':' in the reason did not become a meta key
        self.assertIn("FF-2: OWNER: not filed automatically: ", (self.root / self.slug / "notes.md").read_text())
        row = [x for x in store.list_features(self.root) if x["slug"] == self.slug]
        stall.annotate(row, self.root, projects=filing.all_projects())
        self.assertEqual(row[0]["stall"]["colour"], "red")
        self.assertIn("FF-2 not filed: Failure states, none", row[0]["stall"]["line"])

    def test_filing_the_item_removes_the_refusal(self):
        manager._keep_refusal(self.slug, "FF-2", "no: you cannot", self.root)
        self.assertEqual(self.items()["FF-2"]["meta"]["refused"], "no, you cannot")
        filing.file_item(self.slug, "FF-2", root=self.root)
        self.assertNotIn("refused", self.items()["FF-2"]["meta"])
        self.assertTrue(self.items()["FF-2"]["meta"]["task"])

    def test_the_global_off_switch_and_a_per_outcome_off_stop_it(self):
        self.assertEqual(self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "off"})["result"], "off")
        r = self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "off"})
        self.assertEqual(r["result"], "idle")
        self.assertEqual(self.calls, [])

    def test_a_moving_task_is_judged_first_and_blocks_feeding(self):
        self.checklist(f"- [ ] FF-1 One <!-- task: t-pend filed: {FILED} -->\n- [ ] FF-2 Two\n")
        self.put("review", "t-pend", {"status": "review"})
        r = self.tick(env_overrides={"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"})
        self.assertEqual(r["result"], "idle")
        self.assertEqual(self.calls, [])


class ClosedListTests(unittest.TestCase):
    def test_file_next_is_a_known_outcome_dry_run_by_default(self):
        self.assertIn("file-next", manager.OUTCOMES)
        self.assertEqual(manager.effective_mode("file-next", {"FEATUREFORGE_MANAGER_MODE": "on"}), "dry-run")
        self.assertEqual(manager.effective_mode("file-next", {"FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"}), "on")


import os
import tempfile
from pathlib import Path as _Path
from unittest.mock import patch

from server.core import refusal_retry


class RefusalCodeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = _Path(self._tmp.name)
        self.projects = self.root / "projects.json"
        self.projects.write_text("[]")
        self._env = patch.dict(os.environ, {"FEATUREFORGE_PROJECTS": str(self.projects)})
        self._env.start()
        self.slug = store.create_feature("Refusal", "x", self.root)
        self._target = patch.object(file_next.grill, "target_repo", return_value={"name": "beta", "path": None})
        self._target.start()

    def tearDown(self):
        self._target.stop()
        self._env.stop()
        self._tmp.cleanup()

    def register(self, label="beta"):
        repo = self.root / label
        self.projects.write_text(json.dumps([{"label": label, "repoRoot": str(repo), "pipelineDir": str(self.root / "pipe"), "domainsPath": str(self.root / "domains")}]))

    def test_an_unregistered_repo_gives_the_not_registered_code(self):
        self.assertEqual(file_next.precondition(self.slug, self.root), refusal_retry.REASON_REPO_NOT_REGISTERED)
        self.assertEqual(file_next.next_unit_checked(self.slug, self.root), (None, refusal_retry.REASON_REPO_NOT_REGISTERED))

    def test_a_wrong_repo_label_gives_the_label_code(self):
        with patch.object(file_next.grill, "target_repo", return_value={"name": "be ta!", "path": None}):
            self.assertEqual(file_next.precondition(self.slug, self.root), refusal_retry.REASON_REPO_LABEL)

    def test_the_precondition_flips_once_the_repo_is_registered(self):
        self.assertIsNotNone(file_next.precondition(self.slug, self.root))
        self.register()
        self.assertIsNone(file_next.precondition(self.slug, self.root))

    def test_filing_removes_only_the_matching_owner_note_line(self):
        p = manager._root(self.root) / self.slug / "notes.md"
        before = ("FF-2: OWNER: not filed automatically: x\n", "FF-20: OWNER: not filed automatically: y\n",
                  "FF-2: filed automatically as t\n", "keep this line\n")
        p.write_text("".join(before), encoding="utf-8")
        self.assertTrue(file_next.note_filed(self.slug, "FF-2", self.root))
        self.assertEqual(p.read_text(encoding="utf-8"), "".join(before[1:]))


if __name__ == "__main__":
    unittest.main()
