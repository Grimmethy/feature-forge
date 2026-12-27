"""Checklist diffs: apply a proposed change to a feature's checklist.md safely. Standard library only.

A proposal is {"ops": [...]} with operations:
  {"op": "add",    "title": ..., "body": ..., "deps": ["FF-2"], "premium": false, "pieces": ["title" | {"title", "body"}, ...]}
  {"op": "change", "id": "FF-3", "title": ..., "body": ..., "deps": [...], "pieces": [...]}   (only the keys given change; pieces are appended)
  {"op": "split",  "id": "FF-3", "into": [{"title": ..., "body": ..., "deps": [...]}, ...]}
  {"op": "remove", "id": "FF-3"}
  {"op": "remove", "id": "FF-3", "piece": "3c"}                      (drops ONE piece; a piece carrying a task:, filed: or merged: tag is refused)
  {"op": "supersede", "id": "FF-3", "piece": "3c", "reason": "..."}   (ticks ONE untagged piece as done by hand: 'manual: true superseded: <reason>')
When a piece op leaves the item with pieces that are all ticked, the item is ticked too ('manual: true').

Filed items are locked: they can be changed (the item then carries 'changed: <date>' so the page can say "changed since
filing"; its task id and filing stamp are never touched) but never split or removed. preview() says what each op would do;
apply() writes the file only when every selected op is valid (all or nothing) and keeps a history copy through the store.
A line is '- [ ] FF-3 Title <!-- key: value ... -->' optionally followed by indented body lines.
Pieces: an indented body line of the form '- [x] 3a Title <!-- merged: abc1234 -->' is a SUB-PIECE of the item (shown under it in the
page with its own tick and merge commit). Pieces are ordinary body lines, so the editor, the diff ops and byte-stable rendering keep working.
"""
from __future__ import annotations

import calendar
import re
import time
from pathlib import Path

from . import store
from . import piece_repo
from . import proposal_titles
from . import proposal_resolve
from . import failure_states, proposal_labels
from .checklist_pieces import join_item_body, split_item_body, next_piece_label, _increment_label

META_ORDER = ("task", "premium", "cloud", "milestone", "deps", "after", "filed", "carried", "manual", "merged", "changed", "pipeline")
TITLE_CAP = 120
BODY_CAP = 6000
OPS = ("add", "change", "split", "remove", "supersede")
REASON_CAP = 120
SUPERSEDED_FF_RE = re.compile(r"FF-\d+")


def _superseded_by(meta: dict) -> str | None:
    """'FF-3' when the item's superseded: value is exactly an FF id; None for a free-text reason or no marker."""
    value = str(meta.get("superseded", "")).strip()
    return value if SUPERSEDED_FF_RE.fullmatch(value) else None


class ChecklistError(RuntimeError):
    pass


class FailureStatesQuestion(ChecklistError):
    """An item the op creates has no valid 'Failure states:' line; the message is the question for the grill."""


# ---- parsing and rendering ---------------------------------------------------------------------------------------

def parse(text: str) -> list[dict]:
    """Entries in file order: {'kind': 'raw', 'line': ...} or {'kind': 'item', 'raw', 'ticked', 'id', 'title', 'meta', 'body', 'dirty'}."""
    entries: list[dict] = []
    lines = text.split("\n")
    for n, line in enumerate(lines):
        m = store.ITEM_RE.match(line.rstrip())
        if m:
            meta = store._parse_meta(m.group(4))
            entries.append({"kind": "item", "raw": line, "ticked": m.group(1) != " ", "id": m.group(2),
                            "title": m.group(3).strip(), "meta": meta, "body": [], "dirty": False,
                            "supersededBy": _superseded_by(meta)})
        elif entries and entries[-1]["kind"] == "item" and line.startswith("  ") and line.strip():
            entries[-1]["body"].append(line[2:])
        elif entries and entries[-1]["kind"] == "item" and not line.strip() and _indented_line_follows(lines, n):
            entries[-1]["body"].append("")      # a blank line inside an item: a paragraph break, the body goes on after it (HUB0134)
        else:
            entries.append({"kind": "raw", "line": line})
    return entries


def _indented_line_follows(lines: list[str], n: int) -> bool:
    """True when the next non-blank line after lines[n] is indented body text, so a blank line between them is inside the body."""
    for nxt in lines[n + 1:]:
        if nxt.strip():
            return nxt.startswith("  ")      # an item line starts at column 0, so an indented line is body text
    return False


def _meta_text(meta: dict) -> str:
    keys = [k for k in META_ORDER if k in meta] + sorted(k for k in meta if k not in META_ORDER)
    return " ".join(f"{k}: {meta[k]}".rstrip() if meta[k] != "" else f"{k}:" for k in keys)


def render(entries: list[dict]) -> str:
    out: list[str] = []
    for e in entries:
        if e["kind"] == "raw":
            out.append(e["line"])
            continue
        if e["dirty"] or e["raw"] is None:
            box = "x" if e["ticked"] else " "
            tail = f" <!-- {_meta_text(e['meta'])} -->" if e["meta"] else ""
            out.append(f"- [{box}] {e['id']} {e['title']}{tail}")
        else:
            out.append(e["raw"].rstrip("\n"))
        out.extend(("  " + b) if b else "" for b in e["body"])    # a blank body line is written empty, never as trailing spaces
    return "\n".join(out)


