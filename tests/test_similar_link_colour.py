"""The titles under 'Similar features' on the New feature form are links; the browser default link blue is unreadable on the dark theme.
They take the theme text colour, underlined so they still read as links. The text colour must read at 4.5:1 on the page and the panel background in both colour schemes."""
import re
import unittest
from pathlib import Path

HTML = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text(encoding="utf-8")


def _lum(hex_colour: str) -> float:
    rgb = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _vars(block: str) -> dict:
    out = {}
    for name, value in re.findall(r"--([a-z]+):(#[0-9a-fA-F]{3,6})\b", block):
        out[name] = "#" + "".join(c * 2 for c in value[1:]) if len(value) == 4 else value
    return out


class SimilarLinkColourTests(unittest.TestCase):
    def test_similar_links_use_the_text_colour_underlined(self):
        self.assertIn("#similar a{color:var(--text);text-decoration:underline}", HTML)

    def test_text_colour_reads_at_4_5_to_1_in_both_colour_schemes(self):
        dark = _vars(re.search(r":root\{([^}]*)\}", HTML).group(1))
        light = _vars(re.search(r"prefers-color-scheme:light\)\{:root\{([^}]*)\}", HTML).group(1))
        for name, v in (("dark", dark), ("light", light)):
            for ground in ("bg", "panel"):
                self.assertGreaterEqual(contrast(v["text"], v[ground]), 4.5, f"{name} text on {ground}")


if __name__ == "__main__":
    unittest.main()
