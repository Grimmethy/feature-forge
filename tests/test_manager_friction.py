"""Tests for server/core/manager_friction.py: the friction template, its validator, the model draft and the duplicate check. Plain unittest."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import manager_friction as mf, manager_ledger as ml

FACTS = {"slug": "a-feature", "key": "FF-1/1a", "repo": "alpha",
         "saw": ["2026-11-30 10:02 task adhoc-x-1796000000001 blocked: 'requeue refused: HTTP 400'", "the same refusal on 4 tasks"]}
GOOD = ("COST: the piece waited 3 hours and was re-queued by hand.\n\nWANTED: 1. the requeue route keeps the feedback text.\n\n"
        "ACCEPTANCE: a test in tests/test_requeue.py posts feedback and reads it back; run python3 -m unittest tests.test_requeue")


class TemplateAndValidateTests(unittest.TestCase):
    def test_the_template_carries_the_facts_and_fails_validation_until_filled(self):
        t = mf.render_template(FACTS)
        self.assertTrue(t.startswith("FRICTION while managing feature 'a-feature', piece FF-1/1a\nRepo: alpha\n"))
        self.assertIn("SAW: 2026-11-30 10:02 task adhoc-x-1796000000001 blocked: 'requeue refused: HTTP 400'\nthe same refusal on 4 tasks", t)
        self.assertEqual(mf.validate(t), {"ok": False, "missing": ["COST", "WANTED", "ACCEPTANCE"]})
        self.assertEqual(mf.validate(mf.render_template({})), {"ok": False, "missing": ["SAW", "COST", "WANTED", "ACCEPTANCE"]})

    def test_each_missing_or_empty_section_is_rejected(self):
        full = {"SAW": "x was refused at 10:02", "COST": "three hours", "WANTED": "keep the text", "ACCEPTANCE": "tests/test_x.py passes"}
        self.assertEqual(mf.validate("\n\n".join(f"{k}: {v}" for k, v in full.items())), {"ok": True, "missing": []})
        for gone in mf.SECTIONS:
            without = "\n\n".join(f"{k}: {v}" for k, v in full.items() if k != gone)
            self.assertEqual(mf.validate(without)["missing"], [gone], gone)
            empty = "\n\n".join(f"{k}: {'' if k == gone else v}" for k, v in full.items())
            self.assertEqual(mf.validate(empty)["missing"], [gone], gone + " empty")
            holder = "\n\n".join(f"{k}: {'<fill me>' if k == gone else v}" for k, v in full.items())
            self.assertEqual(mf.validate(holder)["missing"], [gone], gone + " placeholder")
        dated = "SAW (2026-11-30, operator session): x was refused\n\nCOST: c\n\nWANTED (all in one repo): w\n\nACCEPTANCE: tests/test_x.py"
        self.assertEqual(mf.validate(dated), {"ok": True, "missing": []}, "a note in brackets after the section name is allowed")
        self.assertEqual(mf.sections(dated)["SAW"], "x was refused")
        for bad in (None, "", "no sections here", 7):
            self.assertEqual(mf.validate(bad)["missing"], list(mf.SECTIONS))

    def test_an_acceptance_without_a_named_test_is_rejected(self):
        def acc(text):
            return mf.validate(f"SAW: s\n\nCOST: c\n\nWANTED: w\n\nACCEPTANCE: {text}")
        self.assertEqual(acc("it works and the owner is happy"), {"ok": False, "missing": ["ACCEPTANCE (no test named)"]})
        self.assertEqual(acc("we test it by hand")["ok"], False)
        for named in ("tests/test_requeue.py covers it", "src/requeue.test.js: the feedback survives", "run python3 -m unittest tests.test_requeue",
                      "node --require ./src/test-tmp-cleanup.js --test src/x.test.js", "npm test passes", "pytest -k requeue"):
            self.assertTrue(acc(named)["ok"], named)

    def test_the_signature_ignores_ids_numbers_and_spacing_and_tells_different_observations_apart(self):
        a = mf.signature("task adhoc-x-1796000000001 blocked: requeue refused: HTTP 400 on 4 tasks")
        b = mf.signature("task  adhoc-some-other-task-1796099999999 blocked: requeue refused:\nHTTP 400 on 17 tasks")
        self.assertEqual(a, b)
        self.assertNotEqual(a, mf.signature("task adhoc-x-1 blocked: the plan was truncated"))
        self.assertEqual(len(a), 16)
        self.assertEqual(mf.signature("HUB0012-03 stuck on abc1234def"), mf.signature("hub0977-01 stuck on 99fe2b1c0a"))
        self.assertNotEqual(mf.signature("well-known 10 times"), mf.signature("well-known-123456 10 times"), "an ordinary hyphenated word is not an id")


class DraftTests(unittest.TestCase):
    def test_a_complete_draft_passes_and_the_heading_and_saw_are_the_templates_own(self):
        seen = []
        out = mf.draft(FACTS, lambda prompt: (seen.append(prompt), "FRICTION about something else\n\nSAW: the model made this up\n\n" + GOOD)[1])
        self.assertEqual((out["ok"], out["missing"], out["modelFailed"]), (True, [], False))
        self.assertTrue(out["text"].startswith("FRICTION while managing feature 'a-feature', piece FF-1/1a\nRepo: alpha\n\nSAW: 2026-11-30 10:02"))
        self.assertNotIn("the model made this up", out["text"])
        self.assertIn("WANTED: 1. the requeue route keeps the feedback text.", out["text"])
        self.assertEqual(out["signature"], mf.signature("\n".join(FACTS["saw"])))
        self.assertIn("Write ONLY the text of the COST, WANTED and ACCEPTANCE sections", seen[0])
        self.assertIn("SAW: 2026-11-30 10:02", seen[0])

    def test_a_draft_that_leaves_a_section_out_or_names_no_test_fails_with_the_reason(self):
        out = mf.draft(FACTS, lambda p: "COST: three hours\n\nACCEPTANCE: it works")
        self.assertEqual((out["ok"], out["missing"]), (False, ["WANTED", "ACCEPTANCE (no test named)"]))

    def test_a_failing_model_call_is_recorded_as_failed_not_raised(self):
        def boom(prompt):
            raise RuntimeError("HTTP 429 plan-limit")
        out = mf.draft(FACTS, boom)
        self.assertEqual((out["ok"], out["modelFailed"], out["error"]), (False, True, "HTTP 429 plan-limit"))
        self.assertEqual(out["text"], mf.render_template(FACTS))
        for nothing in (lambda p: "", lambda p: None, lambda p: 5):
            self.assertTrue(mf.draft(FACTS, nothing)["modelFailed"])


class RecordAndDuplicateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "features"
        (self.root / "a-feature").mkdir(parents=True)
        self.pipe = self.tmp / "alpha-pipeline"
        for s in ("adhoc", "pending", "done", "blocked"):
            (self.pipe / "queue" / s).mkdir(parents=True)
        reg = self.tmp / "projects.json"
        reg.write_text(json.dumps([{"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": str(self.pipe / "d.json"), "label": "alpha"}]))
        old = os.environ.get("FEATUREFORGE_PROJECTS")
        os.environ["FEATUREFORGE_PROJECTS"] = str(reg)
        self.addCleanup(lambda: os.environ.pop("FEATUREFORGE_PROJECTS", None) if old is None else os.environ.__setitem__("FEATUREFORGE_PROJECTS", old))

    def put(self, state, task_id, saw):
        (self.pipe / "queue" / state / f"{task_id}.json").write_text(json.dumps({"id": task_id, "promptContext": {"rawText": f"FRICTION x\n\nSAW: {saw}\n\nCOST: c"}}))

    def test_the_draft_outcome_is_written_to_the_features_ledger(self):
        ok = mf.draft(FACTS, lambda p: GOOD)
        row = mf.record_draft("a-feature", ok, self.root)
        self.assertEqual((row["kind"], row["outcome"]), ("decision", "FRICTION-DRAFT"))
        self.assertEqual(row["evidence"], {"passed": True, "missing": [], "edited": False, "signature": ok["signature"], "modelFailed": False})
        bad = mf.draft(FACTS, lambda p: 1 / 0)
        row2 = mf.record_draft("a-feature", bad, self.root, edited=True)
        self.assertEqual((row2["evidence"]["passed"], row2["evidence"]["modelFailed"], row2["evidence"]["edited"]), (False, True, True))
        self.assertIn("division by zero", row2["evidence"]["error"])
        self.assertEqual([r["outcome"] for r in ml.rows("a-feature", self.root)], ["FRICTION-DRAFT", "FRICTION-DRAFT"])

    def test_a_duplicate_is_found_in_the_target_repos_queue_by_its_saw_signature(self):
        self.assertEqual(mf.find_open_friction(FACTS, self.root)["found"], False)
        self.put("pending", "adhoc-other-1", "something else entirely was seen")
        self.put("done", "adhoc-fixed-2", "2026-11-12 09:00 task adhoc-y-1795000000002 blocked: 'requeue refused: HTTP 400'\nthe same refusal on 9 tasks")
        self.assertEqual(mf.find_open_friction(FACTS, self.root)["found"], False, "a finished task is not an open report")
        self.put("blocked", "adhoc-open-3", "2026-11-20 11:11 task adhoc-z-1795500000003 blocked: 'requeue refused: HTTP 400'\nthe same refusal on 2 tasks")
        got = mf.find_open_friction(FACTS, self.root)
        self.assertEqual((got["found"], got["where"], got["id"], got["state"]), (True, "queue", "adhoc-open-3", "blocked"))

    def test_a_duplicate_is_found_in_the_features_own_friction_list_until_it_is_fixed(self):
        sig = mf.signature("\n".join(FACTS["saw"]))
        ml.append("a-feature", {"kind": "friction", "id": "adhoc-filed-7", "state": "open", "signature": sig}, self.root)
        self.put("pending", "adhoc-filed-7", "unrelated text in the record")
        got = mf.find_open_friction(FACTS, self.root)
        self.assertEqual((got["found"], got["where"], got["id"], got["state"]), (True, "ledger", "adhoc-filed-7", "pending"))
        ml.append("a-feature", {"kind": "friction", "id": "adhoc-filed-7", "state": "merged"}, self.root)
        self.assertEqual(mf.find_open_friction(FACTS, self.root)["found"], False, "a merged fix is not an open report")
        self.assertEqual(mf.find_open_friction({**FACTS, "repo": "nowhere", "slug": "no-such-feature"}, self.root)["found"], False, "an unknown repo or feature never raises")

    def test_the_module_files_nothing_and_calls_no_route(self):
        src = Path(mf.__file__).read_text()
        for word in ("urllib", "requests", "subprocess", "_queue_task", "_post(", "time.sleep"):
            self.assertNotIn(word, src, word)


if __name__ == "__main__":
    unittest.main()