def items(entries: list[dict]) -> list[dict]:
    return [e for e in entries if e["kind"] == "item"]


def is_locked(item: dict) -> bool:
    return bool(item["meta"].get("task") or item["meta"].get("filed"))


HELD_RE = re.compile(r"^\s*milestone\s+\d+\s*:\s*(?:later|out)\b", re.I)
MILESTONE_LINE_RE = re.compile(r"^\s*milestone\s+(\d+)\s*:\s*(in|later|out)\b", re.I)
MILESTONE_META_RE = re.compile(r"^(\d+)\s*:\s*(in|later|out)$", re.I)
MILESTONE_STATES = ("in", "later", "out")


def milestone(item: dict) -> dict | None:
    """The item's milestone as {'n': int, 'state': 'in'|'later'|'out', 'source': 'meta'|'body'}, or None when it has none.
    The first-class field is the item's 'milestone: <n>:<state>' comment key; an item without it still reads its first
    'Milestone <n>: in|later|out' body line, so every entry written before the field existed keeps working."""
    m = MILESTONE_META_RE.match(str(item["meta"].get("milestone", "")).strip())
    if m:
        return {"n": int(m.group(1)), "state": m.group(2).lower(), "source": "meta"}
    for line in plain_body(item):
        m = MILESTONE_LINE_RE.match(line)
        if m:
            return {"n": int(m.group(1)), "state": m.group(2).lower(), "source": "body"}
    return None


def milestone_value(value) -> str:
    """'2:later' (also '2 later', {'n': 2, 'state': 'later'}) -> the canonical '2:later'; '' or None clears the field (returns ''). Anything else is refused."""
    if value is None or value == "":
        return ""
    if isinstance(value, dict):
        value = f"{value.get('n')}:{value.get('state')}"
    m = re.match(r"^(\d+)\s*:?\s*(in|later|out)$", str(value).strip(), re.I)
    if not m:
        raise ChecklistError("milestone must be '<n>:in', '<n>:later' or '<n>:out' (for example '2:later')")
    return f"{int(m.group(1))}:{m.group(2).lower()}"


def _set_milestone(item: dict, value) -> None:
    text = milestone_value(value)
    if text:
        item["meta"]["milestone"] = text
    else:
        item["meta"].pop("milestone", None)
    item["dirty"] = True


def is_held(item: dict) -> bool:
    """True when the item is documented now but not wanted yet (principle P-23): its 'milestone' field says later or out, or, with no field,
    its own body has a 'Milestone <n>: later' or 'Milestone <n>: out' line. Auto-filing (file_next.next_unit) skips it, and so do the items
    that depend on it, because a dependency is waited for until it is filed."""
    if MILESTONE_META_RE.match(str(item["meta"].get("milestone", "")).strip()):
        return milestone(item)["state"] != "in"
    return any(HELD_RE.match(line) for line in plain_body(item))


def held_line(item: dict) -> str:
    """The text that says why the item is held: 'Milestone <n>: later|out' from the field, else the first such line of the body ('' when not held)."""
    if not is_held(item):
        return ""
    ms = milestone(item)
    if ms and ms["source"] == "meta":
        return f"Milestone {ms['n']}: {ms['state']}"
    return next((line.strip() for line in plain_body(item) if HELD_RE.match(line)), "")


def release_item(slug: str, item_id: str, root: Path | None = None) -> dict:
    """Release a held item: the field becomes '<n>:in' and every 'Milestone <n>: later|out' line in its body becomes 'Milestone <n>: in', so auto-filing may take it.
    Refused: an item that is not held, and one that is already filed (its task exists; the body no longer decides). Returns {id, lines}."""
    entries, it = _find_item(slug, item_id, root)
    if is_locked(it):
        raise ChecklistError(f"{item_id} is already filed, so there is nothing to release")
    if not is_held(it):
        raise ChecklistError(f"{item_id} is not held (no 'milestone' field and no 'Milestone <n>: later' or 'Milestone <n>: out' line)")
    changed = []
    ms = milestone(it)
    if ms["source"] == "meta":
        it["meta"]["milestone"] = f"{ms['n']}:in"
        changed.append(f"Milestone {ms['n']}: in")
    for n, line in enumerate(it["body"]):
        if HELD_RE.match(line):
            it["body"][n] = re.sub(r"(?i)^(\s*milestone\s+\d+\s*:\s*)(later|out)\b", r"\g<1>in", line)
            changed.append(it["body"][n].strip())
    it["dirty"] = True
    store.write_file(slug, "checklist.md", render(entries), root)
    return {"id": item_id, "lines": changed}


def _deps(item: dict) -> list[str]:
    return [d for d in re.split(r"[,\s]+", item["meta"].get("deps", "")) if d]


PIECE_RE = re.compile(r"^- \[( |x|X)\] (.+?)\s*(?:<!--(.*?)-->)?\s*$")


PIECE_LABEL_RE = re.compile(r"^(\d+[a-z]*\d*)\s+(.+)$")        # a leading label like 4, 4a or 3b1 is the piece's id


