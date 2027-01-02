"""Feature Forge HTTP API (Flask, 127.0.0.1:7466). All persistence goes through server.core.store.

Routes: GET / (the single-page UI), GET /api/health, GET|POST /api/features, GET /api/features/<slug>/tree,
GET|PUT /api/features/<slug>/file?path=, GET /api/features/<slug>/render?path=, GET /api/search?q=, GET /api/features/similar?title=&text=&repo=,
GET /api/repos, GET /api/repos/unregistered, GET|POST /api/features/<slug>/repo, GET /api/features/<slug>/checklist, POST .../checklist/preview|apply,
POST /api/features/<slug>/checklist/<id>/file|flag|adopt, POST /api/features/<slug>/sync, POST /api/features/<slug>/prior-art/search, POST /prior-art/license-override, POST /api/feature-search/all-filtered,
GET /api/feature-search and /api/feature-search/events (server-sent events), GET /api/repos/plan?name=, POST /api/repos/create, GET /api/views/board, GET /api/views/repos, GET /api/features/<slug>/graph.svg, POST /api/grill/<slug>/<sid>/proposal, and the grill routes: POST /api/grill/start,
GET /api/grill/<slug>/sessions, POST /api/grill/<slug>/<sid>/begin|message (server-sent events), /save and /end.
No timers and no polling: every response is computed when asked.
"""
from __future__ import annotations

from datetime import datetime
import json
import logging
import os
import posixpath
import re
import sys
import urllib.request
from pathlib import Path

import markdown as md
from flask import Flask, Response, abort, g, jsonify, request, send_from_directory, stream_with_context

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.core import adopt_cases, checklist, checklist_deps, checklist_guard, checkoff, courtesy_star, failure_states, feature_search_runner, filing, goal_tags, grill, grill_rounds, order_sync, pins as pins_mod, prior_art_panel, prior_art_proposals, license_overrides, proposals, proposal_resolve, order_moves, rank_push, refile, repo_create, search_utils, stall, startup_sync, status, store, views  # noqa: E402
from server.core.grill_rounds import GrillRoundError
from server.core.derive_steps import _STEP_DEFS, derive_steps  # noqa: E402
from server.merge_trigger import MergeSweepTrigger  # noqa: E402
from server.routes.rank_changes import bp as rank_changes_bp  # noqa: E402

HREF_RE = re.compile(r'href="(?![a-z][a-z0-9+.-]*:|/|#)([^"#]+\.md)"', re.I)
WEB_DIR = Path(__file__).resolve().parents[1] / "web"
SNIPPET = 60
SEARCH_CAP = 200
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


def _md_files(slug: str, root: Path | None) -> list[Path]:
    base = store.feature_dir(slug, root)
    return sorted(p for p in base.rglob("*.md") if not any(part.startswith(".") for part in p.relative_to(base).parts))


def _rewrite_links(html: str, rel: str) -> str:
    """Turn relative .md links into href="#" data-md="<path inside the feature>" so the UI can open them."""
    def fix(m: re.Match) -> str:
        target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), m.group(1)))
        if target.startswith(".."):
            return 'href="#"'
        return f'href="#" data-md="{target}"'
    return HREF_RE.sub(fix, html)


def _set_repo_line(text: str, name: str) -> str:
    """Put 'repo: <name>' into request.md: replace the existing line, or add one under the first heading."""
    if re.search(r"^repo:\s*\S+\s*$", text, re.M | re.I):
        return re.sub(r"^repo:\s*\S+\s*$", f"repo: {name}", text, count=1, flags=re.M | re.I)
    lines = text.split("\n")
    at = 1 if lines and lines[0].startswith("#") else 0
    return "\n".join(lines[:at] + ["", f"repo: {name}"] + lines[at:])


def _repo_steps(out: dict):
    """The repo-setup steps for the repo page, derived by server/core/derive_steps.py on this request.

    Returns (steps, status, stepsError). With no repo chosen there is nothing to set up. A failure is logged and reported as
    stepsError, so the page shows 'Steps unavailable, reload' and no create control."""
    name = out.get("name")
    if not name:
        return [], "no-repo", False
    try:
        remaining = derive_steps(
            folderExists=bool(out.get("exists")),
            registered=name in repo_create._registered_names(),
            hasPipelineFolder=(repo_create._paths(name, None)["pipeline"] / "task-domains.json").is_file(),
        )
    except Exception:  # noqa: BLE001 - reported to the page; the page still renders
        logging.getLogger(__name__).exception("derive_steps failed for repo %s", name)
        return None, "unknown", True
    left = {s["id"] for s in remaining}
    steps = [{"id": sid, "label": label, "done": sid not in left} for sid, label in _STEP_DEFS]
    return steps, ("steps-remain" if remaining else "complete"), False


CRITICAL_CAP = 5
CRITICAL_TIMEOUT = 2  # seconds


def _fetch_dashboard_critical():
    """The dashboard's critical list (GET <dashboard>/api/critical): up to five {type, id} items.
    Raises on any failure (connection error, timeout, non-2xx, unparseable body); the route turns that into a 503."""
    url = filing.AM_URL.rstrip("/") + "/api/critical"
    with urllib.request.urlopen(url, timeout=CRITICAL_TIMEOUT) as r:
        status = getattr(r, "status", 200)
        if not (200 <= status < 300):
            raise OSError(f"dashboard answered {status}")
        data = json.loads(r.read().decode("utf-8"))
    rows = data.get("items") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError("dashboard critical list is not a list")
    return [i for i in rows if isinstance(i, dict)][:CRITICAL_CAP]


