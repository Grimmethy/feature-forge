"""Feature store: plain Markdown files under features/<slug>/ (files are the product).

Layout per feature: request.md, interview.md, checklist.md (older features may still have a plan.md: it is kept and read, but no tab shows it); overwritten files are copied to
.history/<name>.<timestamp> first. Checklist line format:

    - [ ] FF-3 Title <!-- key: value key: value -->

Recognised comment keys: task, premium, cloud, deps, filed, manual (any other key is kept as written).
Status: Grilling (no items), Planned (items, none filed), Filed (some filed), Building (some ticked but not all),
Done (all ticked). Progress is (ticked, total).
"""
from __future__ import annotations

import os
import json
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import rank_push

FILES = ("request.md", "interview.md", "checklist.md")
STATUSES = ("Grilling", "Planned", "Filed", "Building", "Done")
KINDS = ("feature", "research")
DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "features"
ORDER_FILE = "order.json"          # the owner's saved priority order of the feature list: a JSON list of slugs, top first

ITEM_RE = re.compile(r"^- \[( |x|X)\] (FF-\d+) (.*?)\s*(?:<!--(.*?)-->)?\s*$")


class StoreError(RuntimeError):
    pass


class DuplicateFeatureError(StoreError):
    """Raised when a feature with the same normalized title or slug already exists."""

    def __init__(self, message: str, title: str = ""):
        super().__init__(message)
        self.title = (title or "").strip()


def _normalize_title(title: str) -> str:
    """Trim, collapse whitespace, lowercase."""
    return re.sub(r"\s+", " ", (title or "").strip()).lower()


def _root(root: Path | None) -> Path:
    return Path(root) if root is not None else DEFAULT_ROOT