def pieces(item: dict) -> list[dict]:
    """The sub-pieces of an item: [{'ticked', 'id', 'title', 'meta', 'body', 'repo'}] from its '- [x] 4a title <!-- key: value -->' body lines, in order.
    Lines under a piece that are indented two more spaces are that piece's own text ('body'), the task text a worker will see.
    Each piece carries a 'repo' key parsed from a 'Repo: <name>' line in its title+body; pieces without one inherit the parent feature's repo (set by the caller)."""
    out = []
    for line in item["body"]:
        m = PIECE_RE.match(line)
        if m:
            label = PIECE_LABEL_RE.match(m.group(2).strip())
            piece = {"ticked": m.group(1) != " ", "id": label.group(1) if label else "",
                     "title": label.group(2) if label else m.group(2).strip(), "meta": store._parse_meta(m.group(3)), "body": ""}
            out.append(piece)
        elif out and line.startswith("  "):
            out[-1]["body"] = (out[-1]["body"] + "\n" + line[2:]).strip("\n")
        elif out and line.startswith("Repo:"):
            # Repo: line at the same indentation as the piece header — include in body for parsing
            out[-1]["body"] = (out[-1]["body"] + "\n" + line).strip("\n")
    # Second pass: parse Repo: line from each piece's title+body
    for piece in out:
        piece_text = f"{piece['title']}\n{piece['body']}"
        piece["repo"] = piece_repo.parse_piece_repo(piece_text)
    return out


def plain_body(item: dict) -> list[str]:
    """The item's body lines that are not sub-pieces or a piece's own text."""
    out, in_piece = [], False
    for line in item["body"]:
        if PIECE_RE.match(line):
            in_piece = True
        elif in_piece and line.startswith("  "):
            continue
        else:
            in_piece = False
            out.append(line)
    return out


def update_piece(item: dict, piece_id: str, meta: dict | None = None, ticked: bool | None = None, drop: tuple = ()) -> bool:
    """Rewrite one piece line of an item in place: merge `meta` into its comment, remove the `drop` keys and/or set its tick. Returns False when there is no such piece."""
    for n, line in enumerate(item["body"]):
        m = PIECE_RE.match(line)
        if not m:
            continue
        label = PIECE_LABEL_RE.match(m.group(2).strip())
        if not label or label.group(1) != piece_id:
            continue
        merged = store._parse_meta(m.group(3))
        merged.update(meta or {})
        for k in drop:
            merged.pop(k, None)
        box = "x" if (m.group(1) != " " if ticked is None else ticked) else " "
        item["body"][n] = f"- [{box}] {piece_id} {label.group(2)}" + (f" <!-- {_meta_text(merged)} -->" if merged else "")
        return True
    return False


# A filed task carried by hand is out of every queue folder for a while. Without this mark the manager reads that as lost and files it a second time.
# The mark expires so a forgotten one can never freeze an item (the same 24 hours as the hub carry hold in agent-manager-hub-tasks).
CARRY_HOURS = 24