def _sse(gen) -> Response:
    return Response(stream_with_context(gen), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def create_app(root: Path | None = None) -> Flask:
    app = Flask(__name__)
    app.config["FEATURE_ROOT"] = root
    app.register_blueprint(rank_changes_bp)

    def froot() -> Path | None:
        return app.config["FEATURE_ROOT"]

    # One trigger per app: its ledger baselines are kept in memory for this app only (server/merge_trigger.py).
    merge_trigger = MergeSweepTrigger()

    def merge_sweep():
        # The same sweep POST /api/features/sweep runs, with dryRun false, and it logs what it ticked. The POST route is unchanged.
        result = checkoff.sweep(froot(), dry_run=False)
        ticked = result.get("ticked") or []
        app.logger.info("merge-triggered sweep ticked %d item(s): %s", len(ticked),
                        ", ".join("%s:%s" % (t.get("slug"), t.get("item")) for t in ticked[:20]))
        return result

    # A Done feature leaves features/order.json and a Done feature with new work re-enters at the bottom (server/core/order_sync.py). Done is derived
    # from the checklist, and ticks change in many routes (sync, mark-done, items, apply, refile ...), so every write request that can change a
    # checklist is wrapped: status before, status after, fix the order and push ranks only when something moved. The reorder routes are left alone
    # (the owner placing a feature is not a status change). A failure here is logged and never changes the answer of the request.
    @app.before_request
    def _order_before():
        g.order_before = None
        path = request.path
        if (request.method in ("POST", "PUT", "DELETE") and path.startswith(("/api/features", "/api/sync-all")) and not path.startswith("/api/features/order")
                and not path.endswith(("/message", "/begin"))):
            try:
                g.order_before = order_sync.snapshot(froot(), (request.view_args or {}).get("slug"))
            except Exception:  # noqa: BLE001 - the request itself still runs
                app.logger.exception("order_sync snapshot failed")

    @app.after_request
    def _order_after(resp):
        before = getattr(g, "order_before", None)
        if before is not None and resp.status_code < 400:
            try:
                order_sync.reconcile(froot(), before)
            except Exception:  # noqa: BLE001 - recorded in the log; the next reorder push or the cleanup script redoes it
                app.logger.exception("order_sync reconcile failed")
        return resp

    @app.errorhandler(store.StoreError)
    def store_error(e: store.StoreError):
        return jsonify({"error": str(e)}), (404 if str(e).startswith("no such") else 400)

    @app.errorhandler(checklist.ChecklistError)
    def checklist_error(e: checklist.ChecklistError):
        return jsonify({"error": str(e)}), 400

    @app.errorhandler(filing.FilingError)
    def filing_error(e: filing.FilingError):
        msg = str(e)
        code = 409 if isinstance(e, filing.AdoptConflict) else 404 if msg.startswith("no such") else 502 if msg.startswith("Agent Manager did not accept") else 400
        return jsonify({"error": msg}), code

    @app.errorhandler(repo_create.RepoCreateError)
    def repo_create_error(e: repo_create.RepoCreateError):
        return jsonify({"error": str(e)}), 400

    @app.errorhandler(filing.NotRegisteredError)
    def not_registered_error(e: filing.NotRegisteredError):
        return jsonify({"code": "not-registered", "repo": e.repo, "steps": repo_create.plan(e.repo), "error": str(e)}), 409

    @app.errorhandler(grill.GrillError)
    def grill_error(e: grill.GrillError):
        msg = str(e)
        code = 502 if msg.startswith("chat plugin unavailable") else 404 if msg.startswith("no such") else 400
        return jsonify({"error": msg}), code

    @app.errorhandler(GrillRoundError)
    def grill_round_error(e: GrillRoundError):
        return jsonify({"error": str(e)}), 400

    @app.errorhandler(store.DuplicateFeatureError)
    def duplicate_feature_error(e: store.DuplicateFeatureError):
        return jsonify({"error": f'A feature titled "{e.title}" already exists.'}), 409

    @app.get("/")
    def index():
        return send_from_directory(WEB_DIR, "index.html")

    @app.get("/<path:filename>")
    def static_file(filename):
        # Only the .js/.css files in web/ are served; dotfiles, other types, and anything
        # send_from_directory's safe_join rejects (traversal) return 404.
        parts = filename.split("/")
        if "\\" in filename or any(part == "" or part.startswith(".") for part in parts):
            abort(404)
        if not filename.endswith((".js", ".css")):
            abort(404)
        return send_from_directory(WEB_DIR, filename)

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True})                    # this exact answer is a contract (tests/test_app.py, the dashboard's health probe)

    @app.get("/api/critical")
    def critical_read():
        """The dashboard's critical list, read-only: {items, dashboard_url} with 200, or {error: 'dashboard unavailable'} with 503.
        This route sets and clears nothing."""
        try:
            items = _fetch_dashboard_critical()
        except Exception:  # noqa: BLE001 - any failure of the dashboard read is reported as unavailable
            app.logger.warning("critical read: dashboard unavailable", exc_info=True)
            return jsonify({"error": "dashboard unavailable"}), 503
        return jsonify({"items": items, "dashboard_url": filing.AM_URL})

    @app.get("/api/startup-sync")
    def startup_sync_state():
        """Whether the once-per-start tick of merged items is still running: {state, startedAt, finishedAt, error} (server/core/startup_sync.py)."""
        return jsonify(startup_sync.status())

    @app.get("/api/features")
    def features():
        # Each feature with open work carries its stall colour (server/core/stall.py): one queue index per request, no timer.
        # ?status=Done answers only the Done features, newest completion first (store.done_features).
        # A pipeline merge appends a row to each project's push ledger: the sweep runs once for the burst before the rows are read, so the
        # Done count already has the ticks. A registry that cannot be read is logged and the GET still answers.
        try:
            projects = [p.get("repoRoot") for p in filing.all_projects() if isinstance(p.get("repoRoot"), str)]
        except filing.FilingError:
            app.logger.exception("merge trigger: project registry unreadable")
            projects = []
        merge_trigger.check_and_sweep(projects, merge_sweep)
        rows = store.done_features(froot()) if request.args.get("status") == "Done" else store.list_features(froot())
        return jsonify(stall.annotate(rows, froot()))

    @app.post("/api/features")
    def new_feature():
        body = request.get_json(silent=True) or {}
        tags = body.get("tags")
        if tags is not None and not isinstance(tags, list):
            return jsonify({"error": "tags must be a list"}), 400
        try:
            slug = store.create_feature(body.get("title", ""), body.get("request", body.get("request_text", "")), froot(),
                                       tags=tags, checked_for_duplicates=body.get("checked_for_duplicates"))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"slug": slug}), 201

    @app.get("/api/tags")
    def get_tags():
        return jsonify(store.all_tags(froot()))

    @app.put("/api/features/<slug>/tags")
    def put_tags(slug):
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or "tags" not in body or not isinstance(body["tags"], list):
            return jsonify({"error": "body must be JSON with a tags list"}), 400
        try:
            tags = store.normalise_tags(body["tags"])
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        store.set_tags(slug, tags, froot())
        return jsonify(tags)

    @app.get("/api/features/<slug>/goals")
    def get_goals(slug):
        """{tags, by} from the goals: line of request.md (server/core/goal_tags.py); an unknown slug is 404 via the store handler."""
        return jsonify(goal_tags.get_goals(slug, froot()))

    @app.post("/api/features/<slug>/goals")
    def post_goals(slug):
        """Body {tags: ['G-2'], by: 'owner'|'proposed'}: 400 bad body/unknown id/unreadable goals page, 409 proposed over owner tags."""
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"error": "body must be JSON with tags and by"}), 400
        try:
            return jsonify(goal_tags.set_goals(slug, body.get("tags"), body.get("by"), froot()))
        except goal_tags.OwnerSetError as e:
            return jsonify({"error": str(e)}), 409
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    @app.get("/api/features/<slug>/tree")
    def tree(slug):
        base = store.feature_dir(slug, froot())
        return jsonify([{"path": p.relative_to(base).as_posix(), "words": len(p.read_text(encoding="utf-8").split())}
                        for p in _md_files(slug, froot()) if p.relative_to(base).as_posix() != "plan.md"])   # no plan tab (owner 2026-12-15)

    @app.get("/api/features/<slug>/file")
    def get_file(slug):
        rel = request.args.get("path", "")
        return jsonify({"path": rel, "text": store.read_file(slug, rel, froot())})

    @app.put("/api/features/<slug>/file")
    def put_file(slug):
        rel = request.args.get("path", "")
        body = request.get_json(silent=True) or {}
        if not isinstance(body.get("text"), str):
            return jsonify({"error": "body must be JSON with a text string"}), 400
        if rel == "checklist.md" and body.get("dropTaskLinks") is not True:
            try:
                lost = checklist_guard.lost_task_links(store.read_file(slug, rel, froot()), body["text"])
            except store.StoreError:
                lost = []
            if lost:        # the editor text predates the server's task stamps: saving it would make filed items read as unfiled and file twice
                return jsonify({"error": "Not saved: this text would remove the task link of " + ", ".join(lost[:6]) + (" and more" if len(lost) > 6 else "")
                                + ". Reload the file and edit it again.", "lost": lost}), 409
        store.write_file(slug, rel, body["text"], froot())
        return jsonify({"ok": True, "path": rel})

    @app.get("/api/features/<slug>/render")
    def render(slug):
        rel = request.args.get("path", "")
        text = store.read_file(slug, rel, froot())
        html = md.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
        return jsonify({"path": rel, "html": _rewrite_links(html, rel)})

    @app.get("/api/search")
    def search():
        """Two modes. A query in double quotes, or a single word, is an exact substring search over every .md file (mode 'exact',
        one hit per file, as before). An unquoted query of two or more words (search_utils.extract_words) is a word search
        (mode 'words'): features where every word appears in the title, request or checklist item titles, in any order, ranked by
        how many words hit the title and checklist item titles (store.search_features). Every hit carries 'mode'."""
        raw = request.args.get("q", "").strip()
        quoted = len(raw) >= 2 and raw.startswith('"') and raw.endswith('"')
        words = [] if quoted else search_utils.extract_words(raw)
        if len(words) > 1:
            hits = []
            for h in store.search_features(froot(), words)[:SEARCH_CAP]:
                try:
                    text = store.read_file(h["slug"], "request.md", froot())
                except store.StoreError:
                    text = ""
                low = text.lower()
                i = next((low.find(w.lower()) for w in words if low.find(w.lower()) >= 0), -1)
                snip = text[max(0, i - SNIPPET): i + SNIPPET].replace("\n", " ") if i >= 0 else h["title"]
                hits.append({"slug": h["slug"], "path": "request.md", "snippet": snip, "mode": "words",
                             "words_matched": h["words_matched"], "title_hits": h["title_hits"], "checklist_hits": h["checklist_hits"]})
            return jsonify(hits)
        q = (raw[1:-1] if quoted else raw).strip().lower()
        if not q:
            return jsonify([])
        hits: list[dict] = []
        # Entries whose slug or title holds the query come first (instant, from the list in memory): the slug 'a-b-c' is found by 'a-b-c' or 'a b c'.
        q_name = q.replace("-", " ")
        for f in store.list_features(froot()):
            name = (f["title"] + " " + f["slug"].replace("-", " ")).lower()
            if q in name or q_name in name:
                hits.append({"slug": f["slug"], "path": "request.md", "snippet": f["title"], "mode": "name", "words_matched": 1})
        for f in store.list_features(froot()):
            base = store.feature_dir(f["slug"], froot())
            for p in _md_files(f["slug"], froot()):
                text = p.read_text(encoding="utf-8")
                i = text.lower().find(q)
                if i >= 0:
                    snip = text[max(0, i - SNIPPET): i + len(q) + SNIPPET].replace("\n", " ")
                    hits.append({"slug": f["slug"], "path": p.relative_to(base).as_posix(), "snippet": snip, "mode": "exact",
                                 "words_matched": 1})
                    if len(hits) >= SEARCH_CAP:
                        return jsonify(hits)
        return jsonify(hits)

    @app.get("/api/features/similar")
    def similar():
        # Features that share words with a proposed title and request text (store.get_similar_features), plus, when a repo is
        # given or 'repo: <name>' is a line of the text, that repo's open pipeline tasks (filing.list_open_tasks).
        title = request.args.get("title", "").strip()
        text = request.args.get("text", "")
        repo = request.args.get("repo", "").strip()
        line = re.search(r"^repo:\s*(\S+)\s*$", text, re.M | re.I)
        if line:
            repo = repo or line.group(1)
            text = re.sub(r"^repo:\s*\S+\s*$", "", text, flags=re.M | re.I)
        out = {"features": store.get_similar_features(title, text, froot())}
        if repo:
            out["tasks"] = filing.list_open_tasks(repo)
        return jsonify(out)

    @app.get("/api/features/<slug>/checklist")
    def get_checklist(slug):
        entries = checklist.parse(store.read_file(slug, "checklist.md", froot()))
        unfiled = [i for i in checklist.items(entries) if not i["ticked"] and not checklist.is_locked(i)]
        sized = dict(zip((i["id"] for i in unfiled), filing.size_warnings(
            slug, [{"title": i["title"], "body": "\n".join(i["body"])} for i in unfiled], froot())))
        return jsonify([{"sizeLint": sized.get(i["id"], []),
                         "id": i["id"], "title": i["title"], "ticked": i["ticked"], "locked": checklist.is_locked(i), "held": checklist.is_held(i), "heldLine": checklist.held_line(i), "milestone": checklist.milestone(i),
                         "waitsFor": filing.waits_line(filing.open_foreign_prereqs(slug, {x["id"]: x for x in checklist.items(entries)}, i, None, froot())) if not i["ticked"] and not checklist.is_locked(i) else "",
                         "deps": checklist._deps(i), "body": "\n".join(checklist.plain_body(i)), "meta": i["meta"],
                         "pieces": checklist.pieces(i), "pieceDone": sum(p["ticked"] for p in checklist.pieces(i)),
                         "pieceTotal": len(checklist.pieces(i)),
                         "pieceUnfiled": sum(1 for p in checklist.pieces(i) if not p["ticked"] and not p["meta"].get("task")),
                         "lint": filing.lint(i["title"] + "\n" + "\n".join(i["body"])),
                         "failureLint": [] if i["ticked"] or checklist.is_locked(i) else failure_states.lint(checklist.plain_body(i))}
                        for i in checklist.items(entries)])

    runners: dict = {}

    def searches() -> feature_search_runner.Runner:
        if froot() not in runners:
            runners[froot()] = feature_search_runner.Runner(froot())
        return runners[froot()]

    app.extensions["feature_searches"] = searches

    @app.errorhandler(feature_search_runner.SearchRefused)
    def search_refused(e: feature_search_runner.SearchRefused):
        return jsonify({"error": str(e)}), e.code

    @app.get("/api/features/<slug>/prior-art")
    def get_prior_art(slug):
        """The Prior art panel: search state, use/adapt results with their recorded answers, the first learn/ignore rows."""
        return jsonify({**prior_art_panel.panel(store.feature_dir(slug, froot())), "run": searches().status(slug)})

    @app.post("/prior-art/license-override")
    def post_license_override():
        """Owner sets a license override for one prior-art result: {slug, url, label, reason} -> the saved row."""
        body = request.get_json(silent=True) or {}
        slug, url, label, reason = body.get("slug"), body.get("url"), body.get("label"), body.get("reason")
        if not isinstance(slug, str) or not slug.strip():
            return jsonify({"error": "slug is required"}), 400
        if not isinstance(url, str) or not url.strip():
            return jsonify({"error": "url is required"}), 400
        if not isinstance(label, str) or label not in license_overrides.VALID_LABELS:
            return jsonify({"error": f"label must be one of {sorted(license_overrides.VALID_LABELS)!r}"}), 400
        if not isinstance(reason, str) or not reason.strip():
            return jsonify({"error": "reason is required"}), 400
        feature_dir = store.feature_dir(slug, froot())
        url = url.strip()
        try:
            license_overrides.write_override(feature_dir, url, label, reason)
            row = license_overrides.read_overrides(feature_dir).get(url)
        except Exception:  # noqa: BLE001 - any write failure is a 500, never a success
            app.logger.exception("license override write failed for %s", slug)
            return jsonify({"error": "could not save the license override"}), 500
        if row is None:
            return jsonify({"error": "could not save the license override"}), 500
        return jsonify({"url": url, **row}), 200

    @app.post("/api/features/<slug>/prior-art/search")
    def search_prior_art(slug):
        """Search now: start the prior-art search for one feature (server/core/feature_search_runner.py)."""
        store.feature_dir(slug, froot())
        return jsonify(searches().start(slug)), 202

    @app.post("/api/feature-search/all-filtered")
    def search_all_filtered():
        """Search all filtered: {"slugs": [...]} (the features the list shows), searched one after another."""
        slugs = (request.get_json(silent=True) or {}).get("slugs")
        if not isinstance(slugs, list) or not slugs or not all(isinstance(s, str) and s for s in slugs):
            return jsonify({"error": "slugs must be a non-empty list of feature slugs"}), 400
        for slug in slugs:
            store.feature_dir(slug, froot())                 # an unknown one refuses the whole request, nothing is started
        return jsonify(searches().start_all(list(dict.fromkeys(slugs)))), 202

    @app.get("/api/feature-search")
    def search_state():
        return jsonify(searches().snapshot())

    @app.get("/api/feature-search/events")
    def search_events():
        """The push channel of the searches: one message now, one on every change, the last one with end: true. ?slug= adds that feature."""
        slug = request.args.get("slug") or None
        if slug:
            store.feature_dir(slug, froot())
        runner = searches()

        def events():
            version, snap = runner.next_snapshot(slug, -1)
            yield f"data: {json.dumps(snap)}\n\n"
            while not snap["end"]:
                version, snap = runner.next_snapshot(slug, version)
                yield f"data: {json.dumps(snap)}\n\n"
        return _sse(events())

    @app.post("/api/features/<slug>/prior-art/answer")
    def answer_prior_art(slug):
        """Record the owner's adopt-or-build answer for one use/adapt result as a labelled case (adopt-cases.jsonl).
        Also stars the repo if the answer is 'adopt' on a use/adapt result (FF-5 courtesy star)."""
        body = request.get_json(silent=True) or {}
        key, answer = body.get("key"), body.get("answer")
        if not isinstance(key, str) or not key or not isinstance(answer, str):
            return jsonify({"error": "body must be JSON with key (the result url) and answer (adopt or build)"}), 400
        reason = body.get("reason") if isinstance(body.get("reason"), str) else ""
        try:
            out = adopt_cases.record_answer(store.feature_dir(slug, froot()), key, answer, reason)
        except adopt_cases.AdoptAnswerError as e:
            return jsonify({"error": str(e)}), 400
        # FF-5: courtesy star the repo if appropriate
        star_result = {}
        try:
            star_result = courtesy_star.courtesy_star(store.feature_dir(slug, froot()), out["case"], courtesy_star.default_runner)
        except Exception:  # noqa: BLE001 - star failure is recorded, not raised
            app.logger.exception("courtesy star failed for %s", slug)
        out["star"] = star_result
        return jsonify(out), (201 if out["created"] else 200)

    @app.get("/api/repos/plan")
    def repo_plan():
        """What creating a new repo would do, step by step. Changes nothing."""
        return jsonify({"steps": repo_create.plan(request.args.get("name", ""), visibility=request.args.get("visibility", "private"))})

    @app.post("/api/repos/create")
    def repo_make():
        """Create the repo: only with {"name": ..., "confirm": true}, which the page sends after the owner has seen the steps."""
        body = request.get_json(silent=True) or {}
        if body.get("confirm") is not True:
            return jsonify({"error": "send confirm: true after showing the steps"}), 400
        return jsonify({"steps": repo_create.create(body.get("name", ""), visibility=body.get("visibility", "private"))})

    @app.get("/api/views/board")
    def view_board():
        return jsonify(views.board(froot(), tags=request.args.get("tags")))

    @app.get("/api/views/repos")
    def view_repos():
        return jsonify(views.by_repo(froot(), tags=request.args.get("tags")))

    @app.get("/api/views/tags")
    def view_tags():
        return jsonify(views.by_tag(froot(), tags=request.args.get("tags")))

    @app.get("/api/features/<slug>/graph.svg")
    def feature_graph(slug):
        return Response(views.graph_svg(slug, froot()), mimetype="image/svg+xml")

    @app.post("/api/features/<slug>/sync")
    def feature_sync(slug):
        """Read the filed items' task states from the project's queue folders and tick the merged ones. Called when a feature is opened or refreshed."""
        return jsonify(status.sync(slug, froot()))

    @app.post("/api/sync-all")
    def sync_all():
        """Tick merged items for every feature on the board. Called on board/library load and once at server start; this endpoint exists so the UI can force a refresh."""
        return jsonify(status.sync_all(froot()))

    @app.post("/api/features/<slug>/checklist/<item_id>/file")
    def checklist_file(slug, item_id):
        accept = (request.get_json(silent=True) or {}).get("acceptLint")
        if accept is not None and not isinstance(accept, bool):
            return jsonify({"error": "acceptLint must be true or false"}), 400
        piece = (request.get_json(silent=True) or {}).get("piece")
        if piece is not None and not isinstance(piece, str):
            return jsonify({"error": "piece must be a piece label such as 4c"}), 400
        with_deps = (request.get_json(silent=True) or {}).get("withDeps")
        if with_deps is not None and not isinstance(with_deps, bool):
            return jsonify({"error": "withDeps must be true or false"}), 400
        if with_deps:
            return jsonify(filing.file_item_with_deps(slug, item_id, bool(accept), froot(), piece))
        return jsonify(filing.file_item(slug, item_id, bool(accept), froot(), piece))

    @app.post("/api/features/<slug>/checklist/<item_id>/refile")
    def checklist_refile(slug, item_id):
        """Refile the unbuilt remainder of a lost-work item, or of one piece ({"piece": "1c"}): new tasks only for work that was not merged."""
        piece = (request.get_json(silent=True) or {}).get("piece")
        if piece is not None and not isinstance(piece, str):
            return jsonify({"error": "piece must be a piece label such as 4c"}), 400
        return jsonify(refile.refile_lost(slug, item_id, froot(), piece or None))

    @app.post("/api/features/<slug>/checklist/<item_id>/adopt")
    def checklist_adopt(slug, item_id):
        """Link an unfiled item to a task that already exists in its repo's pipeline: {"task": "<full task id>"}. No new task record is written."""
        task = (request.get_json(silent=True) or {}).get("task")
        if not isinstance(task, str) or not task.strip():
            return jsonify({"error": "task must be the id of an existing task"}), 400
        return jsonify(filing.adopt_task(slug, item_id, task, froot()))

    @app.post("/api/features/<slug>/checklist/<item_id>/flag")
    def checklist_flag(slug, item_id):
        body = request.get_json(silent=True) or {}
        if not isinstance(body.get("value"), bool):
            return jsonify({"error": "value must be true or false"}), 400
        return jsonify(filing.set_flag(slug, item_id, str(body.get("flag")), body["value"], froot()))

    @app.post("/api/features/<slug>/checklist/<item_id>/release")
    def checklist_release(slug, item_id):
        """Release a held item (a 'Milestone <n>: later' or 'out' line in its body): the line becomes 'Milestone <n>: in' so auto-filing takes it."""
        return jsonify(checklist.release_item(slug, item_id, froot()))

    @app.post("/api/features/<slug>/checklist/<item_id>/carried")
    def checklist_carried(slug, item_id):
        """Mark a filed item, or one piece of it, as carried by hand: {"value": true|false, "piece": "1b" (optional)}. While marked (24 hours) the manager does not file it again."""
        body = request.get_json(silent=True) or {}
        piece = body.get("piece")
        if not isinstance(body.get("value"), bool) or (piece is not None and not isinstance(piece, str)):
            return jsonify({"error": "value must be true or false, and piece a piece label such as 4c"}), 400
        return jsonify({"id": item_id, "piece": piece or None, "meta": checklist.set_carried(slug, item_id, body["value"], froot(), piece=piece)})

    @app.post("/api/features/<slug>/checklist/<item_id>/mark-done")
    def checklist_mark_done(slug, item_id):
        """Tick an open item by hand: {"reason": "...", "ref": "<task id or commit>" (optional)}. The item shows as marked done by hand, never as a merge."""
        body = request.get_json(silent=True) or {}
        piece = body.get("piece")                       # optional: one sub-piece of the item ("1b")
        if piece is not None and not isinstance(piece, str):
            return jsonify({"error": "piece must be text"}), 400
        return jsonify({"id": item_id, "piece": piece or None,
                        "meta": checklist.mark_done(slug, item_id, body.get("reason"), body.get("ref"), froot(), piece=piece)})

    @app.post("/api/features/<slug>/checklist/<item_id>/unmark-done")
    def checklist_unmark_done(slug, item_id):
        """Undo a mark-done: the item is open again. Refused for a tick this control did not make."""
        piece = (request.get_json(silent=True) or {}).get("piece")
        if piece is not None and not isinstance(piece, str):
            return jsonify({"error": "piece must be text"}), 400
        return jsonify({"id": item_id, "piece": piece or None, "meta": checklist.unmark_done(slug, item_id, froot(), piece=piece)})

    @app.post("/api/features/sweep")
    def features_sweep():
        """The check-off sweep over every feature (server/core/checkoff.py). Body {"dryRun": true} (the default) reports what would be ticked and what
        cannot be decided, and writes nothing; {"dryRun": false} ticks the clear cases and reports the same lists."""
        body = request.get_json(silent=True) or {}
        dry = body.get("dryRun", True)
        if not isinstance(dry, bool):
            return jsonify({"error": "dryRun must be true or false"}), 400
        return jsonify(checkoff.sweep(froot(), dry_run=dry))

    @app.get("/api/features/order")
    def features_order_get():
        """The saved order (slugs, top first), each placed feature's rank, and the result of the last push to Agent Manager. A saved slug whose feature
        folder is gone is left out, so a page that posts this list back is never refused for it."""
        known = {row["slug"] for row in store.list_features(froot())}
        order = [s for s in store.read_order(froot()) if s in known]
        return jsonify({"order": order, "ranks": store.placed_ranks(froot()), "rankSync": rank_push.state(froot())})

    @app.post("/api/features/order")
    def features_order_post():
        """Save the owner's order: {"order": [slug, ...]}, top priority first. It REPLACES the saved order; a feature left out is unplaced (no rank).
        Refused, with nothing saved: not a list, an entry that is not text, a repeat, or a slug that is not a feature. Pinned entries are held at
        their pinned position no matter what the caller sent. After a save the ranks are pushed to Agent Manager; a push that fails is only recorded
        (rankSync), it never undoes or blocks the save. "by" (screen, ranking or session) says who moved the entries (server/core/order_moves.py)."""
        body = request.get_json(silent=True)
        order = body.get("order") if isinstance(body, dict) else None
        if not isinstance(order, list) or not all(isinstance(s, str) and s for s in order):
            return jsonify({"error": "order must be a list of feature slugs"}), 400
        twice = next((s for s in order if order.count(s) > 1), None)
        if twice:
            return jsonify({"error": f"order names a feature twice: duplicate slug {twice}"}), 400
        known = {row["slug"] for row in store.list_features(froot())}
        unknown = [s for s in order if s not in known]
        if unknown:
            return jsonify({"error": f"no such feature: {unknown[0]}"}), 400
        # Apply pins: hold pinned entries at their position, drop missing slugs
        final_order = pins_mod.apply_pins(order, froot())
        before = store.read_order(froot())
        store.write_order(froot(), final_order)
        order_moves.record(froot(), before, final_order, body.get("by"))
        sync = rank_push.push(froot())
        return jsonify({"order": store.read_order(froot()), "ranks": store.placed_ranks(froot()), "rankSync": sync, "features": stall.annotate(store.list_features(froot()), froot())})

    @app.post("/api/features/order/push")
    def features_order_push():
        """Retry now: send the saved order's ranks to Agent Manager again and answer the recorded result."""
        return jsonify({"rankSync": rank_push.push(froot())})

    @app.get("/api/pins")
    def pins_get():
        """Return the current pins (slug -> record) or an empty dict.

        On a permission error (pins.json unreadable) returns {"unreadable": true}
        so the UI can show 'pins unreadable' on the list header.
        """
        try:
            pins = pins_mod.load_pins(froot())
        except pins_mod.PinError:
            return jsonify({"unreadable": True, "pins": {}}), 500
        return jsonify({"unreadable": False, "pins": pins})

    @app.post("/api/pins")
    def pins_post():
        """Add or update a pin. Body: {"slug": ..., "position": <int>, "note": ...}.

        Position is required and is the slot the owner types (0-based). The
        order route holds pinned entries at this position no matter what the
        caller sends. Duplicate positions are refused. A slug that no longer
        exists is dropped silently (the order route reports it).
        """
        body = request.get_json(silent=True) or {}
        slug = body.get("slug")
        position = body.get("position")
        note = body.get("note", "")
        if not isinstance(slug, str) or not slug:
            return jsonify({"error": "slug is required"}), 400
        if not isinstance(position, int) or isinstance(position, bool) or position < 0:
            return jsonify({"error": "position must be a non-negative integer"}), 400
        known = {row["slug"] for row in store.list_features(froot())}
        if slug not in known:
            return jsonify({"error": f"no such feature: {slug}"}), 400
        try:
            pin = pins_mod.add_pin(froot(), slug, position, note=note)
        except pins_mod.PinError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify(pin), 201

    @app.post("/api/pins/<slug>/unpin")
    def pins_unpin(slug):
        """Remove the pin for `slug`. Returns {"unpinned": true} or 404 if none."""
        if pins_mod.unpin(froot(), slug):
            return jsonify({"unpinned": True})
        return jsonify({"error": f"no pin for {slug}"}), 404

    @app.post("/api/features/<slug>/checklist/preview")
    def checklist_preview(slug):
        proposal = (request.get_json(silent=True) or {}).get("proposal")
        return jsonify({"results": checklist.preview(slug, proposal, froot())})

    @app.post("/api/features/<slug>/checklist/apply")
    def checklist_apply(slug):
        body = request.get_json(silent=True) or {}
        only = body.get("only")
        if only is not None and not (isinstance(only, list) and all(isinstance(n, int) and not isinstance(n, bool) for n in only)):
            return jsonify({"error": "only must be a list of operation numbers"}), 400
        return jsonify(checklist.apply(slug, body.get("proposal"), only, froot()))

    @app.post("/api/features/<slug>/checklist/number")
    def checklist_number(slug):
        return jsonify(checklist.number_checklist(slug, froot()))

    @app.post("/api/features/<slug>/checklist/items")
    def checklist_add_item(slug):
        body = request.get_json(silent=True) or {}
        title = body.get("title")
        if not isinstance(title, str) or not title.strip():
            return jsonify({"error": "title is required"}), 400
        raw_premium = body.get("premium", False)
        if isinstance(raw_premium, bool):
            premium = raw_premium
        elif isinstance(raw_premium, str) and raw_premium.strip().lower() in ("true", "false"):
            premium = raw_premium.strip().lower() == "true"
        else:
            return jsonify({"error": 'premium must be a boolean or the string "true" or "false"'}), 400
        try:
            deps = checklist_deps.normalize_deps(body.get("deps"))        # the form sends text ("FF-1, FF-3"), API callers a list
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        # Validate deps against existing item IDs BEFORE writing to avoid 500
        try:
            text = store.read_file(slug, "checklist.md", froot())
            entries = checklist.parse(text)
            known_ids = {i["id"] for i in checklist.items(entries) if i.get("id")}
        except store.StoreError:
            known_ids = set()
        unknown = checklist_deps.validate_deps(deps, known_ids)
        if unknown:
            return jsonify({"error": f"unknown dependencies: {', '.join(unknown)}"}), 400
        # Reject self-dependency by computing what the new id would be
        try:
            proposed_id = checklist.next_free_id(checklist.items(checklist.parse(store.read_file(slug, "checklist.md", froot()))))
            if any(d == proposed_id for d in deps):
                return jsonify({"error": "an item cannot depend on itself"}), 400
        except store.StoreError:
            pass  # no checklist yet, self-dep not possible
        try:
            new_id = checklist.add_item(slug=slug, title=title.strip(), body=str(body.get("body", "")),
                                  premium=premium, deps=deps, root=froot(), milestone=body.get("milestone"))
        except ValueError as e:
            msg = str(e) or "the checklist item was refused"
            status = 404 if "not found" in msg.lower() else 400
            return jsonify({"error": msg}), status
        except store.StoreError as e:
            return jsonify({"error": str(e) or "checklist.md could not be written"}), 409
        return jsonify({"id": new_id}), 201

    @app.post("/api/grill/<slug>/<sid>/proposal")
    def grill_proposal(slug, sid):
        proposal = grill.proposal_from_session(slug, sid, froot())
        try:
            preview = checklist.preview(slug, proposal, froot())
        except proposal_resolve.ProposalDependencyError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"proposal": proposal, "preview": preview})

    @app.get("/api/repos")
    def repos():
        registered = repo_create._registered_names()
        return jsonify([{**r, "registered": r.get("name") in registered} for r in grill.repo_index()])

    @app.get("/api/repos/unregistered")
    def repos_unregistered():
        return jsonify(repo_create.unregistered_repos(grill.repos_root()))

    @app.get("/api/features/<slug>/repo")
    def get_repo(slug):
        store.feature_dir(slug, froot())
        out = grill.target_repo(slug, froot())
        # A 'visibility: public' line in request.md only pre-selects the choice on the Create repo panel; nothing is created without the owner's press.
        m = re.search(r"^visibility:\s*(public|private)\s*$", store.read_file(slug, "request.md", froot()), re.M | re.I)
        out["visibility"] = m.group(1).lower() if m else "private"
        out["steps"], out["status"], out["stepsError"] = _repo_steps(out)
        return jsonify(out)

    @app.post("/api/features/<slug>/repo")
    def set_repo(slug):
        """The owner's decision: which repo this feature is built in (an existing one, or the name of a new one)."""
        name = str((request.get_json(silent=True) or {}).get("name", "")).strip()
        if not REPO_NAME_RE.match(name):
            return jsonify({"error": "name must be letters, digits, dots, dashes or underscores"}), 400
        store.write_file(slug, "request.md", _set_repo_line(store.read_file(slug, "request.md", froot()), name), froot())
        return jsonify(grill.target_repo(slug, froot()))

    @app.post("/api/grill/start")
    def grill_start():
        body = request.get_json(silent=True) or {}
        provider = body.get("provider") if body.get("provider") in ("local", "claude") else None      # the owner's override for this session
        return jsonify(grill.start(str(body.get("feature", "")), str(body.get("node") or "feature"), root=froot(), provider=provider)), 201

    @app.get("/api/grill/<slug>/sessions")
    def grill_sessions(slug):
        return jsonify(grill.list_sessions(slug, froot()))

    @app.get("/api/grill/<slug>/<sid>")
    def grill_session(slug, sid):
        """One saved session for the panel to reopen: its record and the chat plugin's transcript (404 no such session, 502 chat plugin down)."""
        meta = grill.load_meta(slug, sid, froot())
        return jsonify({"meta": meta, "transcript": grill.transcript(sid)})

    @app.post("/api/grill/<slug>/<sid>/begin")
    def grill_begin(slug, sid):
        grill.load_meta(slug, sid, froot())
        return _sse(grill.stream_turn(slug, sid, None, froot()))

    @app.post("/api/grill/<slug>/<sid>/message")
    def grill_message(slug, sid):
        text = str((request.get_json(silent=True) or {}).get("message", "")).strip()
        if not text:
            return jsonify({"error": "message is required"}), 400
        meta = grill.load_meta(slug, sid, froot())
        # Check if the session is failed
        if meta.get("failed"):
            failed = meta["failed"]
            signal = failed.get("signal", "unknown")
            message = failed.get("message", "The interviewer was stopped")
            # Build a clear error message with the real failure info
            error_msg = f"The interviewer was stopped: {message}"
            if signal and signal != "unknown":
                error_msg += f" (signal={signal})"
            error_msg += ". Use the Retry button to re-run the last round, or start a new session."
            return jsonify({"error": error_msg, "failed": failed}), 409
        return _sse(grill.stream_turn(slug, sid, text, froot()))

    @app.post("/api/grill/<slug>/<sid>/save")
    def grill_save(slug, sid):
        return jsonify(grill.save_to_interview(slug, sid, froot()))

    @app.post("/api/grill/<slug>/<sid>/end")
    def grill_end(slug, sid):
        return jsonify(grill.end(slug, sid, froot()))

    @app.post("/api/grill/sessions/<session_id>/retry")
    def grill_retry(session_id):
        """Retry a failed session. Returns 201 if the session is restarted (no rounds), 409 if not failed, 404 if no feature holds the session."""
        # Find the slug for this session_id by walking every feature.
        # A feature that does not hold the session is skipped (not a hard 409),
        # so a session saved in a later feature is still reachable.
        for slug_data in store.list_features(froot()):
            slug = slug_data["slug"]
            try:
                grill.load_meta(slug, session_id, froot())
            except (grill.GrillError, store.StoreError) as e:
                app.logger.warning(
                    "grill_retry: %s does not hold session %s: %s",
                    slug, session_id, e,
                )
                continue
            try:
                result = grill.retry_session(slug, session_id, froot())
                # Check if the session was restarted (no rounds)
                if result.get("restarted"):
                    return jsonify(result), 201
                return jsonify(result), 200
            except grill.GrillError as e:
                return jsonify({"error": str(e)}), 409
        return jsonify({"error": "no such grill session"}), 404

    @app.get("/api/features/<slug>/grill/round")
    def grill_round(slug):
        """The next unanswered round for a feature (server/core/grill_rounds.py)."""
        try:
            round_data = grill_rounds.read_open_round(slug, froot())
        except GrillRoundError as e:
            return jsonify({"error": str(e)}), 400
        if round_data is None:
            return jsonify(None)
        return jsonify(round_data)

    @app.post("/api/features/<slug>/grill/answers")
    def grill_answers(slug):
        """Write the owner's answers to features/<slug>/grill/answers-<n>.md and emit the event for the agent's trigger."""
        body = request.get_json(silent=True) or {}
        round_number = body.get("round")
        answers = body.get("answers", "")
        if not isinstance(round_number, int) or round_number <= 0:
            return jsonify({"error": "round must be a positive integer"}), 400
        if not isinstance(answers, str):
            return jsonify({"error": "answers must be a string"}), 400
        try:
            path = grill_rounds.write_answers(slug, round_number, answers, froot())
        except GrillRoundError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"ok": True, "path": str(path)})


    @app.get("/api/proposals/prior-art")
    def list_prior_art_proposals():
        """The Proposals page's main list (design D12): every use/adapt prior-art result across features, with its feature, its Grill
        adopt question, whether the feature waits on the owner's answer, and the recorded answer."""
        return jsonify(prior_art_proposals.adopt_rows(froot())), 200

    @app.get("/api/proposals")
    def list_proposals():
        """Return all proposals across repos, ranked by value desc then name asc."""
        proposals_dir = os.path.expanduser("~/.local/state/pipeline-ops/reposcout/proposals")
        if not os.path.isdir(proposals_dir):
            return jsonify([]), 200

        # Load all scout files
        repos = []
        for fname in os.listdir(proposals_dir):
            if not fname.endswith(".json"):
                continue
            fpath = os.path.join(proposals_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except (json.JSONDecodeError, IOError):
                continue
            repos.append(data)

        # Load dismissals
        dismissed_keys = proposals.load_dismissals(proposals_dir)

        # Mark dismissed proposals
        for repo_data in repos:
            repo_name = repo_data.get("repo", fname.replace(".json", ""))
            for prop in repo_data.get("proposals", []):
                key = proposals.dismissal_key(prop.get("title", ""), prop.get("why", ""))
                prop["dismissed"] = (repo_name, prop.get("id", ""), key) in dismissed_keys

        # Sort by value desc, then name asc
        repos.sort(key=lambda r: (-r.get("value", 0), r.get("repo", "")))

        return jsonify(repos), 200

    @app.post("/api/proposals/<repo>/<id>/dismiss")
    def dismiss_proposal(repo, id):
        """Dismiss a proposal: append a dismissal record and return the dismissal key."""
        body = request.get_json(silent=True) or {}
        why = str((body.get("why") or "")).strip()
        if not why:
            return jsonify({"error": "'why' is required"}), 400

        # Look up the proposal in the scout file
        proposals_dir = os.path.expanduser("~/.local/state/pipeline-ops/reposcout/proposals")
        scout_file = os.path.join(proposals_dir, f"{repo}.json")

        if not os.path.exists(scout_file):
            return jsonify({"error": "not found"}), 404

        try:
            with open(scout_file, "r", encoding="utf-8") as f:
                scout_data = json.load(f)
        except (json.JSONDecodeError, IOError):
            return jsonify({"error": "not found"}), 404

        # Find the proposal with matching id
        proposal = None
        for p in scout_data.get("proposals", []):
            if p.get("id") == id:
                proposal = p
                break

        if proposal is None:
            return jsonify({"error": "not found"}), 404

        title = proposal.get("title", "")
        if not title:
            return jsonify({"error": "proposal has no title"}), 400

        # Compute dismissal key and append
        now = datetime.utcnow()
        key = proposals.dismissal_key(title, why)
        proposals.append_dismissal(proposals_dir, repo, id, title, why, now)

        return jsonify({"key": key}), 200

    return app


app = create_app()


def _run_startup_sync():
    """Tick every feature's merged items once at server start so nothing stays stale. Raises on failure: startup_sync.start records and logs it."""
    root = app.config.get("FEATURE_ROOT")
    before = order_sync.snapshot(root)
    status.sync_all(root)
    order_sync.reconcile(root, before)      # a feature the sync just turned Done leaves the order


if __name__ == "__main__":
    # Guard against the Flask debug reloader: when werkzeug restarts the process it sets
    # WERKZEUG_RUN_MAIN so only the reloaded process runs the startup side-effect.
    port = int(os.environ.get("FEATUREFORGE_PORT", "7466"))
    if os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        # LISTEN FIRST: the sync runs in a background thread while the port opens (it used to run before app.run and kept the port closed for minutes).
        # If another Feature Forge already serves the port, this process must not sync the same files; app.run below then fails to bind and it exits.
        startup_sync.start(_run_startup_sync, already_serving=startup_sync.port_in_use("127.0.0.1", port))
    app.run(host="127.0.0.1", port=port, threaded=True)
