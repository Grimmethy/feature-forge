"""Static clearance test for the phone header at 375 px.

This test reads ``web/index.html`` as plain text and asserts that the
``@media (max-width:420px)`` block (the only one that starts at line 97)
contains rules that push ``#side header`` and ``#filters`` below the band
occupied by the Chat pill at 375 px viewport width.

This is a static check on CSS text. It cannot reach live systems, render
the page, or measure real overlap. It only verifies that the stylesheet
declarations that *should* provide clearance are present.
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
INDEX_PATH = os.path.join(REPO_ROOT, "web", "index.html")

# The Chat pill is injected by an external chat plugin outside of web/.
# It is expected to be a position:fixed element with a high z-index,
# sitting over the header band at 375 px, which is why we need clearance.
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


class TestPhoneHeaderClearance(unittest.TestCase):
    """Assert the 420 px media block gives clearance to the header and filters."""

    @classmethod
    def setUpClass(cls) -> None:
        _collect_position_hits()

    def _extract_media_block(self, css_text: str) -> str | None:
        """Extract the body of the @media (max-width:420px) block by brace matching."""
        # Locate the opening of the targeted @media rule.
        pattern = re.compile(
            r"@media\s*\(\s*max-width\s*:\s*420px\s*\)\s*\{",
            re.IGNORECASE,
        )
        match = pattern.search(css_text)
        if match is None:
            return None
        start = match.end()  # position right after the opening '{'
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

    def test_media_block_exists(self) -> None:
        """The 420 px media block must be present in web/index.html."""
        with open(INDEX_PATH, "r", encoding="utf-8") as f:
            html = f.read()
        block = self._extract_media_block(html)
        self.assertIsNotNone(
            block,
            "Expected an @media (max-width:420px) block in web/index.html",
        )

    def test_side_header_has_top_clearance(self) -> None:
        """#side header must declare margin-top or padding-top inside the 420 px block."""
        with open(INDEX_PATH, "r", encoding="utf-8") as f:
            html = f.read()
        block = self._extract_media_block(html)
        self.assertIsNotNone(block, "Expected an @media (max-width:420px) block")
        # The rule must mention #side header and a top clearance property.
        header_match = re.search(
            r"#side\s+header\s*\{([^}]*)\}",
            block,
            re.IGNORECASE | re.DOTALL,
        )
        self.assertIsNotNone(
            header_match,
            "#side header rule not found inside the 420 px media block",
        )
        rule_body = header_match.group(1)
        has_margin_top = bool(re.search(r"margin-top\s*:", rule_body))
        has_padding_top = bool(re.search(r"padding-top\s*:", rule_body))
        self.assertTrue(
            has_margin_top or has_padding_top,
            f"#side header inside the 420 px block has no top clearance; "
            f"rule body: {rule_body!r}",
        )

    def test_filters_has_top_clearance(self) -> None:
        """#filters must declare a top clearance value inside the 420 px block."""
        with open(INDEX_PATH, "r", encoding="utf-8") as f:
            html = f.read()
        block = self._extract_media_block(html)
        self.assertIsNotNone(block, "Expected an @media (max-width:420px) block")
        filters_match = re.search(
            r"#filters\s*\{([^}]*)\}",
            block,
            re.IGNORECASE | re.DOTALL,
        )
        self.assertIsNotNone(
            filters_match,
            "#filters rule not found inside the 420 px media block",
        )
        rule_body = filters_match.group(1)
        has_margin_top = bool(re.search(r"margin-top\s*:", rule_body))
        has_padding_top = bool(re.search(r"padding-top\s*:", rule_body))
        # Accept a top padding value whose first component is >= 20px,
        # which is enough clearance to clear a typical chat pill band.
        padding_match = re.search(r"padding\s*:\s*(\d+)\s*px", rule_body)
        top_spacing_ok = False
        if has_margin_top or has_padding_top:
            top_spacing_ok = True
        elif padding_match:
            top_px = int(padding_match.group(1))
            if top_px >= 20:
                top_spacing_ok = True
        self.assertTrue(
            top_spacing_ok,
            f"#filters inside the 420 px block has insufficient top spacing; "
            f"rule body: {rule_body!r}",
        )

    def test_position_fixed_hits_recorded(self) -> None:
        """Document where position:fixed rules live in web/index.html."""
        # At minimum we expect #main and #grill to be fixed.
        self.assertGreaterEqual(
            len(POSITION_FIXED_HITS_IN_INDEX),
            2,
            f"Expected at least two position:fixed declarations in web/index.html; "
            f"found: {POSITION_FIXED_HITS_IN_INDEX}",
        )

    def test_position_absolute_hits_recorded(self) -> None:
        """Document where position:absolute rules live in web/index.html."""
        # The Chat pill itself is external; zero hits here is expected.
        # We just assert the list is populated (possibly empty) for the report.
        self.assertIsInstance(
            POSITION_ABSOLUTE_HITS_IN_INDEX,
            list,
            "position:absolute hit list should be a list",
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