def is_carried(meta: dict, now: float | None = None) -> bool:
    """True while the 'carried' stamp of an item or piece line is under CARRY_HOURS old. An unreadable stamp is not a mark."""
    try:
        since = calendar.timegm(time.strptime(str((meta or {}).get("carried") or ""), "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return False
    return (time.time() if now is None else now) - since < CARRY_HOURS * 3600


def set_carried(slug: str, item_id: str, value: bool, root: Path | None = None, piece: str | None = None, now: str | None = None) -> dict:
    """Mark (or unmark) a filed, open item or piece as carried by hand. Marking refuses an unfiled or ticked one: there is no task to carry."""
    entries, it = _find_item(slug, item_id, root)
    piece_id = str(piece or "").strip()
    target = _piece_of(it, piece_id) if piece_id else it
    key = item_id + ("/" + piece_id if piece_id else "")
    if value and target["ticked"]:
        raise ChecklistError(f"{key} is already done")
    if value and not target["meta"].get("task"):
        raise ChecklistError(f"{key} has no filed task to carry")
    stamp = now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if piece_id:
        update_piece(it, piece_id, {"carried": stamp} if value else None, drop=() if value else ("carried",))
    else:
        if value:
            it["meta"]["carried"] = stamp
        else:
            it["meta"].pop("carried", None)
        it["dirty"] = True
    store.write_file(slug, "checklist.md", render(entries), root)
    return dict((_piece_of(it, piece_id) if piece_id else it)["meta"])


PIECE_BODY_CAP = 2000
PIECE_LETTERS = "abcdefghijklmnopqrstuvwxyz"


def _piece_lines(item_id: str, specs, taken: set[str]) -> list[str]:
    """Body lines for new pieces labelled <item number><letter> (4a, 4b...), skipping labels already taken; each spec is a title or {title, body}."""
    if not isinstance(specs, list) or not specs:
        raise ChecklistError("pieces must be a non-empty list")
    num = item_id.split("-")[1]
    lines: list[str] = []
    free = (f"{num}{c}" for c in PIECE_LETTERS if f"{num}{c}" not in taken)
    for spec in specs:
        title, body = (spec, "") if isinstance(spec, str) else (spec.get("title"), spec.get("body", "")) if isinstance(spec, dict) else (None, "")
        label = next(free, None)
        if label is None:
            raise ChecklistError("an item can have at most 26 pieces")
        text = str(body or "").strip("\n")
        if len(text) > PIECE_BODY_CAP or "-->" in text or "<!--" in text:
            raise ChecklistError(f"a piece's text must be at most {PIECE_BODY_CAP} characters without comment marks")
        lines.append(f"- [ ] {label} {_clean_title(title)}")
        if text.strip():
            lines.extend("  " + b for b in text.split("\n") if b.strip())
    return lines


def next_id(entries: list[dict]) -> str:
    nums = [int(i["id"].split("-")[1]) for i in items(entries)]
    return f"FF-{max(nums, default=0) + 1}"


def next_free_id(items: list[dict]) -> str:
    """'FF-(max+1)' over the FF-<n> ids in items; 'FF-1' when there are none. Id-less lines are not items, so they are ignored."""
    nums = []
    for i in items:
        m = re.fullmatch(r"FF-(\d+)", str(i.get("id") or ""))
        if m:
            nums.append(int(m.group(1)))
    return f"FF-{max(nums, default=0) + 1}"


IDLESS_RE = re.compile(r"^- \[( |x|X)\] (\S.*)$")          # a top-level checkbox line with no FF-n id


def _idless_match(line: str):
    line = line.rstrip("\r")
    if store.ITEM_RE.match(line.rstrip()):
        return None
    return IDLESS_RE.match(line)


def has_idless(entries: list[dict]) -> bool:
    """True when the checklist has item lines ('- [ ] text') that carry no FF id."""
    return any(e["kind"] == "raw" and _idless_match(e["line"]) for e in entries)


def number_items(text: str) -> tuple[str, list[str]]:
    """Give every id-less item line the next FF id (after the highest existing one), in file order.
    Returns (new text, assigned ids). Existing ids and every other line stay byte-identical; a second run assigns nothing."""
    lines = text.split("\n")
    nums = [int(m.group(2).split("-")[1]) for m in (store.ITEM_RE.match(l.rstrip()) for l in lines) if m]
    n = max(nums, default=0)
    assigned: list[str] = []
    for k, line in enumerate(lines):
        m = _idless_match(line)
        if m:
            n += 1
            assigned.append(f"FF-{n}")
            lines[k] = f"- [{m.group(1)}] FF-{n} {m.group(2)}"
    return "\n".join(lines), assigned


def number_checklist(slug: str, root: Path | None = None) -> dict:
    """Number the id-less lines of a feature's checklist.md. Writes (and keeps a history copy through the store) only when something changed."""
    text = store.read_file(slug, "checklist.md", root)
    new_text, assigned = number_items(text)
    if assigned:
        store.write_file(slug, "checklist.md", new_text, root)
    return {"assigned": assigned, "items": len(store.parse_checklist_text(new_text))}


def add_item(slug: str, title, body, premium=None, deps=None, root: Path | None = None, milestone=None) -> str:
    """Append a new item to a feature's checklist.md and return its id. The write goes through store.write_file, which keeps the history copy."""
    if title is None or not str(title).strip():
        raise ValueError("title must not be blank")
    try:
        text = store.read_file(slug, "checklist.md", root)
    except store.StoreError as e:
        raise ValueError(f"feature '{slug}' not found: {e}") from e
    entries = parse(text)
    new_id = next_free_id(items(entries))
    try:
        item = _new_item(entries, {"title": title, "body": body, "premium": premium, "deps": deps, "milestone": milestone})
    except ChecklistError as e:
        raise ValueError(str(e)) from e
    item["id"] = new_id
    entries.append(item)
    store.write_file(slug, "checklist.md", render(entries), root)
    return new_id


# ---- checks ------------------------------------------------------------------------------------------------------

def _clean_title(title) -> str:
    normalised, reason = proposal_titles.normalise_title(title)
    if reason:
        raise ChecklistError(reason)
    return normalised


def _clean_body(body) -> list[str]:
    text = proposal_labels.normalise(str(body or "").strip("\n"))
    if len(text) > BODY_CAP or "-->" in text or "<!--" in text:
        raise ChecklistError(f"body must be at most {BODY_CAP} characters without comment marks")
    return text.split("\n") if text.strip() else []


def _clean_deps(deps, known: set[str], self_id: str | None = None) -> list[str]:
    out = []
    for d in deps or []:
        d = str(d).strip()
        if not re.fullmatch(r"FF-\d+", d):
            raise ChecklistError(f"bad dependency {d!r}")
        if d == self_id:
            raise ChecklistError("an item cannot depend on itself")
        if d not in known:
            raise ChecklistError(f"dependency {d} does not exist")
        if d not in out:
            out.append(d)
    return out


def _acyclic(entries: list[dict]) -> bool:
    graph = {i["id"]: _deps(i) for i in items(entries)}
    state: dict[str, int] = {}

    def visit(n: str) -> bool:
        if state.get(n) == 1:
            return False
        if state.get(n) == 2:
            return True
        state[n] = 1
        ok = all(visit(d) for d in graph.get(n, []) if d in graph)
        state[n] = 2
        return ok
    return all(visit(n) for n in graph)


def _set_deps(item: dict, deps: list[str]) -> None:
    item["meta"]["deps"] = ",".join(deps)
    item["dirty"] = True


def _new_item(entries: list[dict], spec: dict, inherit: dict | None = None) -> dict:
    known = {i["id"] for i in items(entries)}
    new_id = next_id(entries)
    meta: dict = {}
    for flag in ("premium", "cloud"):
        v = spec.get(flag, (inherit or {}).get(flag))
        if v is not None and str(v).lower() in ("true", "false"):
            meta[flag] = str(v).lower() if not isinstance(v, bool) else ("true" if v else "false")
    ms = milestone_value(spec.get("milestone", (inherit or {}).get("milestone")))
    if ms:
        meta["milestone"] = ms
    item = {"kind": "item", "raw": None, "ticked": False, "id": new_id, "title": _clean_title(spec.get("title")),
            "meta": meta, "body": _clean_body(spec.get("body")), "dirty": True}
    _set_deps(item, _clean_deps(spec.get("deps"), known, new_id))
    if spec.get("pieces") is not None:
        item["body"] = item["body"] + _piece_lines(new_id, spec["pieces"], set())
    return item


# ---- operations --------------------------------------------------------------------------------------------------

def _find(entries: list[dict], item_id) -> dict:
    for i in items(entries):
        if i["id"] == item_id:
            return i
    raise ChecklistError(f"no such item {item_id}")


def _do_add(entries, op):
    if "id" in op:
        raise ChecklistError("add ops must not carry an id; FF assigns the next id")
    if "pieces" in op and op["pieces"]:
        raise ChecklistError("add ops must not carry pieces; create the item with an add op, then send a change op for it with pieces")
    if "piece" in op:
        raise ChecklistError("add ops must not carry a 'piece' key; use 'pieces' (a list)")
    # Strip empty pieces list so _new_item/_piece_lines doesn't reject it.
    if "pieces" in op and not op["pieces"]:
        op = {k: v for k, v in op.items() if k != "pieces"}
    entries.append(_new_item(entries, op))
    ms = entries[-1]["meta"].get("milestone")
    return f"add {entries[-1]['id']}: {entries[-1]['title']}" + (f" (milestone {ms})" if ms else "")


def _do_change(entries, op):
    from .checklist_guard import assert_tagged_pieces_kept  # lazy import to avoid cycle with checklist.py
    it = _find(entries, op.get("id"))
    known = {i["id"] for i in items(entries)}
    # Snapshot existing piece blocks (before any mutation) so the drop guard can compare.
    before_blocks = split_item_body("\n".join(it["body"]))[1]
    if "title" in op:
        it["title"] = _clean_title(op["title"])
    if "body" in op:
        stored = "".join(line + "\n" for line in it["body"])            # body lines -> text for the piece helpers
        _lead, blocks = split_item_body(stored)                          # pieces stay as raw blocks, untouched
        new_lead = "".join(line + "\n" for line in _clean_body(op["body"]))  # _clean_body applies to the new lead only
        new_text = join_item_body(new_lead, blocks)
        it["body"] = new_text.split("\n")[:-1] if new_text else []
    if "deps" in op:
        _set_deps(it, _clean_deps(op["deps"], known, it["id"]))
    if "milestone" in op:
        _set_milestone(it, op["milestone"])
    if op.get("pieces") is not None:                       # new pieces are appended; existing ones (ticked or filed) are never touched
        if not isinstance(op["pieces"], list):
            raise ChecklistError("pieces must be a list of titles or {title, body} objects")
        for spec in op["pieces"]:
            title = spec if isinstance(spec, str) else spec.get("title") if isinstance(spec, dict) else None
            if not isinstance(title, str):
                raise ChecklistError("each piece needs a title: a text, or an object with a text title")
        _lead, existing_blocks = split_item_body("\n".join(it["body"]))
        if existing_blocks:
            try:
                start_label = next_piece_label(existing_blocks)
            except ValueError:
                raise ChecklistError(f"an item can have at most 26 pieces ({it['id']} has used the last label)")
        else:
            num = it["id"].split("-")[1]
            start_label = f"{num}a"
        new_lines: list[str] = []
        label = start_label
        for n, spec in enumerate(op["pieces"]):
            if n:                                          # the label moves on only when another piece needs it, so 26 pieces fit (a..z)
                try:
                    label = _increment_label(label)
                except ValueError:
                    raise ChecklistError(f"an item can have at most 26 pieces ({it['id']}: cannot extend piece label beyond 'z')")
            title, body = (spec, "") if isinstance(spec, str) else (spec.get("title"), spec.get("body", "")) if isinstance(spec, dict) else (None, "")
            text = str(body or "").strip("\n")
            if len(text) > PIECE_BODY_CAP or "-->" in text or "<!--" in text:
                raise ChecklistError(f"a piece's text must be at most {PIECE_BODY_CAP} characters without comment marks")
            new_lines.append(f"- [ ] {label} {_clean_title(title)}")
            if text.strip():
                new_lines.extend("  " + b for b in text.split("\n") if b.strip())
        it["body"] = it["body"] + new_lines
    # Drop guard: tagged pieces (task:/filed:/merged:) must survive byte-identical.
    # Ignore the pipeline: stamp so stamping a piece doesn't trigger a false 'altered' error.
    _strip_pipeline = re.compile(r"\s*pipeline:\s*\S+")
    norm_before = [re.sub(_strip_pipeline, "", b).rstrip() for b in before_blocks]
    after_blocks = split_item_body("\n".join(it["body"]))[1]
    norm_after = [re.sub(_strip_pipeline, "", a).rstrip() for a in after_blocks]
    assert_tagged_pieces_kept(it["id"], norm_before, norm_after)
    if is_locked(it):
        it["meta"]["changed"] = time.strftime("%Y-%m-%d")
    it["dirty"] = True
    said = ("; milestone cleared" if not it["meta"].get("milestone") else f"; milestone {it['meta']['milestone']}") if "milestone" in op else ""
    return f"change {it['id']}" + (" (filed: marked changed since filing)" if is_locked(it) else "") + said


def _clean_reason(reason) -> str:
    text = " ".join(str(reason or "").split())
    if not text:
        raise ChecklistError("a supersede needs a reason")
    if len(text) > REASON_CAP or "<!--" in text or "-->" in text or any(tok.endswith(":") for tok in text.split()):
        raise ChecklistError(f"the reason must be at most {REASON_CAP} characters, with no comment marks and no word ending in a colon")
    return text


def _piece_op(it, op, supersede: bool) -> str:
    """Drop or supersede ONE piece of an item. The tagged-piece guard runs on the blocks before and after, so a piece with a task:, filed: or merged: tag is refused."""
    from .checklist_guard import assert_tagged_pieces_kept  # lazy import to avoid cycle with checklist.py
    piece_id = str(op.get("piece") or "").strip()
    as_text = lambda: "".join(line + "\n" for line in it["body"])
    lead, before = split_item_body(as_text())
    if piece_id not in [p["id"] for p in pieces(it)]:
        raise ChecklistError(f"item {it['id']} has no piece {piece_id!r}")
    if supersede:
        if next(p for p in pieces(it) if p["id"] == piece_id)["ticked"]:
            raise ChecklistError(f"piece {piece_id} is already ticked")
        update_piece(it, piece_id, {"manual": "true", "superseded": _clean_reason(op.get("reason"))}, ticked=True)
        after = split_item_body(as_text())[1]
    else:
        after = [b for b in before if next((p["id"] for p in pieces({"body": b.rstrip("\n").split("\n")})), None) != piece_id]
        new_text = join_item_body(lead, after)
        it["body"] = new_text.split("\n")[:-1] if new_text else []
    assert_tagged_pieces_kept(it["id"], before, after)
    rest = pieces(it)
    step = bool(rest) and all(p["ticked"] for p in rest) and not it["ticked"]
    if step:
        it["ticked"] = True
        it["meta"]["manual"] = "true"
    if is_locked(it):
        it["meta"]["changed"] = time.strftime("%Y-%m-%d")
    it["dirty"] = True
    return f"{'supersede' if supersede else 'drop'} piece {piece_id} of {it['id']}" + (f" ({it['id']} ticked: every piece is done)" if step else "")


def _do_supersede(entries, op):
    return _piece_op(_find(entries, op.get("id")), op, True)


def _do_remove(entries, op):
    it = _find(entries, op.get("id"))
    if op.get("piece") is not None:
        return _piece_op(it, op, False)
    if is_locked(it):
        raise ChecklistError(f"{it['id']} is filed and cannot be removed")
    for other in items(entries):
        if it["id"] in _deps(other):
            _set_deps(other, [d for d in _deps(other) if d != it["id"]] + [d for d in _deps(it) if d not in _deps(other)])
    entries.remove(it)
    return f"remove {it['id']}"


def _do_split(entries, op):
    it = _find(entries, op.get("id"))
    parts = op.get("into")
    if is_locked(it):
        raise ChecklistError(f"{it['id']} is filed and cannot be split")
    if not isinstance(parts, list) or len(parts) < 2:
        raise ChecklistError("a split needs at least two parts")
    at = entries.index(it)
    created: list[dict] = []
    for n, spec in enumerate(parts):      # the old item stays in place until the children exist, so its id is never reused
        spec = dict(spec)
        if "deps" not in spec:
            spec["deps"] = _deps(it) if n == 0 else [created[-1]["id"]]
        if it["id"] in [str(d) for d in spec["deps"]]:
            raise ChecklistError("a part of a split cannot depend on the item being split")
        child = _new_item(entries, spec, inherit=it["meta"])
        entries.insert(at + n, child)
        created.append(child)
    entries.remove(it)
    last = created[-1]["id"]
    for other in items(entries):
        if it["id"] in _deps(other):
            _set_deps(other, [last if d == it["id"] else d for d in _deps(other)])
    return f"split {it['id']} into " + ", ".join(c["id"] for c in created)


# The op keys each handler actually reads (plus 'op' itself). Any other key is reported as ignored, never rejected.
ALLOWED_KEYS = {
    "add": {"title", "body", "deps", "premium", "cloud", "milestone", "pieces", "id", "piece"},
    "change": {"id", "title", "body", "deps", "milestone", "pieces"},
    "remove": {"id", "piece"},
    "split": {"id", "into"},
    "supersede": {"id", "piece", "reason"},
}

DISPATCH = {"add": _do_add, "change": _do_change, "remove": _do_remove, "split": _do_split, "supersede": _do_supersede}


def _run(entries: list[dict], ops: list, only: set[int] | None):
    """Apply the selected ops in order to entries; return one result per op (ok/summary or refusal)."""
    results = []
    for n, op in enumerate(ops):
        if only is not None and n not in only:
            results.append({"index": n, "ok": None, "summary": "not selected"})
            continue
        trial = _copy(entries)
        try:
            if not isinstance(op, dict) or op.get("op") not in OPS:
                raise ChecklistError(f"unknown op {op.get('op') if isinstance(op, dict) else op!r}")
            unknown = [k for k in op if k != "op" and k not in ALLOWED_KEYS[op["op"]]]
            summary = DISPATCH[op["op"]](trial, op)
            if op["op"] in NEW_ITEM_OPS:
                _require_failure_states(entries, trial)
            if not _acyclic(trial):
                raise ChecklistError("that would make the dependencies circular")
            if unknown:
                summary += "; ignored unknown key(s): " + ", ".join(unknown)
        except ChecklistError as e:
            res = {"index": n, "ok": False, "summary": str(e)}
            if isinstance(e, FailureStatesQuestion):
                res["question"] = str(e)
            if str(e).startswith("no such item") and has_idless(entries):
                res["summary"] = f"{e}: items have no ids: Number them"
                res["needsNumbering"] = True
            results.append(res)
            continue
        entries[:] = trial
        results.append({"index": n, "ok": True, "summary": summary})
        warning = _order_warning(op)
        if warning:
            results[-1]["warning"] = warning
    _warn_when_no_add_has_deps(ops, results)
    return results


_AFTER_RE = re.compile(r"\bafter\s+(FF-\d+)\b", re.I)


def _order_warning(op) -> str:
    """An add op whose own text says it comes 'after FF-n' but that carries no deps would be filed in parallel with FF-n (2026-12-06: the grill
    often returned deps [] although the answers said to chain the steps). A warning for the review screen, never a refusal."""
    if op.get("op") != "add" or op.get("deps"):
        return ""
    m = _AFTER_RE.search(f"{op.get('title') or ''}\n{op.get('body') or ''}")
    return f"its text says it comes after {m.group(1).upper()} but it has no deps, so it would be filed in parallel: ask the grill to chain it" if m else ""


def _warn_when_no_add_has_deps(ops, results) -> None:
    """Two or more added items and not one of them has a dep: say so on the last one, because steps that are meant to run in order need deps."""
    adds = [n for n, op in enumerate(ops) if isinstance(op, dict) and op.get("op") == "add" and n < len(results) and results[n].get("ok")]
    if len(adds) >= 2 and not any(ops[n].get("deps") for n in adds) and "warning" not in results[adds[-1]]:
        results[adds[-1]]["warning"] = f"all {len(adds)} added items have empty deps: if they are meant to be built in order, ask the grill to chain them"


NEW_ITEM_OPS = ("add", "split")


def _require_failure_states(before: list[dict], after: list[dict]) -> None:
    """P-4 at design time: an item an op creates must carry a valid 'Failure states:' line (failure_states.py), else the op is
    refused with the grill question that asks for it. Existing items and 'change' ops are not checked."""
    known = {i["id"] for i in items(before)}
    for it in items(after):
        if it["id"] not in known:
            ask = failure_states.question(it["title"], plain_body(it))
            if ask:
                raise FailureStatesQuestion(ask)


def _copy(entries: list[dict]) -> list[dict]:
    return [dict(e, meta=dict(e["meta"]), body=list(e["body"])) if e["kind"] == "item" else dict(e) for e in entries]


def preview(slug: str, proposal: dict, root: Path | None = None) -> list[dict]:
    ops = proposal.get("ops") if isinstance(proposal, dict) else None
    if not isinstance(ops, list) or not ops:
        raise ChecklistError("the proposal has no ops")
    entries = parse(store.read_file(slug, "checklist.md", root))
    # Resolve deps in order: validates forward references and maps FF-n prefixes to assigned ids.
    items_list = items(entries)
    resolution = proposal_resolve.resolve_proposal(proposal, items_list)
    proposal = proposal_resolve.remap_deps(proposal, resolution)
    return _run(entries, proposal["ops"], None)


def apply(slug: str, proposal: dict, only: list[int] | None = None, root: Path | None = None) -> dict:
    ops = proposal.get("ops") if isinstance(proposal, dict) else None
    if not isinstance(ops, list) or not ops:
        raise ChecklistError("the proposal has no ops")
    selected = set(only) if only is not None else None
    entries = parse(store.read_file(slug, "checklist.md", root))
    # Resolve deps in order: validates forward references and maps FF-n prefixes to assigned ids.
    items_list = items(entries)
    resolution = proposal_resolve.resolve_proposal(proposal, items_list)
    proposal = proposal_resolve.remap_deps(proposal, resolution)
    results = _run(entries, proposal["ops"], selected)
    bad = [r for r in results if r["ok"] is False]
    if bad:
        raise ChecklistError("; ".join(f"op {r['index']}: {r['summary']}" for r in bad))
    if not any(r["ok"] for r in results):
        raise ChecklistError("nothing selected")
    store.write_file(slug, "checklist.md", render(entries), root)
    return {"results": results, "items": len(items(entries))}


# ---- mark done by hand (2026-12-01) -------------------------------------------------------------------------------
# For the items the check-off rule cannot decide (server/core/status.py: a replacement nobody recorded, lost work that was in fact done). It uses the
# tags a hand tick already has ('manual: true superseded: <reason>', see the supersede op above) plus 'marked: <time>', which is what makes the tick
# UNDOABLE here and tells it apart from every other tick; an optional 'done-by: <task id or commit>' says what did the work.

_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{3,199}$")
MARK_KEYS = ("manual", "superseded", "marked", "done-by")


def _find_item(slug: str, item_id: str, root: Path | None):
    entries = parse(store.read_file(slug, "checklist.md", root))
    for it in items(entries):
        if it["id"] == item_id:
            return entries, it
    raise ChecklistError(f"no such item {item_id}")


def _piece_of(it: dict, piece_id: str) -> dict:
    for p in pieces(it):
        if p["id"] == piece_id:
            return p
    raise ChecklistError(f"item {it['id']} has no piece {piece_id!r}")


def mark_done(slug: str, item_id: str, reason, ref=None, root: Path | None = None, now: str | None = None, piece: str | None = None) -> dict:
    """Tick an open item, or ONE open sub-piece of it (`piece`, e.g. '1b'), by hand with a reason (required) and, optionally, the task id or commit
    that did the work. Returns the new tags of what was ticked. A piece keeps its own task tag. When the piece was the item's last open one, the item
    is ticked too, tagged 'stepped-by: <piece>' so undoing that piece opens the item again.
    Refused: something already ticked, an empty or unusable reason (the same rules as a supersede), a ref that is not one plain token."""
    entries, it = _find_item(slug, item_id, root)
    piece_id = str(piece or "").strip()
    target = _piece_of(it, piece_id) if piece_id else it
    if target["ticked"]:
        raise ChecklistError(f"{item_id + ('/' + piece_id if piece_id else '')} is already done")
    clean = _clean_reason(reason)
    ref_text = str(ref or "").strip()
    if ref_text and not _REF_RE.match(ref_text):
        raise ChecklistError("the task id or commit must be one word of letters, digits, dots, dashes and underscores (4 to 200 characters)")
    stamp = now or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tags = {"manual": "true", "superseded": clean, "marked": stamp}
    if ref_text:
        tags["done-by"] = ref_text
    if piece_id:
        update_piece(it, piece_id, tags, ticked=True)
        if not it["ticked"] and all(p["ticked"] for p in pieces(it)):
            it["ticked"] = True
            it["meta"]["manual"] = "true"
            it["meta"]["stepped-by"] = piece_id
        out = dict(_piece_of(it, piece_id)["meta"])
    else:
        it["ticked"] = True
        it["meta"].update(tags)
        out = dict(it["meta"])
    it["dirty"] = True
    store.write_file(slug, "checklist.md", render(entries), root)
    return out


def unmark_done(slug: str, item_id: str, root: Path | None = None, piece: str | None = None) -> dict:
    """Undo a mark_done on an item or on one sub-piece: the tick and its tags are removed and it is open again. Only something this control ticked
    (it carries 'marked:') can be undone; a tick the pipeline wrote, or an older hand tick without that tag, is refused. Undoing the piece that
    of an item that was ticked only because all its pieces were opens the item again as well."""
    entries, it = _find_item(slug, item_id, root)
    piece_id = str(piece or "").strip()
    target = _piece_of(it, piece_id) if piece_id else it
    if not (target["ticked"] and target["meta"].get("manual") == "true" and target["meta"].get("marked")):
        raise ChecklistError(f"{item_id + ('/' + piece_id if piece_id else '')} was not marked done by hand here, so there is nothing to undo")
    if piece_id:
        update_piece(it, piece_id, None, ticked=False, drop=MARK_KEYS)
        # The step was ticked only because every piece was (by this control: 'stepped-by'; or by the status sync: 'manual: true' with no merge
        # time and no mark of its own). One piece is open again, so the step is too. A step with a merge time or its own hand mark is left alone.
        by_pieces = it["meta"].get("manual") == "true" and not it["meta"].get("merged") and not it["meta"].get("marked")
        if it["ticked"] and by_pieces:
            it["ticked"] = False
            it["meta"].pop("manual", None)
            it["meta"].pop("stepped-by", None)
        out = dict(_piece_of(it, piece_id)["meta"])
    else:
        it["ticked"] = False
        for key in MARK_KEYS:
            it["meta"].pop(key, None)
        out = dict(it["meta"])
    it["dirty"] = True
    store.write_file(slug, "checklist.md", render(entries), root)
    return out
