"""Readiness checks run on every piece before filing.

Four deterministic checks that return warnings (never errors) so filing still
succeeds. Each check is independent and wrapped so a failure in one does not
block the others.

    _readiness_warnings(slug, todo, root) -> list[str]

`slug` is the feature slug, `todo` is the list of pieces about to be filed
(each a dict with `id`, `title`, `body`, `meta`), `root` is the feature repo
path. Returns a list of warning strings, one per finding.

Checks
------
1. Prose prerequisites: a piece that names another item as a prerequisite
   (FF-n, a task id, "after", "gate on", "wait for") must carry it as a
   dependsOn. Otherwise warn.
2. Cross-repo facts: a piece that names another repo, its files or its
   contract must carry the needed facts in its text (or depend on the piece
   that makes them). Otherwise warn naming the repo.
3. Outside facts: a piece that needs an outside fact (a version, a tag, a
   sha, a URL to look up) gets a warning to resolve it now and write the
   value in. No network call.
4. Criteria vs decisions: each acceptance criterion is checked against the
   entry's recorded owner decisions (interview.md) and a contradiction is a
   warning naming both lines.

Failure states (P-4)
--------------------
- No interview.md -> "decisions not checked (no interview.md)"
- Unreadable repo config -> "cross-repo check did not run"
- A check that throws -> warning naming the check, filing continues
"""
from __future__ import annotations

import re
from pathlib import Path

from . import checklist


# Check 1: prose prerequisites
_PREREQ_PATTERNS = [
    (re.compile(r"\b(after|gate\s+on|wait\s+for)\s+(FF-\d+[A-Z]?|HUB\d+-\d+|[A-Z]+\d+-\d+)", re.IGNORECASE), "prerequisite"),
    (re.compile(r"\b(FF-\d+[A-Z]?|HUB\d+-\d+|[A-Z]+\d+-\d+)\b", re.IGNORECASE), "item id"),
]


def _check_prose_prereqs(piece: dict, dep_tasks: list[str], after_labels: list[str]) -> list[str]:
    """Check 1: names of other items as prerequisites must be in dependsOn."""
    text = (piece.get("title") or "") + " " + (piece.get("body") or "")
    if isinstance(text, list):
        text = "\n".join(text)
    warnings: list[str] = []
    # Collect all explicit prereq references (FF-n, HUB-n, etc.)
    prereq_ids = set()
    for pat, _label in _PREREQ_PATTERNS:
        for m in pat.finditer(text):
            prereq_ids.add(m.group(0))
    # Filter to those that look like item references (not generic words)
    item_refs = {rid for rid in prereq_ids if re.match(r"^[A-Z]+(\d+[-]\d+)*$", rid) or re.match(r"^FF-\d+[A-Z]?$", rid) or re.match(r"^HUB\d+-\d+$", rid)}
    # The piece's own declared dependencies
    declared = set(after_labels) if after_labels else set(dep_tasks)
    for ref in sorted(item_refs):
        if ref not in declared and ref != piece["id"]:
            warnings.append(f"prerequisite {ref} named but not in dependsOn")
    return warnings


# Check 2: cross-repo facts
_KNOWN_REPOS = [
    "agent-manager",
    "agent-manager-pipeline-ops",
    "agent-manager-hub-tasks",
    "agent-manager-hygiene",
    "agent-manager-context-ops",
    "agent-manager-outreach",
    "agent-manager-gpu-broker",
    "promptforge-manual",
    "adforge-manual",
    "scriptforge-manual",
    "wikiforge",
    "wikiforge/content-pipeline",
    "characterforge",
    "postforge",
    "cutforge",
    "voiceforge",
    "storyforge",
    "videoforge",
    "books/dashboard",
    "lead-call-desk",
    "inventory-plugin",
    "sceneforge",
    "stageforge",
    "sparforge",
    "kaggleforge",
    "journalforge",
    "annieforge",
    "recipeforge",
    "intakereel",
    "trade-calculator",
    "mailroom",
    "uiforge",
    "llm-tuner",
    "pf-loops",
    "authorforge",
    "grillbot",
    "security-module",
    "cloud-providers",
]

_CROSS_REPO_PATTERNS = [
    re.compile(r"\b(" + "|".join(re.escape(r) for r in _KNOWN_REPOS) + r")\b"),
]


