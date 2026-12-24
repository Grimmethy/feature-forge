"""Grill rounds: parse a round file, read the next unanswered round, write answers.

A round file lives at features/<slug>/grill/round-<n>.md and contains questions
with recommended answers. The owner replies in the usual style ('Q1 yes. Q2 no, ...')
and Send writes features/<slug>/grill/answers-<n>.md.

No polling, no timers. The agent's trigger watches for the answers file to appear.
"""
from __future__ import annotations

import re
from pathlib import Path


class GrillRoundError(RuntimeError):
    """Raised when a round file cannot be parsed or written."""


def parse_round(text: str) -> list[dict]:
    """Parse a round file into a list of questions.

    Each question has:
    - heading: 'Q<n> - <title>: <body>'
    - recommended: the recommended answer (from the '->' line or 'Decided by the bot' section)
    - bot_decided: list of items the bot decided, with 'say no to undo'
    """
    questions = []
    current = None
    bot_decided = []
    
    in_bot_section = False
    for line in text.splitlines():
        # Check for Q<n> heading
        m = re.match(r"^Q(\d+)\s*-\s*(.+):", line)
        if m:
            if current:
                current["bot_decided"] = bot_decided
                questions.append(current)
            current = {
                "number": int(m.group(1)),
                "title": m.group(2).strip(),
                "body": "",
                "recommended": "",
                "bot_decided": [],
            }
            bot_decided = []
            in_bot_section = False
        elif current:
            # Check for recommended answer line (starts with ->)
            m_rec = re.match(r"^\s*->\s*(.+)", line)
            if m_rec:
                current["recommended"] = m_rec.group(1).strip()
                in_bot_section = False
            # Check for "Decided by the bot" section
            elif line.strip() == "Decided by the bot, say no to undo":
                in_bot_section = True
            elif in_bot_section and line.strip() and not line.startswith("#"):
                item = line.strip()
                if item.startswith("- "):
                    item = item[2:]
                bot_decided.append(item)
            else:
                current["body"] += line + "\n"
    
    if current:
        current["bot_decided"] = bot_decided
        questions.append(current)
    
    return questions


def read_open_round(slug: str, root: Path | None = None) -> dict | None:
    """Read the next unanswered round for a feature.

    Returns None if no unanswered round exists.
    """
    grill_dir = Path(root) / "features" / slug / "grill" if root else Path(f"features/{slug}/grill")
    
    # Find the next round file
    round_files = sorted(grill_dir.glob("round-*.md"))
    if not round_files:
        return None
    
    for round_file in round_files:
        # Check if this round has been answered
        answers_file = round_file.parent / f"answers-{round_file.stem.split('-')[1]}.md"
        if not answers_file.exists():
            text = round_file.read_text(encoding="utf-8", errors="replace")
            return {
                "number": int(round_file.stem.split('-')[1]),
                "questions": parse_round(text),
                "file": str(round_file),
            }
    
    return None


def write_answers(slug: str, round_number: int, answers: str, root: Path | None = None) -> Path:
    """Write the owner's answers to features/<slug>/grill/answers-<n>.md.

    Returns the path to the written file.
    """
    grill_dir = Path(root) / "features" / slug / "grill" if root else Path(f"features/{slug}/grill")
    grill_dir.mkdir(parents=True, exist_ok=True)
    
    answers_file = grill_dir / f"answers-{round_number}.md"
    answers_file.write_text(answers, encoding="utf-8")
    
    return answers_file
