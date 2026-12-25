"""Resolve a short delivering reference (<13-digit number>[-<step>]) to one task record. Standard library only.

In-memory: build_index lists the queue folders of each registered project once and reads no record file;
nothing here writes state, status, a count or a timestamp. Nothing calls this module yet (later steps wire it in).

resolve_delivering_ref(ref, index, is_finished, is_merged) decides the outcome from the matching records.

Outcomes:
  resolved        exactly one record matches the number and step, and it is finished (a finished chain step
                  resolves too; this is the only outcome that may tick)
  linked_merged   exactly one record matches, not finished, and merged
  linked_unmerged exactly one record matches, not finished, and not merged
  chain_step      the ref carries a step, exactly one record matches it, and it is not finished
  ambiguous       two or more records match the number and step
  none            no record matches the number and step
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

TASK_ID_RE = re.compile(r"(?<!\d)(\d{13})(?:-(\d+))?(?!\d)")
_RECORD_RE = re.compile(r"(\d{13})(?:-(\d+))?$")

OUTCOMES = ("resolved", "ambiguous", "none", "chain_step", "linked_merged", "linked_unmerged")
_QUEUE_STATES = ("adhoc", "pending", "review", "approved", "blocked", "needs-clarification",
                 "awaiting-confirm", "coordinating", "done")


@dataclass(frozen=True)
class ShortRef:
    number: str
    step: str | None


@dataclass(frozen=True)
class Record:
    task_id: str
    state: str
    path: Path
    number: str
    step: str | None


@dataclass
class Index:
    records: dict[str, Record] = field(default_factory=dict)   # task id -> record (one per id)
    by_key: dict[tuple[str, str | None], list[Record]] = field(default_factory=dict)

    def lookup(self, number: str, step: str | None) -> list[Record]:
        return list(self.by_key.get((number, step), []))


@dataclass(frozen=True)
class Resolution:
    outcome: str
    reason: str
    record: Record | None = None

    def __post_init__(self):
        if self.outcome not in OUTCOMES:
            raise ValueError("unknown outcome: %r" % (self.outcome,))
        if not self.reason:
            raise ValueError("a resolution needs a reason")


def parse_short_refs(text) -> list[ShortRef]:
    """One ShortRef per occurrence in text, in text order (no deduplication)."""
    return [ShortRef(m.group(1), m.group(2)) for m in TASK_ID_RE.finditer(str(text or ""))]


def _label(ref: ShortRef) -> str:
    return ref.number if ref.step is None else "%s-%s" % (ref.number, ref.step)


def _record_from_name(task_id: str, state: str, path: Path) -> Record | None:
    m = _RECORD_RE.search(task_id)
    if not m:
        return None
    return Record(task_id, state, path, m.group(1), m.group(2))


def build_index(projects: list[dict]) -> Index:
    """Index every registered project's queue folders: one directory listing per folder, no file read.
    A pipeline listed twice (an alias path) is listed once. A drafting copy wins over any other state."""
    found: dict[str, Record] = {}
    seen: set[str] = set()
    for project in projects:
        pdir = project.get("pipelineDir")
        if not pdir:
            continue
        try:
            real = os.path.realpath(pdir)
        except OSError:
            continue
        if real in seen:
            continue
        seen.add(real)
        q = Path(real) / "queue"
        entries = []
        for state in _QUEUE_STATES:
            entries.append((state, q / state))
        try:
            lanes = os.listdir(q / "drafting")
        except OSError:
            lanes = []
        for lane in lanes:
            entries.append(("drafting", q / "drafting" / lane))
        for state, folder in entries:
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for name in names:
                if not name.endswith(".json"):
                    continue
                task_id = name[:-5]
                rec = _record_from_name(task_id, state, folder / name)
                if rec is None:
                    continue
                if task_id not in found or state == "drafting":
                    found[task_id] = rec
    index = Index(records=found)
    for rec in found.values():
        index.by_key.setdefault((rec.number, rec.step), []).append(rec)
    return index


def resolve_delivering_ref(ref: ShortRef, index: Index,
                           is_finished: Callable[[Record], bool],
                           is_merged: Callable[[Record], bool]) -> Resolution:
    label = _label(ref)
    matches = index.lookup(ref.number, ref.step)
    if not matches:
        return Resolution("none", "no task record matches %s" % label)
    if len(matches) > 1:
        ids = ", ".join(sorted(r.task_id for r in matches))
        return Resolution("ambiguous", "%s matches %d records: %s" % (label, len(matches), ids))
    rec = matches[0]
    if is_finished(rec):
        return Resolution("resolved", "%s is finished (%s)" % (label, rec.task_id), rec)
    if ref.step is not None:
        return Resolution("chain_step", "%s is a chain step not yet finished (%s)" % (label, rec.task_id), rec)
    if is_merged(rec):
        return Resolution("linked_merged", "%s is merged but not finished (%s)" % (label, rec.task_id), rec)
    return Resolution("linked_unmerged", "%s is not finished and not merged (%s)" % (label, rec.task_id), rec)
