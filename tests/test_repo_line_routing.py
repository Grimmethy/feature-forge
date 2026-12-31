"""A task is filed into the repo its own text names, wherever the 'Repo:' line sits (2026-12-21: an item that ended '... Repo: agent-manager.' was
filed into the entry's repo, and the lane stopped because the code was not in its checkout). File, file-next, the task text, the manager's lookup and
the premium switch must all agree on that repo. Plain unittest, standard library only."""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))
from test_manager import NOW, Base
from server.core import checklist, file_next, filing, manager, piece_repo, store

FILED = "2026-11-14T04:00:00Z"


class NamedRepoTests(unittest.TestCase):
    def test_the_shapes_that_name_a_repo(self):
        for lines in (["Repo: beta"], ["Do it.", "Repo: beta."], ["repo: beta (/r/beta). More."], ["- Repo: `beta`"],
                      ["A prompt is stored with its model. Repo: beta.", "Milestone 1: in."], ["Stored. Repo: beta. Milestone 1: in."],
                      ["Stored! Repo: beta; then more."], ["Text <!-- repo: beta -->"]):
            with self.subTest(lines=lines):
                self.assertEqual(piece_repo.named_repo(lines), "beta")

    def test_a_mention_does_not_name_a_repo(self):
        for lines in (["An item whose body says 'Repo: beta' is filed elsewhere."], ["The pipeline reads the repo: beta field."], ["The pipeline reads the Repo: beta field."],
                      ["SAW. A first line `repo: <name>` in the body set it."], ["Repo: <name>"], []):
            with self.subTest(lines=lines):
                self.assertIsNone(piece_repo.named_repo(lines))

    def test_a_line_that_starts_with_repo_wins_over_a_sentence(self):
        self.assertEqual(piece_repo.named_repo(["Like the other one. Repo: gamma.", "Repo: beta."]), "beta")


class RoutingBase(Base):
    def setUp(self):
        super().setUp()
        self.beta = self.tmp / "beta-pipe"
        (self.beta / "queue" / "review").mkdir(parents=True)
        Path(os.environ["FEATUREFORGE_PROJECTS"]).write_text(json.dumps([
            {"repoRoot": "/r/alpha", "pipelineDir": str(self.pipe), "domainsPath": "x", "label": "alpha"},
            {"repoRoot": "/r/beta", "pipelineDir": str(self.beta), "domainsPath": "y", "label": "beta"},
        ]))
        self.texts, self.envs = [], []

        def run(cmd, **kw):
            self.texts.append(json.loads(Path(cmd[cmd.index("--prompt-context-file") + 1]).read_text())["rawText"])
            self.envs.append((kw["env"]["AGENT_MANAGER_REPO_ROOT"], kw["env"]["AGENT_MANAGER_PIPELINE_DIR"], cmd))
            return type("R", (), {"returncode": 0, "stdout": "queued adhoc task: /q/adhoc/t-new.json\n", "stderr": ""})()
        filing.runner = run                                   # Base.restore puts the real one back

    def checklist(self, text):
        store.write_file(self.slug, "checklist.md", "# Checklist: Thing\n\n" + text, self.root)