def read_order(root: Path | None = None) -> list[str]:
    """The saved feature order: slugs, top priority first. A missing or corrupt file, or one that is not a list, is []. Entries that are not text and
    repeats are dropped. Slugs of features that no longer exist are kept here and ignored by list_features."""
    try:
        data = json.loads((_root(root) / ORDER_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out: list[str] = []
    for s in data:
        if isinstance(s, str) and s and s not in out:
            out.append(s)
    return out


def write_order(root: Path | None, slugs) -> None:
    """Save the order atomically: a temp file in the same folder, then one rename, so a reader never sees half a file."""
    base = _root(root)
    base.mkdir(parents=True, exist_ok=True)
    clean: list[str] = []
    for s in slugs:
        if isinstance(s, str) and s and s not in clean:
            clean.append(s)
    fd, tmp = tempfile.mkstemp(dir=base, prefix=".order-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(clean))
        os.replace(tmp, base / ORDER_FILE)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def remove_from_order(root: Path | None, slug: str) -> bool:
    """Take `slug` out of the saved order (a Done feature gives up its slot, so every feature below it moves up one). Saved atomically through
    write_order. Returns True when the slug was there and is now gone; False, with nothing written, when it was not in the order."""
    order = read_order(root)
    if slug not in order:
        return False
    write_order(root, [s for s in order if s != slug])
    return True


def append_to_order(root: Path | None, slug: str) -> bool:
    """Put `slug` at the bottom of the saved order (a Done feature that got new work re-enters like a new feature). Only when an order was saved:
    with no order.json the list stays in by-name order. Never a duplicate. Returns True when the slug was added."""
    order = read_order(root)
    if not order or slug in order:
        return False
    write_order(root, order + [slug])
    return True


COMPLETED_FILE = ".completed-at"


def completed_at(root: Path | None, slug: str) -> float | None:
    """The epoch time the feature turned Done, as stored by order_sync when it saw the change; None when none was stored (a feature that was
    already Done before this was kept, or one that is not Done)."""
    try:
        return float((_root(root) / slug / COMPLETED_FILE).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def record_completed(root: Path | None, slug: str, when: float | None = None) -> None:
    """Store the time `slug` turned Done (now unless given), atomically in features/<slug>/.completed-at. A dotfile, so it never counts as an
    entry document and never moves the entry's 'updated' time."""
    d = _root(root) / slug
    if not d.is_dir():
        return
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".completed-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(repr(float(time.time() if when is None else when)))
        os.replace(tmp, d / COMPLETED_FILE)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def clear_completed(root: Path | None, slug: str) -> bool:
    """Forget the stored completion time (the feature got new work, so it is not Done any more). True when one was stored."""
    try:
        (_root(root) / slug / COMPLETED_FILE).unlink()
        return True
    except OSError:
        return False


def done_features(root: Path | None = None) -> list[dict]:
    """Every Done feature, newest completion first (ties by slug). Read only."""
    rows = [r for r in list_features(root) if r["status"] == "Done"]
    return sorted(rows, key=lambda r: (-r["completed"], r["slug"]))


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "feature"


def feature_dir(slug: str, root: Path | None = None) -> Path:
    if not slug or slug != slugify(slug):
        raise StoreError("bad feature slug")
    d = _root(root) / slug
    if not d.is_dir():
        raise StoreError("no such feature")
    return d


def _safe_path(slug: str, rel: str, root: Path | None) -> Path:
    base = feature_dir(slug, root).resolve()
    if not rel or Path(rel).is_absolute() or not rel.endswith(".md"):
        raise StoreError("path must be a relative .md file")
    p = (base / rel).resolve()
    if base != p and base not in p.parents:
        raise StoreError("path escapes the feature folder")
    return p


def read_file(slug: str, rel: str, root: Path | None = None) -> str:
    p = _safe_path(slug, rel, root)
    if not p.is_file():
        raise StoreError("no such file")
    return p.read_text(encoding="utf-8")


def write_file(slug: str, rel: str, text: str, root: Path | None = None) -> None:
    p = _safe_path(slug, rel, root)
    if p.is_file():
        hist = feature_dir(slug, root) / ".history"
        hist.mkdir(exist_ok=True)
        shutil.copy2(p, hist / f"{p.name}.{time.strftime('%Y%m%dT%H%M%S')}")
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def duplicates_section(checked) -> str:
    """The '## Checked for duplicates' block for request.md, from {"slugs": [...], "tasks": [...], "reason": str}; '' when nothing was checked (None)."""
    if checked is None:
        return ""
    if not isinstance(checked, dict):
        raise StoreError("checked_for_duplicates must be an object with slugs, tasks and reason")
    names: list[str] = []
    for key in ("slugs", "tasks"):
        vals = checked.get(key) or []
        if not isinstance(vals, list) or not all(isinstance(v, str) for v in vals):
            raise StoreError(f"checked_for_duplicates.{key} must be a list of strings")
        names += [v.strip() for v in vals if v.strip()]
    reason = checked.get("reason")
    if reason is not None and not isinstance(reason, str):
        raise StoreError("checked_for_duplicates.reason must be a string")
    reason = (reason or "").strip() or "no reason given"
    listed = ", ".join(names) if names else "none"
    return f"## Checked for duplicates\n\nChecked for duplicates: {listed}, created new because: {reason}"


def validate_master_repo(value, repos: Path | None = None) -> str:
    """Check the master repo named by a Research entry and return its canonical name. The master repo is a folder directly under
    the repos root (grill.repos_root(), or `repos` when given) with a repos.yaml file at its root. The NAME is stored, never the
    absolute path, so the entry still works on a machine with a different repos root. Raises ValueError saying which check failed."""
    name = value.strip() if isinstance(value, str) else ""
    if not name:
        raise ValueError("master_repo is required for research entries")
    if "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("master_repo must be a repo under the repos root")
    if repos is None:
        from .grill import repos_root  # lazy: grill imports store
        repos = repos_root()
    base = Path(repos)
    path = base / name
    try:
        resolved_base = base.resolve()
        if path.resolve().parent != resolved_base:
            raise ValueError("master_repo must be a repo under the repos root")
    except OSError as e:
        raise ValueError(f"master_repo '{name}' not found ({e})") from e
    if not path.is_dir():
        raise ValueError(f"master_repo '{name}' not found under {base}")
    if not (path / "repos.yaml").is_file():
        raise ValueError(f"master_repo '{name}' has no repos.yaml")
    return name


def create_feature(title: str, request_text: str, root: Path | None = None, tags=None, checked_for_duplicates=None, kind: str = "feature",
                   master_repo: str | None = None, repos: Path | None = None) -> str:
    title = (title or "").strip()
    if not title:
        raise StoreError("title is required")
    if kind not in KINDS:
        raise ValueError(f"unknown kind: {kind!r}")
    # A Research entry must name its master repo (the one with repos.yaml); checked before anything is created.
    master_line = ""
    if kind == "research":
        master_line = f"master_repo: {validate_master_repo(master_repo, repos)}\n"
    dup_section = duplicates_section(checked_for_duplicates)  # validated before anything is created
    base = _root(root)
    slug = slugify(title)
    norm = _normalize_title(title)

    # Check for duplicates: same slug OR same normalized heading in request.md
    if base.is_dir():
        for candidate in base.iterdir():
            if not candidate.is_dir() or candidate.name.startswith("."):
                continue
            # Slug collision
            if candidate.name == slug:
                raise DuplicateFeatureError(f"duplicate feature slug: {slug}", title=title)
            # Normalized heading collision
            req = candidate / "request.md"
            if req.is_file():
                try:
                    head_match = re.search(r"^# (.+)$", req.read_text(encoding="utf-8"), re.M)
                    if head_match and _normalize_title(head_match.group(1)) == norm:
                        raise DuplicateFeatureError(f"duplicate feature title: {title}", title=title)
                except DuplicateFeatureError:
                    raise
                except Exception:
                    pass

    base.mkdir(parents=True, exist_ok=True)  # ensure parent collection exists
    d = base / slug
    try:
        d.mkdir()  # non-recursive: of two creates racing for one slug, exactly one makes the folder
    except FileExistsError:
        # The other create won the race after our scan above saw nothing. Say what it is; the winner's folder is not touched.
        raise DuplicateFeatureError(f"duplicate feature slug: {slug}", title=title) from None
    created_dir = True
    try:
        body = (request_text or "").strip()
        if dup_section:
            body = f"{body}\n\n{dup_section}" if body else dup_section
        tags_line = ""
        if tags:
            clean = normalise_tags(tags)
            if clean:
                tags_line = "tags: " + ", ".join(clean) + "\n"
        kind_line = f"kind: {kind}\n"
        d.joinpath("request.md").write_text(f"# {title}\n{kind_line}{master_line}{tags_line}\n{body}\n", encoding="utf-8")
        d.joinpath("interview.md").write_text(f"# Interview: {title}\n\n_Not started._\n", encoding="utf-8")
        d.joinpath("checklist.md").write_text(f"# Checklist: {title}\n\n", encoding="utf-8")
    except BaseException:
        if created_dir and d.is_dir():
            shutil.rmtree(d)
        raise
    # A new feature goes to the bottom of the saved order. Only when an order was saved: with no order.json the list stays in by-name order,
    # and writing a one-entry file here would put the newest feature above every other one.
    order = read_order(root)
    if order and slug not in order:
        write_order(root, order + [slug])
        # Send the new order to Agent Manager. A failed push must never fail the create: rank_push records the result in .rank-sync.json.
        try:
            rank_push.push(root)
        except Exception:
            pass
    return slug


def _parse_meta(comment: str | None) -> dict:
    """'task: abc premium: true deps:' -> {'task': 'abc', 'premium': 'true', 'deps': ''}. A token ending in ':' starts a key."""
    meta: dict[str, str] = {}
    key = None
    for tok in (comment or "").split():
        if tok.endswith(":"):
            key = tok[:-1]
            meta[key] = ""
        elif key is not None:
            meta[key] = (meta[key] + " " + tok).strip()
    return meta


def parse_checklist_text(text: str) -> list[dict]:
    items = []
    for line in text.splitlines():
        m = ITEM_RE.match(line.rstrip())
        if m:
            items.append({"id": m.group(2), "title": m.group(3).strip(), "ticked": m.group(1) != " ",
                          "meta": _parse_meta(m.group(4))})
    return items


def parse_checklist(slug: str, root: Path | None = None) -> list[dict]:
    try:
        return parse_checklist_text(read_file(slug, "checklist.md", root))
    except StoreError:
        return []


def derive_status(items: list[dict]) -> str:
    if not items:
        return "Grilling"
    if all(i["ticked"] for i in items):
        return "Done"
    if any(i["ticked"] for i in items):
        return "Building"
    if any(i["meta"].get("task") or i["meta"].get("filed") for i in items):
        return "Filed"
    return "Planned"


def progress(items: list[dict]) -> tuple[int, int]:
    return sum(1 for i in items if i["ticked"]), len(items)


def _heading(slug: str, rel: str, prefix: str, root: Path | None) -> str:
    try:
        m = re.search(rf"^#\s+{prefix}(.+)$", read_file(slug, rel, root), re.M)
    except StoreError:
        return ""
    return m.group(1).strip() if m else ""


def _request_info(slug: str, root: Path | None) -> tuple[str, str]:
    """(title, repo). Title: the plan (older features) or checklist heading, then request.md's heading, then the slug."""
    title = (_heading(slug, "plan.md", r"Plan:\s*", root) or _heading(slug, "checklist.md", r"Checklist:\s*", root)
             or _heading(slug, "request.md", "", root) or slug)
    try:
        repo = re.search(r"^repo:\s*(\S+)\s*$", read_file(slug, "request.md", root), re.M | re.I)
    except StoreError:
        repo = None
    return title, (repo.group(1) if repo else "")


TAGS_RE = re.compile(r"^\s*tags\s*:\s*(.*)$", re.I)


def _parse_tags(text: str) -> list[str]:
    """First 'tags:' line -> lowercased, trimmed, de-duplicated tags in first-seen order. [] when absent."""
    for line in text.splitlines():
        m = TAGS_RE.match(line)
        if m:
            tags: list[str] = []
            for part in m.group(1).split(","):
                t = part.strip().lower()
                if t and t not in tags:
                    tags.append(t)
            return tags
    return []


_TAG_ALLOWED_RE = re.compile(r"^[a-z0-9/_-]+$")


def normalise_tags(tags):
    """Lowercase, trim, drop empty, dedupe (first-seen order kept).

    Raise ValueError naming every tag whose characters fall outside
    [a-z 0-9 - / _].  Empty-after-trim entries are silently dropped,
    matching _parse_tags behaviour.  Preserves first-seen order."""
    cleaned, bad = [], []
    for raw in tags or []:
        t = str(raw).strip().lower()
        if not t:
            continue
        if t in cleaned:
            continue
        if _TAG_ALLOWED_RE.match(t):
            cleaned.append(t)
        else:
            bad.append(t)
    if bad:
        raise ValueError(f"invalid tag(s): {', '.join(sorted(bad))}")
    return cleaned


def set_tags(slug, tags, root=None):
    """Rewrite only the 'tags:' line of request.md.

    Validates and normalises *tags* before any I/O. Replaces an
    existing 'tags:' line in place (removing it when the list is
    empty), or inserts one after 'repo:' if present, otherwise after
    the '# ' heading. Writes through write_file so .history/ is kept."""
    clean = normalise_tags(tags)
    fdir = feature_dir(slug, root)
    path = fdir / "request.md"
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)
    idx = next((i for i, l in enumerate(lines) if l.startswith("tags:")), None)
    if idx is not None:
        if clean:
            eol = "\n" if lines[idx].endswith("\n") else ""
            lines[idx] = "tags: " + ", ".join(clean) + eol
        else:
            del lines[idx]
    elif clean:
        pos = next((i for i, l in enumerate(lines) if l.startswith("repo:")), None)
        if pos is None:
            pos = next((i for i, l in enumerate(lines) if l.startswith("# ")), None)
        if pos is None:
            raise StoreError(
                f"request.md has no 'repo:' or '# ' heading to anchor tags"
            )
        if not lines[pos].endswith("\n"):
            lines[pos] += "\n"
        lines.insert(pos + 1, "tags: " + ", ".join(clean) + "\n")
    else:
        return
    new_text = "".join(lines)
    if new_text == raw:
        return
    write_file(slug, "request.md", new_text, root=root)


def _request_tags(slug: str, root: Path | None) -> list[str]:
    try:
        return _parse_tags(read_file(slug, "request.md", root))
    except StoreError:
        return []


def all_tags(root: Path | None = None) -> list[dict]:
    """Sorted [{tag, count}]. A feature tagged a/b/c counts once toward a, a/b and a/b/c."""
    counts: dict[str, int] = {}
    for f in list_features(root):
        seen: set[str] = set()
        for t in f["tags"]:
            parts = t.split("/")
            for i in range(1, len(parts) + 1):
                seen.add("/".join(parts[:i]))
        for t in seen:
            counts[t] = counts.get(t, 0) + 1
    return [{"tag": t, "count": counts[t]} for t in sorted(counts)]


def tag_matches(feature_tags: list[str], selected: list[str]) -> bool:
    """True when every selected tag equals a feature tag or is a '/'-prefix of one."""
    for s in selected:
        if not any(f == s or f.startswith(s + "/") for f in feature_tags):
            return False
    return True


def list_features(root: Path | None = None) -> list[dict]:
    base = _root(root)
    if not base.is_dir():
        return []
    rows: dict[str, dict] = {}
    for d in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")):
        items = parse_checklist(d.name, root)
        title, repo = _request_info(d.name, root)
        done, total = progress(items)
        updated = max((f.stat().st_mtime for f in d.glob("*.md")), default=d.stat().st_mtime)
        status = derive_status(items)
        rows[d.name] = {"slug": d.name, "title": title, "status": status, "ticked": done,
                        "total": total, "repo": repo, "updated": updated,
                        "tags": _request_tags(d.name, root)}
        if status == "Done":
            # When it turned Done: the time order_sync stored; for a feature that was already Done, its last update time.
            stored = completed_at(root, d.name)
            rows[d.name]["completed"] = stored if stored is not None else updated
    # The saved order first (order.json; slugs it names that are not features are skipped), then every feature it does not name, by name as before.
    listed = [s for s in read_order(root) if s in rows]
    return [rows[s] for s in listed + sorted(s for s in rows if s not in listed)]


def search_features(root: Path | None, words) -> list[dict]:
    """Word search over features: every query word must appear (case-insensitive substring) in the feature's title, its request.md
    text or one of its checklist item titles, in any order. Each hit is the list_features row plus words_matched (query words found),
    title_hits (query words in the title) and checklist_hits (query words in any checklist item title). Sorted by
    title_hits + checklist_hits, highest first; ties keep the list_features order. No usable words -> []."""
    terms: list[str] = []
    for w in words or []:
        t = str(w).strip().lower()
        if t and t not in terms:
            terms.append(t)
    if not terms:
        return []
    hits: list[dict] = []
    for row in list_features(root):
        slug = row["slug"]
        title_l = row["title"].lower()
        try:
            request_l = read_file(slug, "request.md", root).lower()
        except StoreError:
            request_l = ""
        item_titles = [i["title"].lower() for i in parse_checklist(slug, root)]
        if not all(t in title_l or t in request_l or any(t in it for it in item_titles) for t in terms):
            continue
        hit = dict(row)
        hit.update(words_matched=len(terms), title_hits=sum(1 for t in terms if t in title_l),
                   checklist_hits=sum(1 for t in terms if any(t in it for it in item_titles)))
        hits.append(hit)
    hits.sort(key=lambda h: h["title_hits"] + h["checklist_hits"], reverse=True)
    return hits


def get_similar_features(title: str, text: str, root: Path | None = None) -> list[dict]:
    # Features whose title or request.md shares words with a proposed title and request text, ranked by overlap count.
    # Words come from search_utils.extract_words (the same extraction search uses), compared case-insensitively.
    # A feature whose slug or title equals the proposed title (after normalising case and punctuation) is left out, as is
    # one with no shared word. Ties keep the list_features order. Each hit is {title, slug, state, link, overlap}.
    import re
    from . import search_utils

    def norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

    wanted = {w.lower() for w in search_utils.extract_words(f"{title}\n{text}")}
    if not wanted:
        return []
    proposed = norm(title)
    hits: list[dict] = []
    for row in list_features(root):
        if proposed and (norm(row["title"]) == proposed or row["slug"] == proposed):
            continue
        try:
            request_text = read_file(row["slug"], "request.md", root)
        except StoreError:
            request_text = ""
        have = {w.lower() for w in search_utils.extract_words(f"{row['title']}\n{request_text}")}
        overlap = len(wanted & have)
        if overlap:
            hits.append({"title": row["title"], "slug": row["slug"], "state": row["status"],
                         "link": f"/#/features/{row['slug']}", "overlap": overlap})
    hits.sort(key=lambda h: h["overlap"], reverse=True)
    return hits


def placed_ranks(root: Path | None = None) -> dict[str, int]:
    """{slug: rank} for the features the owner has PLACED: named in order.json, existing, and not Done. 1 = top; ranks close up over Done ones.
    A feature the saved order does not name has no rank here (feature_ranks below gives it one by name; that is the list position, not a priority).
    This is the map sent to Agent Manager: a feature nobody placed must not outrank or trail anything."""
    rows = {row["slug"]: row for row in list_features(root)}
    ranks: dict[str, int] = {}
    for slug in read_order(root):
        if slug in rows and rows[slug]["status"] != "Done":
            ranks[slug] = len(ranks) + 1
    return ranks


def sendable_ranks(root: Path | None = None) -> dict[str, int | None]:
    """{slug: rank} for every feature that is not Done, as sent to Agent Manager: the placed features first (placed_ranks, 1 = top), then each
    unplaced not-Done feature with rank None, in list_features order. Every open request is in scope; an unplaced one trails the placed order."""
    ranks: dict[str, int | None] = dict(placed_ranks(root))
    for row in list_features(root):
        if row["status"] != "Done" and row["slug"] not in ranks:
            ranks[row["slug"]] = None
    return ranks


def feature_ranks(root: Path | None = None) -> dict[str, int]:
    """{slug: rank} for every feature that is not Done, 1 = top, in list_features order, numbered from 1. A Done feature has no rank, so the ranks
    of the features after it close up. (Since 2026-12-13 a Done feature also leaves order.json when it turns Done, see order_sync.py; a Done slug
    still named there is skipped here and by placed_ranks.)"""
    ranks: dict[str, int] = {}
    for row in list_features(root):
        if row["status"] != "Done":
            ranks[row["slug"]] = len(ranks) + 1
    return ranks
