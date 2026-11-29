"""Which model answers a Grill session: the local model first, a cloud lane only when one is available.

Called once when a Grill session starts (no timer, no polling). Feature Forge never calls a model and never
asks the model server itself: it asks the two services that own the facts.
  * local: the chat plugin (it runs the local provider; the turn then waits its place in the GPU arbiter).
    Local counts as available when the chat plugin's /healthz answers ok.
  * cloud: the Agent Manager dashboard. A cloud lane counts as available when /api/cloud-dial says the dial is
    available and at least one lane is active or idle. Claude paused comes from /api/worker-models (claudePaused),
    the Claude model name from /api/settings/claude.

choose(facts) is pure: it takes the gathered facts and returns {"provider", "model", "reason"}.
Order: the owner's override for this session (claude unless Claude is paused, local when local is available),
then local, then a cloud lane (never while Claude is paused), else a refusal that names both reasons
(provider and model are None and the reason starts with 'refused:').
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

_urlopen = urllib.request.urlopen     # tests replace this

LANE_READY_STATES = ("active", "idle")


def local_model() -> str:
    return os.environ.get("FEATUREFORGE_LOCAL_MODEL", "ornith:35b")


def chat_base() -> str:
    return os.environ.get("FEATUREFORGE_CHAT_URL", "http://127.0.0.1:7442").rstrip("/")


def am_base() -> str:
    return os.environ.get("FEATUREFORGE_AM_URL", "http://localhost:7420").rstrip("/")


def _get(url: str, timeout: float = 5) -> dict:
    with _urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as resp:
        data = json.load(resp)
    return data if isinstance(data, dict) else {}


def local_facts() -> dict:
    """{"ok", "why"}: is the chat plugin (the owner of the local provider) answering?"""
    try:
        if _get(chat_base() + "/healthz").get("ok") is True:
            return {"ok": True, "why": "the chat plugin answers"}
        return {"ok": False, "why": "the chat plugin did not answer ok"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "why": f"the chat plugin is unavailable ({e})"}


def cloud_facts() -> dict:
    """{"ok", "why", "paused", "model"}: is a cloud lane switched on, and is Claude paused?"""
    try:
        dial = _get(am_base() + "/api/cloud-dial")
        paused = _get(am_base() + "/api/worker-models").get("claudePaused") is True
        model = _get(am_base() + "/api/settings/claude").get("model") or "sonnet"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "why": f"the dashboard is unavailable ({e})", "paused": None, "model": None}
    lanes = [lane for lane in (dial.get("lanes") or []) if isinstance(lane, dict)]
    ready = [lane for lane in lanes if lane.get("state") in LANE_READY_STATES]
    if dial.get("available") is not True:
        return {"ok": False, "why": "the cloud dial is not available", "paused": paused, "model": model}
    if not ready:
        return {"ok": False, "why": f"no cloud lane is switched on ({len(lanes)} lanes, none active or idle)", "paused": paused, "model": model}
    return {"ok": True, "why": f"{len(ready)} cloud lane(s) active or idle", "paused": paused, "model": model}


def gather(override: str | None = None) -> dict:
    """The facts choose() needs. The dashboard is only asked when the answer can depend on it:
    local is available and nobody asked for claude -> the cloud facts are left unchecked."""
    local = local_facts()
    if local["ok"] and override != "claude":
        cloud = {"ok": False, "why": "not checked (local is available)", "paused": None, "model": None}
    else:
        cloud = cloud_facts()
    return {"override": override, "local": local, "cloud": cloud}


def choose(facts: dict) -> dict:
    override = facts.get("override")
    local = facts.get("local") or {}
    cloud = facts.get("cloud") or {}
    paused = cloud.get("paused") is True
    claude = {"provider": "claude", "model": cloud.get("model") or "sonnet"}
    here = {"provider": "local", "model": local_model()}
    if override == "claude" and not paused:
        return {**claude, "reason": "owner override: claude"}
    if override == "local" and local.get("ok"):
        return {**here, "reason": "owner override: local"}
    if local.get("ok"):
        return {**here, "reason": "local model available"}
    if cloud.get("ok") and not paused:
        return {**claude, "reason": f"local unavailable ({local.get('why') or 'unknown'}); {cloud.get('why')}"}
    cloud_why = "Claude is paused" if paused else (cloud.get("why") or "unknown")
    return {"provider": None, "model": None,
            "reason": f"refused: local: {local.get('why') or 'unknown'}; cloud: {cloud_why}"}