class FilingTests(RoutingBase):
    def test_a_repo_sentence_at_the_end_of_the_body_files_there_and_the_text_says_so(self):
        self.checklist("- [ ] FF-1 One <!-- premium: true -->\n  Store every reply with its model. Repo: beta.\n  Milestone 1: in.\n")
        r = filing.file_item(self.slug, "FF-1", root=self.root)
        self.assertEqual(r["repo"], "beta")
        self.assertEqual(self.envs[0][:2], ("/r/beta", str(self.beta)))
        self.assertEqual(self.texts[0].split("\n\n")[1], "Repo: beta.")
        self.assertEqual(self.items()["FF-1"]["meta"]["pipeline"], "beta")
        self.assertIn("project=/r/beta", self.posts[0])

    def test_an_unknown_repo_in_a_later_line_is_refused_by_name_and_nothing_is_queued(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n  Do it.\n  Repo: ghost. The new one.\n")
        with self.assertRaisesRegex(filing.NotRegisteredError, "ghost is not a registered"):
            filing.file_item(self.slug, "FF-1", root=self.root)
        self.assertEqual(self.envs, [])
        self.assertIsNone(self.items()["FF-1"]["meta"].get("task"))

    def test_a_piece_line_beats_the_items_sentence_and_the_other_piece_takes_it(self):
        self.checklist("- [ ] FF-1 Step <!-- -->\n  Two parts. Repo: beta.\n  - [ ] 1a First\n    Repo: alpha\n  - [ ] 1b Second\n")
        r = filing.file_item(self.slug, "FF-1", root=self.root)
        self.assertEqual([p["repo"] for p in r["pieces"]], ["alpha", "beta"])
        self.assertEqual([e[1] for e in self.envs], [str(self.pipe), str(self.beta)])
        self.assertEqual([t.split("\n\n")[1] for t in self.texts], ["Repo: alpha.", "Repo: beta."])

    def test_a_dependency_on_an_item_filed_into_another_repo_is_dropped_with_a_warning(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n  Repo: beta.\n- [ ] FF-2 Two <!-- deps: FF-1 -->\n  Do it.\n")
        filing.file_item(self.slug, "FF-1", root=self.root)
        r = filing.file_item(self.slug, "FF-2", root=self.root)
        self.assertNotIn("--depends-on", self.envs[1][2])
        self.assertIn("repo beta", " ".join(r["warnings"]))

    def test_a_dependency_inside_the_same_other_repo_is_kept(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n  Repo: beta.\n- [ ] FF-2 Two <!-- deps: FF-1 -->\n  Repo: beta.\n")
        filing.file_item(self.slug, "FF-1", root=self.root)
        filing.file_item(self.slug, "FF-2", root=self.root)
        self.assertIn("t-new", self.envs[1][2][self.envs[1][2].index("--depends-on") + 1])

    def test_premium_after_filing_goes_to_the_pipeline_that_holds_the_task(self):
        for head, body in (("task: t-new pipeline: pipeline: beta", "  Do it.\n"), ("filed: 2026-11-14 pipeline: pipeline: alpha", "  - [ ] 1a First <!-- task: t-p repo: beta -->\n")):
            with self.subTest(head=head):
                self.posts.clear()
                self.checklist(f"- [ ] FF-1 One <!-- {head} -->\n{body}")
                filing.set_flag(self.slug, "FF-1", "premium", True, self.root)
                self.assertEqual(len(self.posts), 1)
                self.assertIn("project=/r/beta", self.posts[0])


class FileNextTests(RoutingBase):
    def test_a_tick_files_the_next_item_into_the_repo_its_sentence_names(self):
        self.checklist("- [ ] FF-1 One <!-- -->\n  Store it. Repo: beta.\n")
        managed = self.tmp / "managed.txt"
        managed.write_text(self.slug + "\n")
        env = {"FEATUREFORGE_MANAGED_FEATURES": str(managed), "FEATUREFORGE_MANAGER_MODE": "on", "FEATUREFORGE_MANAGER_FILE_NEXT": "on"}
        saved = dict(os.environ)
        os.environ.update(env)
        try:
            r = manager.tick(self.root, NOW)
        finally:
            os.environ.clear()
            os.environ.update(saved)
        self.assertEqual(r["item"], "FF-1")
        self.assertEqual([e[1] for e in self.envs], [str(self.beta)])

    def test_an_item_a_merged_carry_built_in_its_own_repo_is_not_filed_again(self):
        (self.beta / "queue" / "done").mkdir()
        (self.beta / "queue" / "done" / "adhoc-carried-ff-1-thing.json").write_text(json.dumps(
            {"id": "c1", "title": "FF-1 of Thing", "mergedAt": FILED, "promptContext": {"rawText": "Thing: FF-1"}}))
        self.checklist("- [ ] FF-1 One <!-- -->\n  Store it. Repo: beta.\n")
        self.assertEqual(file_next.built_by_merged_task(self.slug, "FF-1", self.root), "c1")
        self.assertIsNone(file_next.next_unit(self.slug, self.root))


class LookupTests(RoutingBase):
    def labels(self):
        return {c["item"]: c["label"] for c in manager.candidates(self.root)}

    def test_a_task_filed_into_the_named_repo_is_found_there(self):
        (self.beta / "queue" / "review" / "t-1.json").write_text(json.dumps({"status": "review"}))
        for stamp in ("pipeline: pipeline: beta", ""):
            with self.subTest(stamp=stamp):
                self.checklist(f"- [ ] FF-1 One <!-- task: t-1 {stamp} -->\n  Store it. Repo: beta.\n")
                self.assertEqual(self.labels(), {"FF-1": "review"})

    def test_a_task_misfiled_before_the_fix_is_still_found_where_it_sits(self):
        self.put("review", "t-1", {"status": "review"})
        for stamp in ("pipeline: pipeline: alpha", ""):
            with self.subTest(stamp=stamp):
                self.checklist(f"- [ ] FF-1 One <!-- task: t-1 {stamp} -->\n  Store it. Repo: beta.\n")
                self.assertEqual(self.labels(), {"FF-1": "review"})

    def test_a_filed_piece_is_found_in_the_repo_recorded_on_it(self):
        (self.beta / "queue" / "review" / "t-p.json").write_text(json.dumps({"status": "review"}))
        self.checklist("- [ ] FF-1 One <!-- -->\n  - [ ] 1a First <!-- task: t-p repo: beta -->\n")
        self.assertEqual(self.labels(), {"FF-1/1a": "review"})

    def test_an_older_piece_with_no_repo_recorded_is_still_found_in_the_feature_repo(self):
        # Nothing on the piece says where it went, and the item's stamp is the last filed piece's pipeline: it is looked for in the feature repo first.
        self.put("review", "t-old-piece", {"status": "review"})
        self.checklist("- [ ] FF-1 One <!-- filed: 2026-11-14 pipeline: pipeline: beta -->\n  Two parts. Repo: beta.\n  - [ ] 1a First <!-- task: t-old-piece -->\n")
        self.assertEqual(self.labels(), {"FF-1/1a": "review"})


if __name__ == "__main__":
    unittest.main()