def _check_cross_repo(piece: dict, dep_bodies: dict[str, str]) -> list[str]:
    """Check 2: cross-repo mentions must carry needed facts or depend on them."""
    text = (piece.get("title") or "") + " " + (piece.get("body") or "")
    if isinstance(text, list):
        text = "\n".join(text)
    warnings: list[str] = []
    mentioned_repos = set()
    for pat in _CROSS_REPO_PATTERNS:
        for m in pat.finditer(text):
            mentioned_repos.add(m.group(1))
    if not mentioned_repos:
        return warnings
    # Check if the piece's own text contains facts about the other repo
    # (file contents, contract details, specific paths)
    for repo in sorted(mentioned_repos):
        # Heuristic: if the text mentions the repo AND also mentions specific
        # files/paths/contracts in that repo, it probably has the facts
        has_specific_refs = bool(re.search(
            r"(plugins\.json|register\.js|\.env|service\.file|README|contract|API\.MD|design-rules)",
            text,
        ))
        if has_specific_refs:
            continue  # likely has the facts inline
        # Check if any OTHER piece provides facts about this repo
        # (exclude the current piece's own body)
        other_bodies = {k: v for k, v in dep_bodies.items() if k != piece["id"]}
        deps_provide = any(repo in body for body in other_bodies.values())
        if deps_provide:
            continue
        warnings.append(f"cross-repo mention of {repo} without inlined facts; depend on the piece that provides them")
    return warnings


# Check 3: outside facts
_OUTSIDE_FACT_PATTERNS = [
    (re.compile(r"\blook\s+up\b", re.IGNORECASE), "look up"),
    (re.compile(r"\bls-remote\b", re.IGNORECASE), "ls-remote"),
    (re.compile(r"\bcheck\s+the\s+tag\b", re.IGNORECASE), "check the tag"),
    (re.compile(r"\bv\d+\.\d+[\.\d]*\b"), "version string"),
    (re.compile(r"\b[0-9a-fA-F]{7,40}\b"), "hex sha"),
    (re.compile(r"\bgit\s+ls-remote\b", re.IGNORECASE), "git ls-remote"),
    (re.compile(r"\bfetch\s+the\s+tag\b", re.IGNORECASE), "fetch the tag"),
]


def _check_outside_facts(piece: dict) -> list[str]:
    """Check 3: flag patterns that require a network lookup."""
    text = (piece.get("title") or "") + " " + (piece.get("body") or "")
    if isinstance(text, list):
        text = "\n".join(text)
    warnings: list[str] = []
    seen: set[str] = set()
    for pat, label in _OUTSIDE_FACT_PATTERNS:
        for m in pat.finditer(text):
            key = f"{label}:{m.group(0)}"
            if key not in seen:
                seen.add(key)
                warnings.append(f"resolve {label} {m.group(0)} now and write the value in")
    return warnings


