"""Grill sessions: an interview about one feature, run through the Agent Manager chat plugin.

Feature Forge itself never calls a model. It builds a seed prompt, opens a READ-ONLY chat session (Claude can Read,
Grep and Glob the repos, never change them), relays the stream, and saves the transcript into the feature's
interview.md. Standard library only, so it runs under a bare python3.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import adopt_cases, checklist, grill_model, prior_art, store
from . import adopt_pending as adopt_pending_mod
from . import grill_seed
from . import principles as principles_mod
from . import reuse
from . import failure_states
from . import repo_index_cache

PROTOCOL_PATH = Path(__file__).resolve().parents[2] / "Docs" / "GRILL_PROTOCOL.md"
DEFAULT_ACCOUNT = "claude-main"
CONTEXT_CAP = 40_000            # characters of context put into the seed
FILE_CAP = 8_000                # per context file
TREE_CAP = 300                  # lines of the repo file tree
REPO_DOCS = ("CONTEXT.md", "CLAUDE.md", "AGENTS.md", "README.md")
SKIP_REPO = re.compile(r"(?:-pipeline|-manual|-BACKUP|-hub-p\d+|-wake-others\d*|-test-tmp)$", re.I)
BOOKKEEPING_RE = re.compile(r"^(CONTEXT-LOG|TASK-REF):.*$", re.M)
PROPOSAL_RE = re.compile(r"```checklist-diff[ \t]*\n(.*?)\n[ \t]*```", re.S)

_urlopen = urllib.request.urlopen     # tests replace this
TURN_TIME_LIMIT_S = 900         # seconds a single model turn may take before it is reported as timed out
num_ctx = 49152                 # context window size (hardcoded)


def _sse_frame(payload: dict) -> str:
    """One server-sent-event frame carrying a JSON payload."""
    return "data: " + json.dumps(payload) + "\n\n"


def _is_timeout(exc: BaseException) -> bool:
    """True when the exception, or anything it was raised from, is a timeout."""
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, TimeoutError) or isinstance(getattr(seen, "reason", None), TimeoutError):
            return True
        seen = seen.__cause__ or seen.__context__
    return False


def _parse_exit_signal(message: str) -> tuple[str, str]:
    """Pull (exit, signal) out of 'claude -p failed: exit=<code> signal=<name> ...'; 'unknown' when absent."""
    m = re.search(r"exit=(\S+) signal=(\S+)", message or "")
    return (m.group(1), m.group(2)) if m else ("unknown", "unknown")


def _write_grill_log(slug: str, sid: str, message: str, exit_code: str, signal: str, mem_info: dict, root: Path | None = None) -> None:
    """Append a timestamped failure entry to .grill/log.md in the feature directory."""
    try:
        log_path = store.feature_dir(slug, root) / ".grill" / "log.md"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = (
            f"## {timestamp} - Session {sid} Failed\n\n"
            f"- **Reason**: {message}\n"
            f"- **Exit Code**: {exit_code}\n"
            f"- **Signal**: {signal}\n"
            f"- **MemAvailable**: {mem_info.get('MemAvailable', 'unknown')} kB\n"
            f"- **SwapTotal**: {mem_info.get('SwapTotal', 'unknown')} kB\n"
            f"- **SwapFree**: {mem_info.get('SwapFree', 'unknown')} kB\n\n"
        )
        
        # Append to existing log or create new one
        if log_path.exists():
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(entry)
        else:
            log_path.write_text(f"# Grill Session Log\n\n{entry}", encoding="utf-8")
    except (OSError, IOError) as e:
        # Silently fail if we can't write the log - don't want to crash on this
        print(f"[grill] failed to write log: {e}", file=sys.stderr, flush=True)


def _read_meminfo() -> dict[str, str]:
    """Read MemAvailable, SwapTotal, SwapFree from /proc/meminfo; 'unknown' if missing."""
    result = {"MemAvailable": "unknown", "SwapTotal": "unknown", "SwapFree": "unknown"}
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                line = line.strip()
                for key in result:
                    if line.startswith(key + ":"):
                        # Value is in kB, may have units after the number
                        parts = line.split()
                        if len(parts) >= 2:
                            try:
                                result[key] = str(int(parts[1]))
                            except ValueError:
                                pass
                        break
    except (OSError, IOError):
        pass
    return result


class GrillError(RuntimeError):
    pass


def chat_base() -> str:
    return os.environ.get("FEATUREFORGE_CHAT_URL", "http://127.0.0.1:7442").rstrip("/")


def repos_root() -> Path:
    return Path(os.environ.get("FEATUREFORGE_REPOS_ROOT", "/media/model-cache/github"))


# ---- the chat plugin ----------------------------------------------------------------------------------

def _call(method: str, path: str, body: dict | None = None, timeout: float = 30, stream: bool = False):
    data = json.dumps(body if body is not None else {}).encode("utf-8") if method == "POST" else None
    req = urllib.request.Request(chat_base() + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        resp = _urlopen(req, timeout=timeout)
        if stream:
            return resp
        with resp:
            return json.load(resp)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise GrillError(f"chat plugin unavailable: {e}") from e


# ---- repos ---------------------------------------------------------------------------------------------

def repo_index(root: Path | None = None) -> list[dict]:
    """Existing repositories under the repos root: name, path and the first prose line of their README or CONTEXT."""
    base = Path(root) if root is not None else repos_root()
    out = []
    if not base.is_dir():
        return out
    for d in sorted(p for p in base.iterdir() if p.is_dir() and (p / ".git").exists() and not SKIP_REPO.search(p.name)):
        summary = ""
        for doc in ("CONTEXT.md", "README.md"):
            f = d / doc
            if f.is_file():
                lines = [ln.strip() for ln in f.read_text(encoding="utf-8", errors="replace").splitlines()]
                summary = next((ln for ln in lines if ln and not ln.startswith(("#", "<", "---", "```"))), "")[:160]
                if summary:
                    break
        out.append({"name": d.name, "path": str(d), "summary": summary})
    return out


def master_repo_candidates(root: Path | None = None) -> list[dict]:
    """Directories directly under the repos root that have a repos.yaml regular file at their top: {name, path}, sorted by name. A missing or unreadable root gives []."""
    base = Path(root) if root is not None else repos_root()
    try:
        children = list(base.iterdir())
    except OSError:
        return []
    out = []
    for d in children:
        if d.name.startswith(".") or SKIP_REPO.search(d.name):
            continue
        try:
            if d.is_dir() and (d / "repos.yaml").is_file():
                out.append({"name": d.name, "path": str(d)})
        except OSError:
            continue
    return sorted(out, key=lambda r: r["name"])


def target_repo(slug: str, root: Path | None = None, repos: Path | None = None) -> dict:
    """The repo named by a 'repo: <name>' line in request.md: {name, path, exists}; name is '' when none is chosen yet."""
    text = store.read_file(slug, "request.md", root)
    m = re.search(r"^repo:\s*(\S+)\s*$", text, re.M | re.I)
    if not m:
        return {"name": "", "path": "", "exists": False}
    name = m.group(1)
    path = (Path(repos) if repos is not None else repos_root()) / name
    return {"name": name, "path": str(path), "exists": (path / ".git").exists()}


def _capped(p: Path, cap: int) -> str:
    t = p.read_text(encoding="utf-8", errors="replace")
    return t if len(t) <= cap else t[:cap] + "\n[...truncated...]"





# ---- seed ------------------------------------------------------------------------------------------------

def item_section(slug: str, node: str, root: Path | None = None) -> str:
    """The seed part for a grill about ONE checklist item: its text, what it waits for, what waits for it."""
    entries = checklist.parse(store.read_file(slug, "checklist.md", root))
    all_items = checklist.items(entries)
    it = next((i for i in all_items if i["id"] == node), None)
    if it is None:
        raise GrillError(f"no such item {node}")
    deps = checklist._deps(it)
    waiting = [i["id"] for i in all_items if node in checklist._deps(i)]
    body = "\n".join(it["body"]) or "(no task text yet)"
    ms = checklist.milestone(it)
    ms_text = f"{ms['n']}:{ms['state']}" if ms else "none set"
    return (f"\n\n## This session is about checklist item {node}: {it['title']}\n\n"
            f"Milestone: {ms_text}. "
            f"Filed: {'yes (locked: it can only be reworded, never split or removed)' if checklist.is_locked(it) else 'no'}. "
            f"It waits for: {', '.join(deps) or 'nothing'}. Waiting for it: {', '.join(waiting) or 'nothing'}.\n\nTask text:\n{body}\n\n"
            "Your job: make this ONE small, self-contained task that a worker who sees only its own repo can finish. If it is "
            "bigger than that, propose splitting it into smaller tasks. After the owner confirms, end with a checklist-diff block "
            "in the format the protocol describes.")


FAILURE_STATES_RULE = (
    "For each item you will propose, ask the owner which failure states it adds (a failed, blocked or waiting stage, an error "
    "row, a 4xx/5xx route, a refused save, a model timeout, silence) and what responds to each, by when (P-4). The item body "
    "gets one line in this format, and an item without it is refused with a question: " + failure_states.FORMAT + ".")


PRINCIPLES_GUIDE = (
    "These are the owner's base rules, one line per P-n. {where}"
    "When you recommend an answer to a question, cite the P-number in the recommendation when a principle decides it "
    "(for example \"(P-1)\"). Say plainly when an option you were asked about, or one the owner just chose, would break a "
    "principle. Leave a question no principle covers to the owner, as before. When the owner states a new base rule, write a "
    "line `PROPOSED PRINCIPLE: <draft> (owner: \"<their words>\")` for the owner to approve; never edit the principles file.")


def principles_section(loaded: dict) -> tuple[str, dict]:
    """The seed part and stats for the principles: the index lines, or a visible warning when there are none."""
    stats = {"principles_source": loaded["source"], "principles_count": len(loaded["principles"]),
             "principles_file": loaded["file"], "principles_warning": ""}
    if not loaded["principles"]:
        stats["principles_warning"] = f"Principles index missing: {loaded['error']}. This grill has no principles to cite."
        return "WARNING: " + stats["principles_warning"], stats
    where = (f"The full paragraph of each is in `{loaded['file']}` (a read-only root: Read it when you need one). "
             if loaded["file"] else "")
    return PRINCIPLES_GUIDE.format(where=where) + "\n\n" + loaded["text"], stats


def reuse_section(slug: str, root: Path | None = None, repos: Path | None = None) -> str:
    """P-14 for a feature grill: the recommendation on this request, from reuse.recommend. '' when the feature has no request text."""
    try:
        title = next(r["title"] for r in store.list_features(root) if r["slug"] == slug)
        text = store.read_file(slug, "request.md", root)
    except (StopIteration, store.StoreError):
        return ""
    got = reuse.recommend(title, text, root, repo=target_repo(slug, root, repos)["name"], exclude_slug=slug)
    return ("Before proposing anything new, ask the owner whether this request needs a new entry at all: put it in your first round after the repo question, "
            "with the recommendation below as your recommended answer.\n" + got["text"])


def build_seed(slug: str, root: Path | None = None, repos: Path | None = None, protocol: Path | None = None,
               node: str = "feature", principles: dict | None = None) -> tuple[str, dict]:
    fdir = store.feature_dir(slug, root)
    proto = Path(protocol) if protocol is not None else PROTOCOL_PATH
    protocol_text = proto.read_text(encoding="utf-8") if proto.is_file() else ""
    parts, used = [], 0

    def add(label: str, text: str) -> None:
        nonlocal used
        if text.strip() and used < CONTEXT_CAP:
            used += len(text)
            parts.append(f"### {label}\n\n{text}")

    loaded = principles if principles is not None else principles_mod.load_principles()
    principles_text, principles_stats = principles_section(loaded)
    add("principles", principles_text)      # first, so it is always inside CONTEXT_CAP
    if node == "feature":
        add("reuse before building (P-14)", reuse_section(slug, root, repos))

    # Read prior-art.md and add adopt-or-build questions (before other seed content)
    prior_art_path = fdir / "prior-art.md"
    prior_art_text = prior_art_path.read_text(encoding="utf-8") if prior_art_path.is_file() else ""
    adopt_pending = []
    if prior_art_text:
        try:
            parsed = prior_art.parse_prior_art(prior_art_text)
        except prior_art.PriorArtError:
            parsed = None
        if parsed and parsed.get("status") == "failed":
            question = "Previous prior-art search failed. Retry the search before proceeding?"
            add("prior-art retry", question)
            adopt_pending.append(question)
        elif parsed and parsed.get("status") in ("done", "nothing-found"):
            # a result the owner already answered (adopt-cases.jsonl) is not asked again
            # a result is asked only if open_questions still lists it: answered and held results are not in that list
            answered = adopt_cases.answered_keys(fdir)
            still_open = set(adopt_cases.open_questions(fdir))
            decided = []
            for result in adopt_cases.adopt_results(parsed):
                key = result.get("url") or result.get("name")
                question = adopt_pending_mod.adopt_question(result)
                case = answered.get(key)
                if case and case.get("decidedBy") == "system":
                    reason = (case.get("decisionReason") or "").strip() or "no reason recorded"
                    decided.append(f"- {result.get('name')}: {case.get('answer')} ({reason})")
                    continue
                if question not in still_open:
                    continue
                add("prior-art adopt-or-build questions", question)
                adopt_pending.append(question)
            if decided:
                add("prior-art decisions made by the system", "\n".join(decided))
    # Write adopt-pending file if at least one question was added
    if adopt_pending:
        adopt_pending_mod.mark_pending(fdir, adopt_pending)

    for name in ("request.md", "plan.md", "interview.md", "checklist.md"):
        f = fdir / name
        if f.is_file():
            add(f"feature file `{name}`", _capped(f, FILE_CAP))
    tgt = target_repo(slug, root, repos)
    docs_stats = {}
    tree_stats = {}
    if tgt["exists"]:
        repo = Path(tgt["path"])
        docs_lines, docs_stats = grill_seed.docs_section(repo)
        add(f"target repo `{tgt['name']}`: documents", "\n".join(docs_lines))
        tree_lines_list, tree_stats = grill_seed.tree_lines(repo)
        add(f"target repo `{tgt['name']}`: file tree", "\n".join(tree_lines_list))
        target = (f"The target repo is `{tgt['name']}` at `{tgt['path']}`. "
                  "Embedded files and tree are included so the feature can be grounded even if the session cannot read the repo directly. "
                  "If a Read/Grep call is refused with 'path is not inside any accessible repo, refusing to read', "
                  "that means the repo is not readable from this session -- NOT that the repo is missing. "
                  "Use the embedded content above instead of trying to read the repo again.")
    elif tgt["name"]:
        target = (f"The owner named a NEW repo `{tgt['name']}` that does not exist yet (it would live at `{tgt['path']}`). "
                  "Read the existing repos listed below for conventions.")
    else:
        index = "\n".join(f"- `{r['name']}`: {r['summary']}" for r in repo_index_cache.get_repo_index(lambda: repo_index(repos)))
        add("existing repositories", index)
        target = ("No target repo is chosen yet. Question 1 of your first round MUST be the repo: recommend an existing repo "
                  "from the list below or a new one (propose its name), say why, and let the owner decide.")
    if node != "feature":
        target += item_section(slug, node, root)
    system_note = (
        f"You are operating with a constrained context window of {num_ctx} tokens. "
        "Be efficient with your questions — only ask what you cannot determine yourself.\n\n"
    )
    round1_instructions = (
        "Read the context, then ask the owner the first round: the whole frontier, numbered, each question "
        "with your recommended answer. Do not ask for anything you can look up.\n\n"
        "RULES:\n"
        "- Only read files explicitly mentioned in the request. Do not browse the repo.\n"
        "- Only ask questions whose answers would change the checklist. Skip cosmetic questions (chart type, color scheme, formatting preferences).\n"
        f"- {FAILURE_STATES_RULE}\n"
    )
    seed_text = (
        f"You are running a Feature Forge grill session for the feature `{slug}`.\n\n"
        f"{system_note}"
        "Follow this protocol exactly. This conversation is READ-ONLY: use Read, Grep and Glob to look things up, never try "
        "to change a file. The Forge saves the transcript itself.\n\n"
        f"## Protocol\n\n{protocol_text}\n\n## Target\n\n{target}\n\n## Context\n\n" + "\n\n".join(parts) +
        f"\n\n## Now\n\n{round1_instructions}"
    )
    all_stats = {"grill_seed_docs": docs_stats, "grill_seed_tree": tree_stats, "seed_char_count": len(seed_text),
                 **principles_stats}
    return seed_text, all_stats


# ---- sessions (features/<slug>/.grill/<id>.json) ------------------------------------------------------------

def _meta_path(slug: str, sid: str, root: Path | None) -> Path:
    if not sid or not all(c.isalnum() or c == "-" for c in sid):
        raise GrillError("bad session id")
    return store.feature_dir(slug, root) / ".grill" / f"{sid}.json"


def load_meta(slug: str, sid: str, root: Path | None = None) -> dict:
    p = _meta_path(slug, sid, root)
    if not p.is_file():
        raise GrillError("no such grill session")
    return json.loads(p.read_text(encoding="utf-8"))


def save_meta(slug: str, meta: dict, root: Path | None = None) -> None:
    p = _meta_path(slug, meta["id"], root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def list_sessions(slug: str, root: Path | None = None) -> list[dict]:
    d = store.feature_dir(slug, root) / ".grill"
    if not d.is_dir():
        return []
    return sorted((json.loads(p.read_text(encoding="utf-8")) for p in d.glob("*.json")),
                  key=lambda m: m.get("started", ""), reverse=True)


def start(slug: str, node: str = "feature", account: str | None = None, root: Path | None = None,
          provider: str | None = None, repos: Path | None = None, grill_agent: bool = False) -> dict:
    """Open a read-only chat session for this feature (node: 'feature' or a checklist item id like FF-3).
    The model is chosen by grill_model: local first, a cloud lane only when one is available; `provider`
    ('local' or 'claude') is the owner's override for this session. A refusal is a GrillError before any chat call.
    
    If the target repo exists on disk but is not registered with agent-manager, its path is passed to the chat
    session as a read-only root so the model can read it (e.g. FORMAT.md, README.md) without getting a
    'not inside any accessible repo' refusal. The repo is never written to: readOnly=True still applies."""
    store.feature_dir(slug, root)
    if node != "feature":
        item_section(slug, node, root)        # refuses an item that does not exist before any chat call
    choice = grill_model.choose(grill_model.gather(provider, grill_agent=grill_agent))
    if not choice["provider"]:
        raise GrillError(f"no model for the grill: {choice['reason']}")
    # Find the target repo if one is named in request.md and it exists on disk
    tgt = target_repo(slug, root, repos)
    extra_body: dict = {}
    roots = []
    if tgt["exists"] and tgt["name"]:
        # Pass the unregistered repo path as a read-only root so the model can read it
        roots.append({"path": tgt["path"], "readOnly": True, "name": tgt["name"]})
    pfile = principles_mod.load_principles()["file"]
    if pfile:
        # the folder holding the principles file, read-only, so a cited principle's full paragraph can be read
        roots.append({"path": str(Path(pfile).parent), "readOnly": True, "name": "principles"})
    if roots:
        extra_body["siblingRoots"] = roots
    if choice["provider"] == "local":
        used_account = None
        body = {"provider": "local", "readOnly": True, "grill": True, **extra_body}
        sid = _call("POST", "/api/chat/new", body)["id"]
    else:
        used_account = account or DEFAULT_ACCOUNT
        body = {"provider": "claude", "model": choice["model"], "readOnly": True, "grill": True, **extra_body}
        sid = _call("POST", "/api/chat/new", body)["id"]
        _call("POST", f"/api/chat/{sid}/swap", {"provider": "claude", "account": used_account})
    meta = {"id": sid, "feature": slug, "node": node, "provider": choice["provider"], "model": choice["model"],
            "modelReason": choice["reason"], "account": used_account,
            "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "saved": False, "seeded": False,
            "prompt_eval_count": 0, "eval_count": 0,
            "targetRepo": tgt if tgt.get("name") else None}
    save_meta(slug, meta, root)
    return meta


# SSE frame types that carry the model's reply text (see stream_turn's empty-reply check).
CONTENT_FRAME_TYPES = ("chunk", "text")


def empty_reply_message(meta: dict) -> str:
    """The error text when a turn's stream ended with no reply text. Only a cloud (claude) session can be out of account
    or usage limits; a local session names its model instead, so the message never sends the owner to the wrong place."""
    if (meta or {}).get("provider") == "claude":
        return "Empty response from model - check account or usage limits"
    model = (meta or {}).get("model") or "the local model"
    return "Empty response from the local model (%s): the turn ended with no reply text" % model


def stream_turn(slug: str, sid: str, message: str | None, root: Path | None = None, repos: Path | None = None):
    """Yield the chat plugin's server-sent-event lines. message=None sends the seed (the first turn)."""
    meta = load_meta(slug, sid, root)
    if message is None:
        text, seed_stats = build_seed(slug, root, repos, node=meta.get("node") or "feature")
        meta["seeded"] = True
        meta["seed_stats"] = seed_stats
        save_meta(slug, meta, root)
        if seed_stats.get("principles_warning"):
            yield _sse_frame({"type": "principles-warning", "message": seed_stats["principles_warning"]})
    else:
        text = message
    turn = int(meta.get("turns") or 0) + 1      # a retried turn reuses its number: the count only advances after the model accepts it
    # Check if we should compact before sending the next turn
    try:
        session_for_check = dict(meta)
        session_for_check["transcript"] = transcript(sid)
        if would_exceed_ctx(session_for_check, session_for_check["transcript"]):
            compacted = compact_session(session_for_check)
            _call("POST", f"/api/chat/{sid}/compact", {"compacted_transcript": compacted["compacted_transcript"]})
            meta["compacted"] = True
            meta["prompt_eval_count"] = 0
            meta["eval_count"] = 0
            save_meta(slug, meta, root)
            yield _sse_frame({"type": "session-compact", "turn": turn, "reason": "ctx_limit"})
    except GrillError:
        pass  # compaction not supported by this provider; continue anyway
    yield _sse_frame({"type": "turn-start", "turn": turn, "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "phase": "model"})
    terminal_sent = False
    content_seen = False
    try:
        resp = _call("POST", f"/api/chat/{sid}/message", {"message": text}, timeout=TURN_TIME_LIMIT_S, stream=True)
        meta["turns"] = turn
        save_meta(slug, meta, root)
        with resp:
            failed_seen = False
            for raw in resp:
                line = (raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw).rstrip("\r\n")
                frame = None
                if line.startswith("data:"):
                    try:
                        frame = json.loads(line[5:].strip())
                    except ValueError:
                        frame = None
                if isinstance(frame, dict) and frame.get("type") == "error":
                    msg = str(frame.get("error") or frame.get("message") or "")
                    code, sig = _parse_exit_signal(msg)
                    if not failed_seen:
                        failed_seen = True
                        meta["failed"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "exit": code, "signal": sig,
                                          "message": msg[:300], "last_round": turn}
                        save_meta(slug, meta, root)
                        print(f"[grill] turn failed slug={slug} sid={sid} turn={turn} exit={code} signal={sig}",
                              file=sys.stderr, flush=True)
                    frame["retryable"] = True
                    if sig == "SIGKILL":
                        frame["killed"] = True
                        frame["code"] = "interviewer_killed"
                        frame["session_id"] = sid
                        frame["last_round"] = turn
                        # Check actual memory pressure before claiming it
                        mem_info = _read_meminfo()
                        mem_available_kb = int(mem_info["MemAvailable"]) if mem_info["MemAvailable"] != "unknown" else None
                        swap_total_kb = int(mem_info["SwapTotal"]) if mem_info["SwapTotal"] != "unknown" else 0
                        swap_free_kb = int(mem_info["SwapFree"]) if mem_info["SwapFree"] != "unknown" else 0
                        swap_used_pct = ((swap_total_kb - swap_free_kb) / swap_total_kb * 100) if swap_total_kb > 0 else 0
                        mem_available_mb = mem_available_kb / 1024 if mem_available_kb is not None else None
                        
                        # Only claim memory pressure if actually under pressure
                        if mem_available_mb is not None and (mem_available_mb < 500 or swap_used_pct > 80):
                            frame["message"] = f"The interviewer was killed (memory pressure: {int(mem_available_mb)}MB available, {int(swap_used_pct)}% swap used). Nothing was lost."
                        else:
                            if mem_available_mb is None:
                                frame["message"] = f"The interviewer was killed (exit={code}, signal={sig}). Memory use could not be read; what sent the signal is not known. Nothing was lost."
                            else:
                                frame["message"] = f"The interviewer was killed (exit={code}, signal={sig}). Memory was not the cause ({int(mem_available_mb)}MB available); what sent the signal is not known. Nothing was lost."
                        
                        # Write a structured log line with memory info
                        print(f"interviewer_killed exit_code={code} signal={sig} MemAvailable={mem_info['MemAvailable']} SwapTotal={mem_info['SwapTotal']} SwapFree={mem_info['SwapFree']}",
                              file=sys.stderr, flush=True)
                        
                        # Write to grill log for later investigation
                        _write_grill_log(slug, sid, frame["message"], code, sig, mem_info, root)
                    yield _sse_frame(frame)
                    continue
                # The chat plugin streams the reply as {"type": "chunk", "text": ...} frames (its routes/chat.py); "text" is the
                # older name. Either one with non-empty text is the model answering.
                if isinstance(frame, dict) and frame.get("type") in CONTENT_FRAME_TYPES and str(frame.get("text") or "").strip():
                    content_seen = True
                if isinstance(frame, dict) and frame.get("type") == "done" and frame.get("done_reason") == "length":
                    # The model's context limit was hit; yield a warning and a fresh-session offer.
                    yield _sse_frame({
                        "type": "session-offer",
                        "turn": turn,
                        "message": (
                            "The model's context limit was reached and your reply was cut short. "
                            "Nothing you said was lost -- here are the answers you already gave, "
                            "and the last proposal the model produced before it ran out of room:"
                        ),
                        "answers": _extract_answers_from_transcript(transcript(sid)),
                        "last_request": meta.get("feature", ""),
                        "offer": "start a fresh session seeded with this request and the answers so far",
                    })
                    continue
                # Track token usage from model responses
                if isinstance(frame, dict):
                    pec = frame.get("prompt_eval_count")
                    ec = frame.get("eval_count")
                    if pec is not None:
                        meta["prompt_eval_count"] = meta.get("prompt_eval_count", 0) + int(pec)
                    if ec is not None:
                        meta["eval_count"] = meta.get("eval_count", 0) + int(ec)
                    if pec is not None or ec is not None:
                        save_meta(slug, meta, root)
                yield line + "\n"
    except Exception as e:
        if terminal_sent:
            return
        terminal_sent = True
        if _is_timeout(e):
            message_text = f"model turn timed out after {TURN_TIME_LIMIT_S} s"
        else:
            message_text = f"model call failed: {e}"
        yield _sse_frame({"type": "error", "turn": turn, "message": message_text, "retryable": True})
        return
    
    # Check if we received any content (empty stream)
    if not content_seen and not failed_seen:
        yield _sse_frame({
            "type": "error",
            "turn": turn,
            "message": empty_reply_message(meta),
            "retryable": False
        })


def retry_session(slug: str, sid: str, root: Path | None = None) -> dict:
    """Check if a session can be retried. Returns the last round info and clears the failed state.
    
    When the session has no rounds (no failed state or no last_round), restarts the session
    from the beginning and returns the new session meta.
    """
    meta = load_meta(slug, sid, root)
    failed = meta.get("failed")
    if not failed:
        # No failed state: restart the session from the beginning
        return _restart_session(slug, sid, root)
    last_round = failed.get("last_round")
    if not last_round:
        # No last round: restart the session from the beginning
        return _restart_session(slug, sid, root)
    # Clear the failed state
    meta.pop("failed", None)
    save_meta(slug, meta, root)
    return {"session_id": sid, "round": last_round}


def _restart_session(slug: str, sid: str, root: Path | None = None) -> dict:
    """Restart a session from the beginning. Returns the new session meta."""
    # Get the original node from the current meta
    current_meta = load_meta(slug, sid, root)
    node = current_meta.get("node", "feature")
    account = current_meta.get("account")
    
    # Start a new session with the same parameters
    new_meta = start(slug, node=node, account=account, root=root)
    
    # Return a result indicating the session was restarted
    return {
        "session_id": new_meta["id"],
        "restarted": True,
        "message": "Session restarted from the beginning"
    }


TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _parse_proposal_block(body: str) -> tuple[dict | None, bool, str | None]:
    """Parse one checklist-diff body -> (proposal, repaired, error). One repair only: trim, then drop trailing commas before } or ]."""
    try:
        raw, repaired = json.loads(body), False
    except ValueError as e:
        try:
            raw, repaired = json.loads(TRAILING_COMMA_RE.sub(r"\1", body.strip())), True
        except ValueError:
            return None, False, f"the checklist-diff block is not valid JSON: {e}"
    if not isinstance(raw, dict) or not isinstance(raw.get("ops"), list) or not raw["ops"]:
        return None, repaired, "the checklist-diff block has no ops"
    return raw, repaired, None


def extract_proposal(text: str) -> dict:
    """The newest checklist-diff block in a model reply that parses, as {"ops": [...]}. The newest block is tried first (with one repair); if it does not parse, the newest older block that does is used and the result carries a "warning". Raises GrillError when no block parses."""
    blocks = PROPOSAL_RE.findall(text or "")
    if not blocks:
        raise GrillError("no checklist-diff block found")
    newest = len(blocks) - 1
    first_error = None
    for i in range(newest, -1, -1):
        proposal, repaired, error = _parse_proposal_block(blocks[i])
        if proposal is None:
            first_error = first_error or error
            continue
        notes = []
        if i != newest:
            notes.append(f"newest checklist-diff block (index {newest}) did not parse; used block {i}")
        if repaired:
            notes.append(f"block {i} needed a repair (trailing comma) to parse")
        if notes:
            proposal["warning"] = "; ".join(notes)
        return proposal
    raise GrillError(f"{first_error} (blocks found: {len(blocks)}, none parses)")


def _norm_title(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def retarget_item_proposal(proposal: dict, slug: str, node: str, root: Path | None = None) -> dict:
    """A Grill about ONE item changes that item. When its proposal 'adds' an item whose title equals the grilled item's title (the model copying the item
    instead of editing it), that op becomes a change of the grilled item, so applying it cannot leave two copies of the same work. An add with any other
    title stays an add. Feature-level sessions (node 'feature') are left alone. Returns the proposal (changed in place) and notes what it did."""
    if not node or node == "feature" or not isinstance(proposal.get("ops"), list):
        return proposal
    try:
        entries = checklist.parse(store.read_file(slug, "checklist.md", root))
        item = next(i for i in checklist.items(entries) if i["id"] == node)
    except (store.StoreError, StopIteration):
        return proposal
    wanted = _norm_title(item["title"])
    changed = []
    for n, op in enumerate(proposal["ops"]):
        if isinstance(op, dict) and op.get("op") == "add" and _norm_title(op.get("title")) == wanted:
            proposal["ops"][n] = {"op": "change", "id": node, **{k: v for k, v in op.items() if k not in ("op", "id")}}
            changed.append(n + 1)
    if changed:
        note = f"op {', '.join(map(str, changed))} added a copy of {node}; it is shown as a change of {node}"
        proposal["warning"] = (proposal["warning"] + "; " + note) if proposal.get("warning") else note
    return proposal


def proposal_from_session(slug: str, sid: str, root: Path | None = None) -> dict:
    """The newest checklist-diff proposal in this grill session's conversation."""
    meta = load_meta(slug, sid, root)
    for e in reversed(transcript(sid)):
        if e.get("role") == "assistant" and not e.get("marker"):
            text = e.get("display_text") or e.get("text") or ""
            if PROPOSAL_RE.search(text):
                return retarget_item_proposal(extract_proposal(text), slug, str(meta.get("node") or "feature"), root)
    for e in reversed(transcript(sid)):
        if e.get("role") == "assistant" and not e.get("marker"):
            tag = _other_tagged_ops_block(e.get("display_text") or e.get("text") or "")
            if tag is not None:
                raise GrillError(f"found a {tag or 'untagged'} block with ops, but the page reads only blocks tagged checklist-diff: ask the model to re-send it with that tag")
    raise GrillError("no checklist-diff proposal in this conversation yet")


def proposal_rounds_from_session(slug: str, sid: str, root: Path | None = None) -> dict:
    """Every checklist-diff proposal in this grill session, one entry per round, in forward order. A round whose block fails to parse adds a warning naming that round; the other rounds are kept. Operations are keyed by (round, position), never merged by title, and FF ids run forward over all rounds."""
    meta = load_meta(slug, sid, root)
    node = str(meta.get("node") or "feature")
    rounds: list[dict] = []
    warnings: list[dict] = []
    round_no = 0
    next_id = 0
    for e in transcript(sid):
        if e.get("role") != "assistant" or e.get("marker"):
            continue
        round_no += 1
        text = e.get("display_text") or e.get("text") or ""
        if not PROPOSAL_RE.search(text):
            continue
        try:
            proposal = retarget_item_proposal(extract_proposal(text), slug, node, root)
        except GrillError as err:
            warnings.append({"round": round_no, "message": f"round {round_no} was not read: {err}"})
            continue
        if proposal.get("warning"):
            warnings.append({"round": round_no, "message": str(proposal["warning"])})
        operations = []
        for position, op in enumerate(proposal["ops"], start=1):
            next_id += 1
            operations.append({"id": f"FF-{next_id}", "round": round_no, "position": position, "title": op.get("title") if isinstance(op, dict) else None, "kind": op.get("op") if isinstance(op, dict) else None})
        rounds.append({"round": round_no, "operations": operations})
    return {"rounds": rounds, "warnings": warnings}


OTHER_FENCE_RE = re.compile(r"```([A-Za-z0-9_-]*)[ \t]*\n(.*?)\n[ \t]*```", re.S)


def _other_tagged_ops_block(text: str):
    """The tag of the newest fenced block (the caller has already found no checklist-diff block) that parses to an object with a non-empty ops list, else None."""
    for tag, body in reversed(OTHER_FENCE_RE.findall(text or "")):
        try:
            obj = json.loads(body)
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("ops"), list) and obj["ops"]:
            return tag
    return None


def transcript(sid: str) -> list[dict]:
    return _call("GET", f"/api/chat/{sid}").get("transcript") or []


# ---- compaction ------------------------------------------------------------------------------------------

def _estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars per token, minimum 1."""
    return max(1, len(text) // 4)


def _session_token_usage(session: dict, transcript: list[dict]) -> int:
    """Estimated total tokens consumed by this session (prompt + eval counts already tracked)."""
    return session.get("prompt_eval_count", 0) + session.get("eval_count", 0)


def _summarize_proposal(entry: dict) -> str:
    """Collapse an assistant entry's proposal into a compact one-line summary."""
    text = entry.get("display_text") or entry.get("text") or ""
    blocks = PROPOSAL_RE.findall(text)
    if not blocks:
        return ""
    try:
        proposal = json.loads(blocks[-1])
    except ValueError:
        return ""
    ops = proposal.get("ops", [])
    summaries = []
    for op in ops:
        op_type = op.get("type", "")
        path = op.get("path", "")
        if op_type == "create_file":
            summaries.append(f"+{path}")
        elif op_type == "delete_file":
            summaries.append(f"-{path}")
        elif op_type == "update_file":
            summaries.append(f"~{path}")
        elif op_type == "add_checklist_item":
            summaries.append(f"☐ {op.get('item', '').strip()[:60]}")
        elif op_type == "remove_checklist_item":
            summaries.append(f"☒ {op.get('item', '').strip()[:60]}")
    return ", ".join(summaries) if summaries else ""


def compact_session(session: dict) -> dict:
    """Return a compacted view of the session: keep the original request, all answered decisions,
    and the last proposal; drop file dumps and intermediate questions.

    The returned dict has the same shape as a session meta plus a ``compacted_transcript`` key
    containing the trimmed conversation history.
    """
    transcript = session.get("transcript", [])
    compacted = []
    last_proposal_idx = -1

    for i, entry in enumerate(transcript):
        role = entry.get("role")
        # Keep the original request (first user message -- the seed)
        if i == 0 and role == "user":
            compacted.append(entry)
            continue
        # Keep all assistant entries that contain a proposal (answer/decision)
        if role == "assistant":
            text = entry.get("display_text") or entry.get("text") or ""
            if PROPOSAL_RE.search(text):
                last_proposal_idx = len(compacted)
                summary = _summarize_proposal(entry)
                compacted.append({
                    "role": "assistant",
                    "summary": summary or "proposal",
                    "marker": entry.get("marker"),
                })
                continue
        # Keep user entries that are marked as decisions/answers (not intermediate questions)
        if role == "user" and entry.get("marker"):
            compacted.append({
                "role": "user",
                "summary": (entry.get("display_text") or entry.get("text") or "")[:200],
            })
            continue
        # Drop everything else: file dumps, intermediate questions, etc.

    # If we never saw a proposal, keep the full transcript as-is (don't discard everything)
    if last_proposal_idx < 0:
        compacted = list(transcript)

    result = dict(session)
    result["compacted_transcript"] = compacted
    result["compacted"] = True
    return result


def would_exceed_ctx(session: dict, transcript: list[dict]) -> bool:
    """True when the current session's token usage plus an estimated cost for the pending
    transcript would exceed ``num_ctx`` (49152). Used to decide whether to compact before
    sending the next turn."""
    current_usage = _session_token_usage(session, transcript)
    if current_usage >= num_ctx:
        return True
    estimated_pending = sum(_estimate_tokens((e.get("display_text") or e.get("text") or "").strip())
                           for e in transcript)
    # Add a safety margin: trigger compaction when we'd be within 20% of the limit
    return (current_usage + estimated_pending) > int(num_ctx * 0.8)


# ---- saving ----------------------------------------------------------------------------------------------

def _extract_answers_from_transcript(transcript: list[dict]) -> list[dict]:
    """Pull the owner's answered decisions out of a transcript for a fresh-session seed.
    
    Returns a list of {role, text} entries that represent the owner's substantive answers
    (not the initial request, not intermediate questions). Preserves the request too so the
    fresh session knows what it is continuing.
    """
    out = []
    for entry in transcript:
        role = entry.get("role")
        text = (entry.get("display_text") or entry.get("text") or "").strip()
        if not text:
            continue
        if role == "user":
            # Keep the original request (first user message) and any marked decisions
            if entry.get("marker") or not out:
                out.append({"role": "user", "text": text})
        elif role == "assistant":
            # Keep assistant messages that contain a proposal (the last one is most useful)
            if PROPOSAL_RE.search(text):
                out = [e for e in out if e.get("role") != "assistant"]  # drop earlier proposals
                out.append({"role": "assistant", "text": text})
    return out


def format_transcript(entries: list[dict]) -> str:
    """Question and answer blocks. The seed (the first user message) and marker rows are left out; the owner's answers stay verbatim."""
    out, seen_seed = [], False
    for e in entries:
        if e.get("marker") or e.get("role") not in ("user", "assistant"):
            continue
        text = BOOKKEEPING_RE.sub("", e.get("display_text") or e.get("text") or "").strip()
        if not text:
            continue
        if e["role"] == "user" and not seen_seed:
            seen_seed = True
            continue
        if e["role"] == "user":
            # An answer an operator session typed carries the label '(Operator session...' and is saved as the operator's, never as the owner's.
            out.append(("**Operator (not the owner):**\n\n" if text.startswith("(Operator session") else "**Owner:**\n\n") + text)
        elif seen_seed:
            out.append("**Grill:**\n\n" + text)
    return "\n\n---\n\n".join(out)


def save_to_interview(slug: str, sid: str, root: Path | None = None) -> dict:
    meta = load_meta(slug, sid, root)
    body = format_transcript(transcript(sid))
    if not body:
        raise GrillError("nothing to save yet")
    current = store.read_file(slug, "interview.md", root).replace("_Not started._", "").rstrip()
    block = f"\n\n## Session {time.strftime('%Y-%m-%d %H:%M')} ({meta['node']}, chat {sid})\n\n{body}\n"
    store.write_file(slug, "interview.md", current + block, root)
    meta["saved"] = True
    save_meta(slug, meta, root)
    return {"path": "interview.md", "words": len(body.split())}


def end(slug: str, sid: str, root: Path | None = None) -> dict:
    meta = load_meta(slug, sid, root)
    try:
        _call("POST", f"/api/chat/{sid}/close")
    except GrillError:
        pass
    meta["ended"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    save_meta(slug, meta, root)
    return meta
