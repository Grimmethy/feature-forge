"""Prior art panel + adopt-or-build answers recorded as labelled cases (prior-art entry FF-2).

Covers: the contract format the search writes (queries:/rows:, '- model:' failure lines) next to the old line format, load_prior_art
states (failed never becomes nothing-found, a bad header is error), record_answer (one case, idempotent, label from the file,
adopt-pending removed only when every use/adapt result is answered), the panel data, the Grill no longer asking answered results,
and the two routes. Each test uses a temp features folder; never the real one."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root))

from server.core import adopt_cases, adopt_pending, grill, prior_art, prior_art_panel  # noqa: E402

try:
    from server.app import create_app
except ImportError:  # flask/markdown missing
    create_app = None

CONTRACT = "\n".join([
    "searched: 2026-12-06 status: done",
    "",
    "queries:",
    "- own-repos: bill of materials",
    "- github-repos: bom editor",
    "- scouted: cad part swap",
    "- model: labelling (failed: GPU busy, the model did not run)",
    "",
    "rows:",
    "- partcad/partcad https://github.com/partcad/partcad | label: use | license: Apache-2.0 | stars: 589 | last commit: 2026-12-06 | reason: Handles parts | and assemblies",
    "- kicad/kicad https://github.com/kicad/kicad | label: adapt | license: GPL-3.0 | stars: unknown | last commit: unknown | reason: BOM export",
    "- bomforge /media/model-cache/github/bomforge | label: learn | license: none | stars: unknown | last commit: unknown | reason: format only",
    "- zundo https://www.npmjs.com/package/zundo | label: ignore | license: MIT | stars: 0 | last commit: unknown | reason: not labelled",
    "",
])


def feature(root: Path, slug: str, prior: str | None) -> Path:
    d = root / slug
    d.mkdir(parents=True)
    (d / "request.md").write_text("# T\n", encoding="utf-8")
    if prior is not None:
        (d / "prior-art.md").write_text(prior, encoding="utf-8")
    return d


class ParserContractFormatTests(unittest.TestCase):
    def test_rows_queries_and_failures(self):
        p = prior_art.parse_prior_art(CONTRACT)
        self.assertEqual(p["status"], "done")
        self.assertEqual([q["source"] for q in p["queries"]], ["own-repos", "github-repos", "scouted"])
        self.assertEqual([f["step"] for f in p["failures"]], ["labelling"])
        self.assertEqual([r["label"] for r in p["results"]], ["use", "adapt", "learn", "ignore"])
        first = p["results"][0]
        self.assertEqual((first["name"], first["url"], first["license"], first["stars"], first["last_commit"]),
                         ("partcad/partcad", "https://github.com/partcad/partcad", "Apache-2.0", 589, "2026-12-06"))
        self.assertEqual(first["reason"], "Handles parts | and assemblies")   # a ' | ' inside the reason stays in it
        self.assertIsNone(p["results"][1]["stars"])
        self.assertIsNone(p["results"][1]["last_commit"])
        self.assertEqual(p["results"][2]["url"], "/media/model-cache/github/bomforge")

    def test_old_line_format_still_parses(self):
        p = prior_art.parse_prior_art("searched: 2026-03-01 status: done\nquery npm: x\nresult use: pyyaml\n")
        self.assertEqual([(r["label"], r["name"]) for r in p["results"]], [("use", "pyyaml")])

    def test_bad_row_and_bad_label_raise_with_line(self):
        with self.assertRaises(prior_art.PriorArtError) as cm:
            prior_art.parse_prior_art("searched: 2026-12-06 status: done\nrows:\n- a https://x | label: maybe | license: x | stars: 1 | last commit: x | reason: r\n")
        self.assertEqual(cm.exception.lineno, 3)
        with self.assertRaises(prior_art.PriorArtError):
            prior_art.parse_prior_art("searched: 2026-12-06 status: done\nrows:\n- onlyname | label: use\n")
        with self.assertRaises(prior_art.PriorArtError):
            prior_art.parse_prior_art("searched: 2026-12-06 status: done\n- stray: line\n")

    def test_load_states(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            self.assertEqual(prior_art.load_prior_art(root / "none.md")["state"], "no-search")
            (root / "f.md").write_text("searched: 2026-12-06 status: failed\nqueries:\n- model: query writing (failed: x)\n", encoding="utf-8")
            self.assertEqual(prior_art.load_prior_art(root / "f.md")["state"], "failed")
            (root / "e.md").write_text("no header here\n", encoding="utf-8")
            loaded = prior_art.load_prior_art(root / "e.md")
            self.assertEqual(loaded["state"], "error")
            self.assertIn("line 1", loaded["error"])
            (root / "n.md").write_text("searched: 2026-12-06 status: nothing-found\nqueries:\n- npm: x\nrows:\n", encoding="utf-8")
            self.assertEqual(prior_art.load_prior_art(root / "n.md")["state"], "nothing-found")


class RecordAnswerTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.d = feature(self.root, "bom-swap", CONTRACT)
        adopt_pending.mark_pending(self.d, ["q1", "q2"])

    def cases(self):
        return [json.loads(l) for l in (self.d / "adopt-cases.jsonl").read_text().splitlines()]

    def test_one_case_label_from_file_and_idempotent(self):
        out = adopt_cases.record_answer(self.d, "https://github.com/partcad/partcad", "adopt", "fits", answered_at="2026-12-06T22:00:00+00:00")
        self.assertTrue(out["created"])
        self.assertTrue(out["pending"])                        # kicad (adapt) still unanswered
        self.assertTrue(adopt_pending.is_pending(self.d))
        self.assertEqual((adopt_pending.path_for(self.d)).read_text().strip(), "Adopt or build `kicad/kicad`?")
        again = adopt_cases.record_answer(self.d, "https://github.com/partcad/partcad", "build", "changed my mind")
        self.assertFalse(again["created"])
        self.assertEqual(again["case"]["answer"], "adopt")    # the first answer stands; nothing appended
        cases = self.cases()
        self.assertEqual(len(cases), 1)
        c = cases[0]
        self.assertEqual((c["slug"], c["label"], c["answer"], c["ownerReason"], c["license"], c["stars"], c["searched"]),
                         ("bom-swap", "use", "adopt", "fits", "Apache-2.0", 589, "2026-12-06"))

    def test_last_answer_removes_adopt_pending(self):
        adopt_cases.record_answer(self.d, "https://github.com/partcad/partcad", "adopt")
        out = adopt_cases.record_answer(self.d, "https://github.com/kicad/kicad", "build")
        self.assertFalse(out["pending"])
        self.assertFalse(adopt_pending.is_pending(self.d))
        self.assertEqual([(c["label"], c["answer"]) for c in self.cases()], [("use", "adopt"), ("adapt", "build")])

    def test_refusals(self):
        for key, answer in (("https://github.com/partcad/partcad", "maybe"),       # not adopt/build
                            ("/media/model-cache/github/bomforge", "adopt"),       # a learn row is not an adopt question
                            ("https://nowhere", "adopt")):                         # not in the file
            with self.assertRaises(adopt_cases.AdoptAnswerError):
                adopt_cases.record_answer(self.d, key, answer)
        self.assertFalse((self.d / "adopt-cases.jsonl").exists())
        failed = feature(self.root, "failed-one", "searched: 2026-12-06 status: failed\n")
        with self.assertRaises(adopt_cases.AdoptAnswerError):
            adopt_cases.record_answer(failed, "x", "adopt")


class PanelTests(unittest.TestCase):
    def test_done_panel(self):
        with tempfile.TemporaryDirectory() as t:
            d = feature(Path(t), "bom-swap", CONTRACT)
            adopt_cases.record_answer(d, "https://github.com/partcad/partcad", "adopt", "fits")
            p = prior_art_panel.panel(d)
            self.assertEqual(p["state"], "done")
            self.assertEqual(p["counts"], {"use": 1, "adapt": 1, "learn": 1, "ignore": 1})
            self.assertEqual([(a["name"], (a["answer"] or {}).get("answer")) for a in p["adopt"]],
                             [("partcad/partcad", "adopt"), ("kicad/kicad", None)])
            self.assertEqual(p["othersTotal"], 2)
            self.assertIn("1 of 2", p["message"])
            self.assertEqual(p["failures"], ["labelling (failed: GPU busy, the model did not run)"])

    def test_failed_and_missing_and_error(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            f = prior_art_panel.panel(feature(root, "f", "searched: 2026-12-06 status: failed\nqueries:\n- model: query writing (failed: x)\n"))
            self.assertEqual(f["state"], "failed")
            self.assertIn("retry", f["message"])
            self.assertNotIn("nothing found", f["message"])
            self.assertEqual(prior_art_panel.panel(feature(root, "m", None))["state"], "no-search")
            e = prior_art_panel.panel(feature(root, "e", "garbage\n"))
            self.assertEqual(e["state"], "error")
            self.assertNotIn("nothing found", e["message"])

    def test_others_are_capped_but_counted(self):
        rows = "\n".join(f"- p{i} https://www.npmjs.com/package/p{i} | label: learn | license: MIT | stars: 0 | last commit: unknown | reason: r"
                         for i in range(prior_art_panel.OTHERS_LIMIT + 5))
        with tempfile.TemporaryDirectory() as t:
            p = prior_art_panel.panel(feature(Path(t), "big", "searched: 2026-12-06 status: done\nrows:\n" + rows + "\n"))
            self.assertEqual(p["othersTotal"], prior_art_panel.OTHERS_LIMIT + 5)
            self.assertEqual(len(p["others"]), prior_art_panel.OTHERS_LIMIT)


class DecisionLineTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = feature(Path(t.name), "bom-swap", CONTRACT)
        self.pc = "https://github.com/partcad/partcad"
        self.kc = "https://github.com/kicad/kicad"

    def lines(self):
        return {a["key"]: a["decisionLine"] for a in prior_art_panel.panel(self.d)["adopt"]}

    def hold(self, key, reason):
        with open(self.d / "adopt-held.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"key": key, "feature": "bom-swap", "reason": reason}) + "\n")

    def test_adopt_build_and_ceo_lines(self):
        adopt_cases.record_decision(self.d, self.pc, "adopt", "permissive licence")
        self.hold(self.kc, "GPL needs a call")
        self.assertEqual(self.lines(), {self.pc: "adopt — permissive licence", self.kc: "for CEO: GPL needs a call"})
        adopt_cases.record_decision(self.d, self.kc, "build", "copyleft")
        self.assertEqual(self.lines()[self.kc], "build — copyleft")   # a case beats a held record

    def test_open_row_has_no_line_and_bad_held_file_is_tolerated(self):
        self.assertEqual(self.lines(), {self.pc: None, self.kc: None})
        (self.d / "adopt-held.jsonl").write_text("not json\n\n[1]\n", encoding="utf-8")
        self.assertEqual(self.lines(), {self.pc: None, self.kc: None})

    def test_owner_case_without_reason_is_bare_and_held_not_counted_open(self):
        adopt_cases.record_answer(self.d, self.pc, "build")
        self.assertEqual(self.lines()[self.pc], "build")
        self.hold(self.kc, "why")
        self.assertEqual(self.lines()[self.kc], "for CEO: why")


class GrillSeedTests(unittest.TestCase):
    def test_contract_rows_become_questions_and_answered_ones_are_skipped(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            d = feature(root, "bom-swap", CONTRACT)
            proto = root / "protocol.md"
            proto.write_text("protocol", encoding="utf-8")
            seed = grill.build_seed("bom-swap", root, root / "repos", proto)[0]
            self.assertIn("Adopt or build `partcad/partcad`?", seed)
            self.assertIn("Adopt or build `kicad/kicad`?", seed)
            self.assertNotIn("bomforge`?", seed)
            self.assertEqual(adopt_pending.path_for(d).read_text().splitlines(),
                             ["Adopt or build `partcad/partcad`?", "Adopt or build `kicad/kicad`?"])
            adopt_cases.record_answer(d, "https://github.com/partcad/partcad", "adopt")
            seed = grill.build_seed("bom-swap", root, root / "repos", proto)[0]
            self.assertNotIn("Adopt or build `partcad/partcad`?", seed)
            self.assertIn("Adopt or build `kicad/kicad`?", seed)


@unittest.skipIf(create_app is None, "flask and markdown are not installed")
class RouteTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.client = create_app(self.root).test_client()
        r = self.client.post("/api/features", json={"title": "Bom swap", "request": "x"})
        self.slug = r.get_json()["slug"]
        (self.root / self.slug / "prior-art.md").write_text(CONTRACT, encoding="utf-8")

    def test_get_and_answer(self):
        p = self.client.get(f"/api/features/{self.slug}/prior-art").get_json()
        self.assertEqual(len(p["adopt"]), 2)
        url = f"/api/features/{self.slug}/prior-art/answer"
        r = self.client.post(url, json={"key": "https://github.com/kicad/kicad", "answer": "build", "reason": "GPL"})
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(self.client.post(url, json={"key": "https://github.com/kicad/kicad", "answer": "build"}).status_code, 200)
        self.assertEqual(self.client.post(url, json={"key": "https://github.com/kicad/kicad", "answer": "maybe"}).status_code, 400)
        self.assertEqual(self.client.post(url, json={"answer": "adopt"}).status_code, 400)
        p = self.client.get(f"/api/features/{self.slug}/prior-art").get_json()
        self.assertEqual([(a["answer"] or {}).get("ownerReason") for a in p["adopt"]], [None, "GPL"])


if __name__ == "__main__":
    unittest.main()