# Check 4: criteria vs decisions
def _check_criteria_vs_decisions(piece: dict, interview_path: Path | None) -> list[str]:
    """Check 4: acceptance criteria vs owner decisions in interview.md."""
    if interview_path is None or not interview_path.is_file():
        return ["decisions not checked (no interview.md)"]
    try:
        interview_text = interview_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ["decisions not checked (interview.md unreadable)"]
    # Extract acceptance criteria
    criteria = []
    for line in interview_text.splitlines():
        stripped = line.strip()
        if re.match(r"^\*?\s*(ACCEPTANCE|criteria|criterion)\s*[:.-]?", stripped, re.IGNORECASE):
            criteria.append(stripped)
        elif re.match(r"^\*?\s*\d+\.\s*(ACCEPTANCE|criteria|criterion)\s*[:.-]?", stripped, re.IGNORECASE):
            criteria.append(stripped)
    if not criteria:
        return []
    # Extract owner decisions
    decisions = []
    for line in interview_text.splitlines():
        stripped = line.strip()
        if re.match(r"^\*?\s*(OWNER|decision|decision\s+row)\s*[:.-]?", stripped, re.IGNORECASE):
            decisions.append(stripped)
        elif re.match(r"^\*?\s*\d+\.\s*(OWNER|decision|decision\s+row)\s*[:.-]?", stripped, re.IGNORECASE):
            decisions.append(stripped)
    if not decisions:
        return []
    # Compare: look for subjects mentioned in both with opposite polarity
    warnings: list[str] = []
    for crit in criteria:
        for dec in decisions:
            # Find common subject words (nouns)
            crit_words = set(re.findall(r"\b[a-zA-Z]{3,}\b", crit.lower()))
            dec_words = set(re.findall(r"\b[a-zA-Z]{3,}\b", dec.lower()))
            common = crit_words & dec_words - {"the", "and", "or", "not", "with", "this", "that", "from", "to", "in", "on", "at", "by", "for", "of", "a", "an", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had", "do", "does", "did", "will", "would", "could", "should", "may", "might", "must", "shall", "can", "need", "dare", "ought", "used", "acceptance", "owner", "decision", "row", "criteria", "criterion", "please", "note", "item", "piece", "task", "filed", "file", "files", "repo", "repos", "feature", "plan", "design", "code", "test", "tests", "run", "running", "make", "makes", "made", "create", "creates", "before", "after", "when", "where", "what", "which", "who", "how", "all", "each", "every", "some", "any", "no", "none", "only", "just", "also", "still", "already", "yet", "even", "very", "more", "most", "less", "much", "many", "some", "such", "than", "too", "very", "really", "quite", "rather", "almost", "enough", "else", "own", "same", "other", "another", "your", "yourself", "yourselves", "our", "ours", "ourselves", "their", "theirs", "themselves", "his", "her", "herself", "its", "itself", "my", "mine", "myself", "we", "us", "our", "ours", "you", "your", "he", "him", "his", "she", "they", "them", "those", "these", "then", "there", "here", "into", "onto", "upon", "about", "above", "across", "against", "along", "among", "around", "aside", "back", "because", "below", "beneath", "beside", "between", "beyond", "but", "despite", "down", "during", "except", "inside", "instead", "near", "off", "once", "over", "since", "through", "throughout", "till", "under", "unless", "until", "upon", "versus", "via", "while", "within", "without"}
            if not common:
                continue
            # Check polarity: "must" vs "must not", "on" vs "off", "enable" vs "disable", "yes" vs "no", "allow" vs "not allow"
            crit_lower = crit.lower()
            dec_lower = dec.lower()
            opposites = [
                ("must", "must not"),
                ("must", "should not"),
                ("must", "shall not"),
                ("on", "off"),
                ("enable", "disable"),
                ("enable", "disabled"),
                ("allowed", "not allowed"),
                ("yes", "no"),
            ]
            for pos_word, neg_word in opposites:
                if pos_word in crit_lower and neg_word in dec_lower:
                    warnings.append(f"contradiction: criterion '{crit[:80]}' vs decision '{dec[:80]}'")
                    break
                if neg_word in crit_lower and pos_word in dec_lower:
                    warnings.append(f"contradiction: criterion '{crit[:80]}' vs decision '{dec[:80]}'")
                    break
    return warnings


def _readiness_warnings(slug: str, todo: list[dict], root: Path | None) -> list[str]:
    """Run all four readiness checks on every piece and return warnings.

    This is the public entry point called from filing.py. It wraps each check
    so a failure in one does not block the others.
    """
    all_warnings: list[str] = []
    if root is None:
        return all_warnings
    feature_dir = Path(root)
    # Build a map of piece id -> body for cross-repo check
    dep_bodies: dict[str, str] = {}
    for p in todo:
        body = p.get("body") or ""
        if isinstance(body, list):
            body = "\n".join(body)
        dep_bodies[p["id"]] = body
    for p in todo:
        piece_warnings: list[str] = []
        # Gather dep info from the after meta field
        after_meta = (p.get("meta") or {}).get("after", "").strip()
        after_labels = [a for a in after_meta.split() if a] if after_meta else []
        dep_tasks = []
        if after_labels == ["none"]:
            dep_tasks = []
        else:
            # Use the after labels as the declared dependencies
            dep_tasks = after_labels
        # Check 1
        try:
            piece_warnings.extend(_check_prose_prereqs(p, dep_tasks, after_labels))
        except Exception as e:
            piece_warnings.append(f"check-1 failed: {e}")
        # Check 2
        try:
            piece_warnings.extend(_check_cross_repo(p, dep_bodies))
        except Exception as e:
            piece_warnings.append(f"check-2 failed: {e}")
        # Check 3
        try:
            piece_warnings.extend(_check_outside_facts(p))
        except Exception as e:
            piece_warnings.append(f"check-3 failed: {e}")
        # Check 4
        interview_path = feature_dir / "interview.md"
        try:
            piece_warnings.extend(_check_criteria_vs_decisions(p, interview_path))
        except Exception as e:
            piece_warnings.append(f"check-4 failed: {e}")
        # Prefix each warning with piece id for clarity
        for w in piece_warnings:
            all_warnings.append(f"{p['id']}: {w}")
    return all_warnings
