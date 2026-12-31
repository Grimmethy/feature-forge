import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[0]))
from test_repo_line_routing import RoutingBase
from server.core import file_next, manager

FILED = '2026-11-14T04:00:00Z'
ITEM = '- [ ] FF-6 One <!-- -->\n  Store it. Repo: beta.\n'


# 2026-12-24: a merged task counts as building an item only when it belongs to that feature (its featureSlug, else its title names the
# item and the feature). A mention in the text alone does not stop the item.
class OwnershipTests(RoutingBase):
    def _done(self, name, rec):
        d = self.beta / 'queue' / 'done'
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(rec if isinstance(rec, str) else json.dumps(rec), encoding='utf-8')

    def _passed_lines(self):
        p = manager._root(self.root) / self.slug / 'notes.md'
        return p.read_text(encoding='utf-8').splitlines() if p.exists() else []

    def _other_b_record(self):
        return {'id': 'b1', 'title': 'FF-6 of Other', 'featureSlug': 'other-feature', 'mergedAt': FILED,
                'promptContext': {'rawText': 'Other: FF-6 also mentions ' + self.slug}}

    def test_another_features_merged_ff6_that_mentions_this_slug_does_not_stop_this_ff6(self):
        self.checklist(ITEM)
        self._done('adhoc-other-ff-6.json', self._other_b_record())
        u = file_next.next_unit(self.slug, self.root)
        self.assertEqual(u and u['item'], 'FF-6')

    def test_a_hand_carry_titled_for_this_ff6_still_stops_it(self):
        self.checklist(ITEM)
        self._done('adhoc-carry-ff-6.json', {'id': 'c1', 'title': 'FF-6 of Thing', 'mergedAt': FILED, 'promptContext': {'rawText': 'Thing: FF-6'}})
        self.assertIsNone(file_next.next_unit(self.slug, self.root))

    def test_an_unreadable_or_unowned_record_does_not_stop_the_item(self):
        self.checklist(ITEM)
        self._done('adhoc-bad-ff-6.json', '{not json')
        self._done('adhoc-untitled-ff-6.json', {'id': 'd1', 'title': 'FF-6 of Other', 'mergedAt': FILED, 'promptContext': {'rawText': 'Thing FF-6 ' + self.slug}})
        u = file_next.next_unit(self.slug, self.root)
        self.assertEqual(u and u['item'], 'FF-6')

    def test_the_passed_over_note_is_written_once_over_two_passes(self):
        self.checklist(ITEM)
        self._done('adhoc-other-ff-6.json', self._other_b_record())
        file_next.next_unit(self.slug, self.root)
        u = file_next.next_unit(self.slug, self.root)
        self.assertEqual(u and u['item'], 'FF-6')
        hits = [ln for ln in self._passed_lines() if 'passed over adhoc-other-ff-6 ' in ln]
        self.assertEqual(len(hits), 1, hits)


if __name__ == '__main__':
    unittest.main()
