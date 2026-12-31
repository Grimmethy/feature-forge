import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core.search_utils import STOPWORDS, extract_words


class ExtractWordsTests(unittest.TestCase):
    def test_acceptance_case(self):
        self.assertEqual(extract_words('POST /claim from store.py'), ['POST', 'claim', 'store.py'])

    def test_prose_drops_stopwords_and_punctuation(self):
        self.assertEqual(extract_words('Add the claim, then fix a bug in the queue!'),
                         ['Add', 'claim', 'then', 'fix', 'bug', 'queue'])

    def test_file_names_are_kept(self):
        self.assertEqual(extract_words('open store.py and app.js'), ['open', 'store.py', 'app.js'])

    def test_trailing_period_is_stripped(self):
        self.assertEqual(extract_words('see store.py.'), ['see', 'store.py'])

    def test_path_is_one_token(self):
        self.assertEqual(extract_words('edit server/core/store.py'), ['edit', 'server/core/store.py'])

    def test_leading_slash_is_stripped(self):
        self.assertEqual(extract_words('/claim'), ['claim'])

    def test_backticked_identifier_is_one_token(self):
        self.assertEqual(extract_words('call `create_feature` now'), ['call', 'create_feature', 'now'])

    def test_empty_backtick_pair_yields_nothing(self):
        self.assertEqual(extract_words('``'), [])
        self.assertEqual(extract_words('x `` y'), ['x', 'y'])

    def test_mixed_input_keeps_order_of_appearance(self):
        self.assertEqual(extract_words('zeta `alpha` /beta gamma.py'), ['zeta', 'alpha', 'beta', 'gamma.py'])

    def test_duplicates_removed_keeping_first_case_insensitively(self):
        self.assertEqual(extract_words('Claim claim CLAIM store.py claim'), ['Claim', 'store.py'])

    def test_stopwords_are_frozenset_of_twelve_and_match_case_insensitively(self):
        self.assertIsInstance(STOPWORDS, frozenset)
        self.assertEqual(len(STOPWORDS), 12)
        self.assertEqual(extract_words('From The'), [])

    def test_empty_input_returns_empty_list(self):
        self.assertEqual(extract_words(''), [])


if __name__ == '__main__':
    unittest.main()
