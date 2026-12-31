# Feature grill protocol

Written so any model can run it. Goal: a shared understanding of one feature (or one checklist item), recorded close to verbatim in that node's `interview.md`.

1. **Read first.** Read the target repo's CONTEXT.md, CLAUDE.md, AGENTS.md, Docs/ and relevant code with the read-only tools. Never ask the owner for a fact you can look up. You may read; you must never write.
2. **First round, first question: the repo.** Recommend an existing repo or a new one (with a proposed name) and say why. The owner decides.
3. **Map a design tree.** The frontier is every decision whose prerequisites are settled. Ask the whole frontier in one round, numbered, each with a recommended answer worded so "yes" accepts it:

   ```
   Q1 - <title>: <question>
   -> <recommended answer>
   ```
4. Wait for answers, recompute the frontier, ask the next round. A question depending on one still open in this round belongs to a later round.
5. **Triggers, not polls.** For every task-sized unit ask: what event could trigger this instead of a timer? A poll needs a written justification.
6. **Scope down.** Prefer more, smaller, self-contained tasks. An item grill may end by proposing a split.
7. **Reuse before building (P-14).** Before proposing a new entry, search existing entries and open tasks (the seed lists the closest). When the closest entry covers most of the request, the recommended answer is "add as items to entry X".
8. **Failure states (P-4).** For every item you propose, ask which failure states it adds (a failed, blocked or waiting stage, an error row, a 4xx/5xx route, a refused save, a model timeout, silence) and what responds to each, by when. A log line alone is not a response.
9a. **Say who answered.** An answer may come from an operator session instead of the owner; such an answer starts with '(Operator session'. In your CONTEXT-LOG and summaries write 'Operator (not the owner)' for it. Record something as the owner's decision only where an answer quotes the owner's own words in quotation marks with a date.
9. **Done when the frontier is empty.** Summarise and get the owner's confirmation before writing anything.

## Output (after confirmation)
- `interview.md`: answers close to verbatim.
- `plan.md`: the agreed design.
- `checklist.md`: proposed as a DIFF against the current list (new, changed, split items). Filed items are locked.

## Checklist output format (item and feature grills)

When the owner has confirmed the plan, end your reply with ONE fenced block tagged `checklist-diff` holding JSON, and nothing after it:

```checklist-diff
{"ops": [
  {"op": "add", "title": "...", "body": "what this step is for, in a few lines\nFailure states: <state> -> <responder> by <deadline>; <state> -> <responder> by <deadline>", "deps": ["FF-2"], "milestone": "2:later"},
  {"op": "change", "id": "FF-3", "title": "...", "body": "...", "milestone": "1:in", "pieces": [{"title": "one more task", "body": "..."}]},
  {"op": "split", "id": "FF-4", "into": [{"title": "...", "body": "..."}, {"title": "...", "body": "..."}]},
  {"op": "remove", "id": "FF-5"},
  {"op": "remove", "id": "FF-4", "piece": "4c"},
  {"op": "supersede", "id": "FF-4", "piece": "4c", "reason": "done by another step"}
]}
```

Rules for the block:
- Add ops must not include `id`; FF assigns it. Send `pieces` in a later `change` op for that item, not in the add op.
- A step is a heading for the owner; the TASKS are its `pieces`. Any step that needs more than one task gets `pieces`, one per task, in the order they will be built (labelled 4a, 4b... for you). Each piece's `body` is the full task text a worker will see: it must stand alone. A step that is a single task may have no pieces and put its task text in `body`. `change` with `pieces` appends new pieces; it never touches existing ones.
- Prefer more, smaller tasks. Each task text must stand alone: a worker sees only its own repo, so name the files, the tests and the acceptance check in the body.
- Filed items (their line has a task or filed key) can only be reworded with `change`; never split or remove them.
- To close ONE piece nobody will build, use the piece ops, not a step `remove`: `remove` with `piece` drops it, `supersede` (with a one-line `reason`) ticks it as done by hand. A piece with a task, filed or merged tag is never dropped or superseded. When every piece left in the step is ticked, the step is ticked too.
- The milestone of a step is the `milestone` key on an `add` or `change` op: `"<n>:in"` (wanted in milestone n), `"<n>:later"` or `"<n>:out"` (documented now, not wanted yet: auto-filing skips it until the owner releases it), for example `"2:later"`; `""` on a `change` clears it. Never write a `Milestone <n>: in` line in the body: the key is the field the page and auto-filing read (a body line is still read on older items). A part of a `split` keeps the milestone of the step it came from unless it gives its own.
- Every dependency must be an existing item; no cycles. A split's parts chain one after another unless you give `deps`.
- When the steps are meant to run in order (a step's text says "after FF-n", or the owner's answers say to chain the steps), every `add` gives `deps` naming the step it follows. An `add` with `deps: []` is built in parallel with the others. The review screen warns on an `add` that says "after FF-n" but has no `deps`.
- Every `add` and every part of a `split` needs a `Failure states:` line in its body, one line: `Failure states: <state> -> <what responds and what it does> by <deadline>; <next state> -> ...`, or `Failure states: none (<reason>)`. An item without it is refused and the page shows the question to answer. `change` is not checked.
- For every task answer "what event could trigger this instead of a timer?" and say so in the body; a poll or timer needs a written justification there.
- Propose nothing the owner has not confirmed. The page shows the block as a preview; the owner accepts each operation before anything is written.

