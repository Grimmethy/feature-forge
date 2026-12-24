"""Word extraction for search queries.

extract_words(text) splits free text into search tokens in one re.finditer pass:
- text between a backtick pair, as in `create_feature`, is one token (stripped);
- any other run of non-space characters is one token. A leading slash and trailing
  sentence punctuation (. , ; : !) are removed, while internal dots and slashes stay,
  so server/core/store.py is one token and store.py. becomes store.py.
- empty tokens and STOPWORDS are dropped. Duplicates are removed case-insensitively,
  keeping the first occurrence. Output is not lowercased.

Path basenames are not added: server/core/store.py yields only that full path.

Pattern note: the tokenizer uses a backtick group with [^`]* (zero or more) alternated
with a non-space run. The literal one-or-more form would match ordinary prose as a single
backtick group, so the acceptance case would fail. The zero-or-more form is the deviation.
"""
import re

STOPWORDS = frozenset({"from", "a", "an", "the", "of", "to", "in", "on", "and", "or", "for", "with"})

_TOKEN_RE = re.compile(r"`([^`]*)`|\S+")
_TRAILING_PUNCT = ".,;:!?`"


def extract_words(text: str) -> list[str]:
    seen = set()
    words = []
    for m in _TOKEN_RE.finditer(text):
        if m.group(1) is not None:
            token = m.group(1).strip()
        else:
            token = m.group(0).lstrip("/`").rstrip(_TRAILING_PUNCT)
        key = token.lower()
        if not token or key in STOPWORDS or key in seen:
            continue
        seen.add(key)
        words.append(token)
    return words
