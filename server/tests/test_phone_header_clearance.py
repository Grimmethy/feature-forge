"""Static clearance test for the phone header at 375 px.

This test reads ``web/index.html`` as plain text and asserts that the
``@media (max-width:420px)`` block gives ``#side header`` and ``#filters``
top clearance of at least MIN_TOP_CLEARANCE_PX, so they sit below the band
occupied by the Chat pill at 375 px viewport width.

This is a static check on CSS text. It cannot render the page or measure
real overlap. A mutant test applies known-bad edits to an in-memory copy of
the HTML and checks that the same checks reject each one.
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
INDEX_PATH = os.path.join(REPO_ROOT, "web", "index.html")

# Top clearance floor, in px, for #side header and #filters inside the
# 420 px block. This is the value already declared in web/index.html.
MIN_TOP_CLEARANCE_PX = 48

# The Chat pill is injected by an external chat plugin outside of web/.
POSITION_FIXED_HITS_IN_INDEX: list[str] = []
POSITION_ABSOLUTE_HITS_IN_INDEX: list[str] = []


def _collect_position_hits() -> None:
    """Populate the two hit lists by grepping web/index.html."""
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        lines = f.readlines()
    for lineno, line in enumerate(lines, start=1):
        if "position:fixed" in line:
            POSITION_FIXED_HITS_IN_INDEX.append(f"web/index.html:{lineno}")
        if "position:absolute" in line:
            POSITION_ABSOLUTE_HITS_IN_INDEX.append(f"web/index.html:{lineno}")


def _read_index() -> str:
    with open(INDEX_PATH, "r", encoding="utf-8") as f:
        return f.read()


def _extract_media_block(css_text: str) -> str | None:
    """Extract the body of the @media (max-width:420px) block by brace matching."""
    pattern = re.compile(
        r"@media\s*\(\s*max-width\s*:\s*420px\s*\)\s*\{",
        re.IGNORECASE,
    )
    match = pattern.search(css_text)
    if match is None:
        return None
    start = match.end()
    brace_depth = 1
    i = start
    while i < len(css_text) and brace_depth > 0:
        ch = css_text[i]
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth -= 1
        i += 1
    if brace_depth != 0:
        return None
    return css_text[start:i - 1]


def _rule_body(block: str, selector: str) -> str | None:
    """Return the declarations of the first rule for selector inside block."""
    match = re.search(selector + r"\s*\{([^}]*)\}", block, re.IGNORECASE | re.DOTALL)
    return None if match is None else match.group(1)


def _px_value(body: str, prop: str) -> int | None:
    """Return the px value of an explicit longhand such as margin-top, or None."""
    match = re.search(prop + r"\s*:\s*(\d+)\s*px", body, re.IGNORECASE)
    return None if match is None else int(match.group(1))


def _check_side_header(block: str) -> None:
    """Raise AssertionError unless #side header has top clearance >= the floor."""
    body = _rule_body(block, r"#side\s+header")
    if body is None:
        raise AssertionError("#side header rule not found inside the 420 px media block")
    top = _px_value(body, "margin-top")
    if top is None:
        top = _px_value(body, "padding-top")
    if top is None or top < MIN_TOP_CLEARANCE_PX:
        raise AssertionError(
            f"#side header top clearance must be >= {MIN_TOP_CLEARANCE_PX}px; "
            f"got {top!r}; rule body: {body!r}"
        )


def _check_filters(block: str) -> None:
    """Raise AssertionError unless #filters has top clearance >= the floor."""
    body = _rule_body(block, r"#filters")
    if body is None:
        raise AssertionError("#filters rule not found inside the 420 px media block")
    top = _px_value(body, "margin-top")
    if top is None:
        top = _px_value(body, "padding-top")
    if top is None:
        # Shorthand padding: the first number is the top value.
        match = re.search(r"padding\s*:\s*(\d+)", body, re.IGNORECASE)
        if match is not None:
            top = int(match.group(1))
    if top is None or top < MIN_TOP_CLEARANCE_PX:
        raise AssertionError(
            f"#filters top clearance must be >= {MIN_TOP_CLEARANCE_PX}px; "
            f"got {top!r}; rule body: {body!r}"
        )


def _check_clearance(html: str) -> None:
    """Run every clearance check against an HTML text."""
    block = _extract_media_block(html)
    if block is None:
        raise AssertionError("Expected an @media (max-width:420px) block in web/index.html")
    _check_side_header(block)
    _check_filters(block)


# (name, original text, mutated text). Each mutation must be rejected.
MUTATIONS = [
    (
        "drop #side header margin-top",
        "#side header{flex-wrap:wrap;margin-top:48px}",
        "#side header{flex-wrap:wrap}",
    ),
    (
        "zero #filters top padding",
        "#filters{padding:48px 8px 6px}",
        "#filters{padding:0 8px 6px}",
    ),
    (
        "rename the 420px media query",
        "@media (max-width:420px){",
        "@media (max-width:421px){",
    ),
]


class TestPhoneHeaderClearance(unittest.TestCase):
    """Assert the 420 px media block gives clearance to the header and filters."""

    @classmethod
    def setUpClass(cls) -> None:
        _collect_position_hits()

    def test_media_block_exists(self) -> None:
        """The 420 px media block must be present in web/index.html."""
        block = _extract_media_block(_read_index())
        self.assertIsNotNone(
            block,
            "Expected an @media (max-width:420px) block in web/index.html",
        )

    def test_clearance_passes_on_index(self) -> None:
        """Both clearance checks pass on the unedited web/index.html."""
        _check_clearance(_read_index())

    def test_side_header_has_top_clearance(self) -> None:
        """#side header must give at least the floor of top clearance."""
        block = _extract_media_block(_read_index())
        self.assertIsNotNone(block, "Expected an @media (max-width:420px) block")
        _check_side_header(block)

    def test_filters_has_top_clearance(self) -> None:
        """#filters must give at least the floor of top clearance."""
        block = _extract_media_block(_read_index())
        self.assertIsNotNone(block, "Expected an @media (max-width:420px) block")
        _check_filters(block)

    def test_mutants_are_caught(self) -> None:
        """Each known-bad edit to the HTML text must be rejected by the checks."""
        html = _read_index()
        for name, original, mutated in MUTATIONS:
            with self.subTest(mutation=name):
                self.assertEqual(
                    html.count(original),
                    1,
                    f"expected exactly one occurrence of {original!r} in web/index.html",
                )
                with self.assertRaises(AssertionError):
                    _check_clearance(html.replace(original, mutated, 1))

    def test_position_fixed_hits_recorded(self) -> None:
        """Document where position:fixed rules live in web/index.html."""
        self.assertGreaterEqual(
            len(POSITION_FIXED_HITS_IN_INDEX),
            2,
            f"Expected at least two position:fixed declarations in web/index.html; "
            f"found: {POSITION_FIXED_HITS_IN_INDEX}",
        )

    def test_position_absolute_hits_recorded(self) -> None:
        """web/index.html has no position:absolute rules; the Chat pill is external."""
        self.assertEqual(
            POSITION_ABSOLUTE_HITS_IN_INDEX,
            [],
            f"Expected no position:absolute declarations in web/index.html; "
            f"found: {POSITION_ABSOLUTE_HITS_IN_INDEX}",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
