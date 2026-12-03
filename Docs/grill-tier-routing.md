# Grill tier routing

Status: documentation of intended behaviour. Every name, path and event below that is not confirmed against source is labelled UNVERIFIED (assumption, verify against agent-manager). Nothing in this checkout implements grill tier routing: a grep for `grill` in this repo finds only the `/api/grill/...` routes in `Docs/CHANGE_REVIEW_CANDIDATES.md:15-43`, and no tier or routing code. The routing source lives in agent-manager and the panel lives in feature-forge; neither repo is registered with this checkout, so their paths could not be read.

## Overview

A grill turn is served by the next available agent in one flat general tier. It is not bound to a local or cloud lane. agent-manager performs the routing (UNVERIFIED: the routing function and its file path are not visible in this checkout). feature-forge renders the grill panel and its waiting state (UNVERIFIED: the panel file path is not visible in this checkout).

## Flat tier composition

UNVERIFIED (assumption, verify against agent-manager): the general tier is a single flat list of agents. Each entry has no lane field. The tier configuration file and its path are not confirmed.

## Routing function contract

UNVERIFIED (assumption, verify against agent-manager):
- Inputs: the agents in the general tier, each with a free or busy state.
- Output: one free agent, or no agent.
- Guarantee: a busy agent is never returned.

The function name and `path:line` are not confirmed.

## Fallback behavior

UNVERIFIED (assumption, verify against agent-manager): when the chosen agent fails or is unavailable, the next free agent in the tier is tried.

## Wait-when-none-free

UNVERIFIED (assumption, verify against agent-manager): when no agent in the tier is free, the grill turn enters a waiting state. It resumes on the event that frees an agent. The wake event name is not confirmed in this checkout.

The wait uses no timer. No `setInterval`, no `setTimeout` and no sleep loop is used. Per `Docs/DESIGN.md:27`, time-based polling is flagged unless justified, so the wait is driven by a state-change event. If no wake event exists in agent-manager, the wait has no clock and must be reported as a gap.

## Panel display

The waiting state is shown in the feature-forge panel, per `features/grill-bot-auto-grill-that-answers-as-the-owner/design-rules.md:196`, item (2). The panel updates from events, not timers, per item (3) of the same rule. UNVERIFIED: the panel component and its event channel.
