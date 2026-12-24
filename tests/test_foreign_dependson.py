import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.core.foreign_deps import filter_foreign_deps  # noqa: E402
from server.core.piece_repo_lint import lint_inline_repo_title  # noqa: E402
from server.core.piece_repo import parse_piece_repo  # noqa: E402


class ForeignDependsOnTests(unittest.TestCase):
    def test_same_repo_chain_keeps_dependson(self):
        # Protected case: same-repo chain keeps its dependsOn with no warning.
        kept, warnings = filter_foreign_deps([('t-8b', 'grillbot')], 'grillbot', '8/8c')
        self.assertEqual(kept, ['t-8b'])
        self.assertEqual(warnings, [])

    def test_cross_repo_prev_piece_dropped_with_warning(self):
        kept, warnings = filter_foreign_deps([('t-9e', 'agent-manager')], 'grillbot', '9/9f')
        self.assertEqual(kept, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn('t-9e', warnings[0])

    def test_cross_repo_item_dep_dropped_with_warning(self):
        kept, warnings = filter_foreign_deps([('t-dep', 'agent-manager')], 'grillbot', '8/8a')
        self.assertEqual(kept, [])
        self.assertEqual(len(warnings), 1)

    def test_unknown_dep_repo_kept_with_warning(self):
        kept, warnings = filter_foreign_deps([('t-x', None)], 'grillbot', '8/8c')
        self.assertEqual(kept, ['t-x'])
        self.assertEqual(len(warnings), 1)

    def test_inline_repo_in_title_rejected(self):
        pieces = [{'id': '9f', 'title': 'Fix it (Repo: agent-manager; detail)', 'body': 'x'}]
        warnings = lint_inline_repo_title(pieces)
        self.assertEqual(len(warnings), 1)
        self.assertIn('9f', warnings[0])

    def test_body_repo_line_still_routes(self):
        self.assertEqual(parse_piece_repo('Title\nRepo: grillbot\nbody'), 'grillbot')


if __name__ == '__main__':
    unittest.main()
