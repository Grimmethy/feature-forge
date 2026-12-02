"""Which model answers a Grill session: the local model first, a cloud lane only when one is available.

Called once when a Grill session starts (no timer, no polling). Feature Forge never calls a model and never
asks the model server itself: it asks the two services that own the facts.
  * local: the chat plugin (it runs the local provider; the turn then waits its place in the GPU arbiter).
    Local counts as available when the chat plugin's /healthz answers ok.
  * cloud: the Agent Manager dashboard. A cloud lane counts as available when /api/cloud-dial says the dial is
    available and at least one lane is active or idle. The Claude model name comes from /api/settings/claude.

choose(facts) is pure: it takes the gathered facts and returns {"provider", "model", "reason"}.
Order: the owner's override for this session (claude wins outright), then local when the chat plugin answers,
then a cloud lane (when one is available), else a refusal that names both reasons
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
    """{"ok", "why", "model"}: is a cloud lane switched on?"""
    try:
        dial = _get(am_base() + "/api/cloud-dial")
        settings = _get(am_base() + "/api/settings/claude")
        model = settings.get("model") or "sonnet"
        choices = [m for m in (settings.get("modelChoices") or []) if isinstance(m, str)]
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "why": f"the dashboard is unavailable ({e})", "model": None}
    lanes = [lane for lane in (dial.get("lanes") or []) if isinstance(lane, dict)]
    ready = [lane for lane in lanes if lane.get("state") in LANE_READY_STATES]
    if dial.get("available") is not True:
        return {"ok": False, "why": "the cloud dial is not available", "model": model}
    if not ready:
        return {"ok": False, "why": f"no cloud lane is switched on ({len(lanes)} lanes, none active or idle)", "model": model}
    return {"ok": True, "why": f"{len(ready)} cloud lane(s) active or idle", "model": model, "modelChoices": choices}


def parse_override(value: str | None) -> tuple[str, str | None]:
    """Split an owner override such as 'claude:opus' into ('claude', 'opus'). A bare 'claude' gives ('claude', None)."""
    name, _, model = (value or "").partition(":")
    return name, (model or None)


def gather(override: str | None = None) -> dict:
    """The facts choose() needs. The dashboard is only asked when the answer can depend on it:
    local is available and nobody asked for claude -> the cloud facts are left unchecked."""
    local = local_facts()
    if local["ok"] and parse_override(override)[0] != "claude":
        cloud = {"ok": False, "why": "not checked (local is available)", "model": None}
    else:
        cloud = cloud_facts()
    return {"override": override, "local": local, "cloud": cloud}


def choose(facts: dict) -> dict:
    override = facts.get("override")
    local = facts.get("local") or {}
    cloud = facts.get("cloud") or {}
    claude = {"provider": "claude", "model": cloud.get("model") or "sonnet"}
    here = {"provider": "local", "model": local_model()}
    name, asked = parse_override(override)
    if name == "claude":
        if asked:
            choices = cloud.get("modelChoices") or []
            if asked not in choices:
                return {"provider": None, "model": None,
                        "reason": f"refused: claude model {asked!r} is not one of the dashboard's models {choices}"}
            return {"provider": "claude", "model": asked, "reason": f"owner override: claude {asked}"}
        return {**claude, "reason": "owner override"}
    if local.get("ok"):
        return {**here, "reason": "local model available"}
    if cloud.get("ok"):
        return {**claude, "reason": f"local unavailable ({local.get('why') or 'unknown'}); {cloud.get('why')}"}
    return {"provider": None, "model": None,
            "reason": f"refused: local: {local.get('why') or 'unknown'}; cloud: {cloud.get('why') or 'unknown'}"}
