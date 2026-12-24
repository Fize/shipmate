# Ledger Format (Workflow Ledger JSON)

The workflow ledger describes a work item's lifecycle. For new work (schema v3) the **record log**
`<work-item>.events.jsonl` is the source of truth: only `../scripts/wf.py` and the skills'
`shipmate_record.py` copies write it, and the ledger JSON is derived from it by
`_workflow_ledger.py`. Agents never write either file. Schema v2/v1 ledgers were hand-recorded
and remain readable and validatable. This document is the authoritative schema.

- Supply a ledger JSON path to the validation scripts when checking a workflow run.
- The state machine this format encodes: [`workflow-state-machine.md`](workflow-state-machine.md)
  — a single-layer, 5-state machine (`active` / `reviewing` / `needs_fix` / `done` / `escalated`).
- Gate/budget rules the validator enforces: [`severity-and-gates.md`](severity-and-gates.md).

---

## Default ledger location

Ledgers are stored **system-level, out of the project tree** (they are process records, not
deliverables), organized as one directory per project:

```
${XDG_DATA_HOME:-$HOME/.local/share}/workflow-orchestrator/   (legacy name: dev-workflow/, used when only it exists)
├── tasks.json                       global structured task index
├── tasks.html                       global aggregated report
├── <project-name>/                  readable project directory, no hash
│   ├── <work-item-id>.events.jsonl  v3 record log (append-only, hash-chained, script-written)
│   ├── <work-item-id>.json          ledger: derived from the log (v3) or hand-recorded (v1/v2)
│   ├── skill-records-YYYY-MM.jsonl  skill records made outside any work item
│   └── logs/                        full command output and collected role reports
└── ...
```

The data directory must be writable; the scripts exit 4 instead of falling back elsewhere.

- `<project-name>` is the basename of the project root — the nearest `git rev-parse
  --show-toplevel`, falling back to the current working directory for non-git projects.
- Multiple tasks share their project's directory, one ledger file each. Name the file after the
  work item id (e.g. `wi-42.json`) so it is self-describing.
- The global `tasks.json` and `tasks.html` include all readable projects, so the HTML is the
  historical overview rather than a project-local page. If two projects have the same directory
  name, they share a project bucket by design.

How the scripts use this layout:

- `validate_workflow.py` and `visualize_workflow.py` operate on the current project's ledger
  when an explicit path is supplied (or when exactly one ledger exists); with multiple ledgers
  they list the files and ask for an explicit path.
- `index_workflow.py` scans every project directory and generates the global `tasks.json` at the
  workflow root. Its shape is `projects[]` plus a flattened `tasks[]` list.
- `render_workflow.py --all` scans every project and generates the global `tasks.html` at the
  workflow root. It embeds the global data into the template; the browser does not fetch JSON.

---

## Schema version 3 (new work, script-produced)

### Record log

Each line of `<work-item>.events.jsonl` is one canonical JSON record (sorted keys, no spaces):

| Field | Meaning |
|---|---|
| `seq` | 1-based position; must be contiguous |
| `prev` | sha256 of the previous line (`""` for the first) — any edit, insertion or removal breaks the chain |
| `v`, `type`, `ts` | record format version, record type, Unix time set by the script |
| `skill`, `skill_version`, `producer` | which skill copy and script wrote it |
| `work_item` | work item id (null in standalone skill logs) |
| `git` | `{head, branch, base, files, insertions, deletions, diff_hash}` measured by the script; `diff_hash` hashes the content of every file that differs from the work item's base, so it identifies the tree independent of commits |
| `data` | type-specific payload (below) |

| Type | Written by | `data` (facts are script-collected; *judgment* fields are typed and validated) |
|---|---|---|
| `start` | `wf.py start` | title, kind, change_class, base commit, project, repo_id, dirty_at_start |
| `decision` | `wf.py decide` | profile, *decision* (validated policy-2 object), *routing flags*, investigate evidence, facts: evidence refs resolvable in the repo, risk levels, computed minimum profile |
| `upgrade` | `wf.py upgrade` | from, to, *reason*, *evidence*, *decision* |
| `step` | `wf.py step` | step, evidence snapshot `{revision, outcome, actor, references}` (+ review/judge fields), facts; implement/fix/status-record/script-record also store the file→sha256 snapshot and `diff_hash` |
| `run` | `run` (either script) | command, exit_code, expect, met, timed_out, duration_s, full log path + sha256, output tail, tree_changed |
| `attach` | `attach` | files with size, sha256, mtime |
| `dispatch` | `wf.py dispatch` | role, lens, mode, revision, diff_hash |
| `return` | `wf.py collect` | stored report path + sha256, parsed contract fields, outcome, `outcome_source` (`report` or recorded fallback `flag`), stale, latency |
| `transition` | `wf.py transition/finish` | from, to, reason, explicit, reviewers, needs_user_decision, consumed step records |
| `note` | a skill's `shipmate_record.py note` | `{kind, fields}`: scope / hypothesis / fix-result (scenario-standards), method (coding-tactics), qa-strategy (qa-suite), decision (architecture-principles) |
| `derived` | `shipmate_record.py derive` | scope (declared vs changed files) or tdd (red-before-green) |
| `qa-report` | `qa-suite/scripts/qa_collect.py` | gate verdict, counts by type, severity breakdown, report path + sha256 |
| `commits` | `shipmate_record.py commits` | per commit: conventional format, type, scope, subject length vs limit, body, trailers, diff size |
| `doc` | first-principles `shipmate_record.py doc` | template sections present/missing, prediction rows, meta leaks |
| `rejected` | any script | the refused command and its errors (refusals are data) |

`python3 shipmate_record.py kinds` prints the note field types. Full field list:
[`docs/data-dictionary.md`](../../docs/data-dictionary.md).

### Derived ledger

`<work-item>.json` is rebuilt after every record. Its events have exactly the v2 event shape
(below) and are checked by the same profile, evidence, transition and budget rules, with two
differences: evidence `references` are record ids (`rec:<seq>`), and strict `verify` evidence may
be attributed to `main` because the commands are executed and recorded by the script. Events
also carry `record` (source seq) and `ts`.

`work_item` adds: `state`, `pending_steps` (recorded but not yet attached to a transition),
`routing` derived from notes (`sources` points at the note records; `used` = skills that recorded
a handoff note), `changed_files` from the latest snapshot, `qa_report`, `facts` (counts of
records, runs, failures, rejections, dispatches/returns by role, outcome fallbacks, fix rounds,
revisions, elapsed time, diff size, scope/tdd/commit facts) and `provenance`
`{log_file, records, last_hash, producer}`.

`check-ledger`/`check-coverage` on a v3 ledger first verify the log's hash chain and that
rebuilding from the log yields exactly the given ledger; any hand edit fails validation.

## Legacy schemas (v1 / v2)

Hand-recorded v1, v2, and unversioned ledgers remain readable and validatable without migration. See [`ledger-legacy.md`](ledger-legacy.md) for their full schemas and routing/status-only/observability fields.

## Event object

```jsonc
{
  "t": 0,          // optional: sequence/timestamp, display ordering only
  "from": null,    // required: previous state, or null for the ledger's first event
  "to": "active",  // required: the state being entered
  // ... fields required by the specific transition, see below
}
```

### Core fields

| Field | Type | Required | Meaning |
|---|---|---|---|
| `t` | number | optional | **Unix epoch seconds** (float ok) of the transition, for display ordering and the report timeline. Legacy ledgers may use plain sequence numbers — still accepted for ordering, but the timeline will show them raw. |
| `from` | string \| `null` | **yes** | The state being left. `null` only on the ledger's very first event. |
| `to` | string | **yes** | The state being entered. Must be one of `active`, `reviewing`, `needs_fix`, `done`, `escalated`. |

### Fields required per transition

| Transition | Required fields | Notes |
|---|---|---|
| `null -> active` | — | Ledger start. There is no `pending`/`backlog` state — the ledger only exists once an agent is actively on the work item. |
| `active -> active` | `reason` ∈ `{retry, answer, fix}` | `answer`/`fix` also require `is_complete: false`. Each reason draws from its own budget (see below). |
| `active -> reviewing` | `is_complete: true`, `has_code_change: true`, `reviewers: [...]` | `reviewers` is the fan-out roster: `"self"` for self-review, `"indep:<lens>"` per independent reviewer. No duplicate `indep:<lens>` in one list. |
| `active -> done` | `is_complete: true`, `has_code_change: false` | Work finished without producing file changes, or is status-only. Status-only additionally requires `change_class: "status-only"`, `status_only: true`, and a non-empty `changed_files` list. |
| `active -> escalated` | `needs_user_decision: true` or a `reason` | Automation cannot proceed. |
| `reviewing -> needs_fix` | — | Judge found unresolved P0/P1. |
| `reviewing -> done` | — | Judge passed; MUST NOT also carry `p0`/`p1: true` (contradiction, rejected by the validator). |
| `reviewing -> escalated` | — | Fix-loop budget exhausted, or two rounds show no convergence. |
| `needs_fix -> reviewing` | `reviewers: [...]` | Re-review after a fix; consumes one `review_fix_rounds` unit. |
| `done -> active` | `explicit: true` | Rollback — MUST be an explicit, recorded decision, never silent. |
| `reviewing -> active` | `explicit: true` | Same. |
| `escalated -> active` | `explicit: true` | Same. |

### Other optional fields

| Field | Type | Meaning |
|---|---|---|
| `p0` / `p1` | boolean | Set on a `reviewing`-outcome event to flag a verified P0/P1 finding. A `true` value alongside `to: "done"` is an error (P0/P1 must block). |
| `in_flight` | number | Global concurrency telemetry; warned if > 15. |
| `role_in_flight` | object | Per-role concurrency telemetry; per-role > 6 warns, > 10 errors. |
| `step` | string \| string[] | **Protocol step(s)** this event records (see "Protocol Steps" below). Optional but strongly recommended — it is what the `check-coverage` subcommand and the live dashboard use to prove no mandatory gate was skipped. A single event may cross several steps (e.g. `active -> reviewing` closes `evaluate` and opens `review`), so a list is allowed. |
| `evaluation` | object | On `active -> reviewing`: a snapshot of the `completion-evaluator` result, e.g. `{"is_complete": true, "confidence": 0.95}`. Optional; `check-coverage` warns when absent. |
| `judge` | object | On `reviewing -> done` (and after fix rounds): a snapshot of the `review-judge` result, e.g. `{"passed": true, "round": 1}`. Optional; `check-coverage` warns when absent. |
| `change_class` | string | Event classification; status-only terminal events must repeat `"status-only"`. |
| `status_only` | boolean | Must be `true` on a status-only terminal event; this is a state-recording path, not a review gate. |
| `standalone_script` | boolean | Must be `true` on a standalone-script terminal event; this is an execution record, not a review gate. |

---

## Budgets

| Budget | Cap | Consumed by |
|---|---|---|
| `exec_retries` | 3 | `active -> active`, `reason: retry` |
| `answer_follow_up` | 2 (consecutive) | `active -> active`, `reason: answer` |
| `fix_follow_up` | 2 (consecutive) | `active -> active`, `reason: fix` |
| `review_fix_rounds` | 3 | `needs_fix -> reviewing` |

Full rationale: `severity-and-gates.md` §4.

---

## Writing a valid ledger (agent guidance)

For schema v3, do not write the ledger: use `wf.py` (see SKILL.md, Recording). The rules below
are what `wf.py` enforces for you and what hand-recorded v1/v2 ledgers had to follow.

- Record every transition, in order. Do not skip states — a fan-out that leads to a fix round
  must show `active -> reviewing -> needs_fix -> reviewing -> done`, not a shortcut.
- Start the ledger at `active`, not at some pre-work "pending"/"backlog" state — anything before
  an agent is actively on the item is outside this ledger's scope (that is the concern of
  whatever task-tracking system assigned the work, not of this methodology).
- Always include `reviewers` on every event that enters `reviewing` (fresh fan-out or re-review),
  with one `self` and one or more distinct `indep:<lens>` entries.
- Always include `is_complete` (and `has_code_change` when complete) on `active`-outgoing events
  that leave the self-loop — this is what the validator uses to route the branch.
- Never rewind silently — any `-> active` rollback from `done`/`reviewing`/`escalated` MUST carry
  `explicit: true`.

After writing the ledger, run `python3 ../scripts/validate_workflow.py check-ledger <ledger.json>`
to verify it against the state machine and the gate/budget rules, and
`python3 ../scripts/validate_workflow.py check-coverage <ledger.json>` to prove no mandatory step
was skipped.

---

## Protocol Steps

The 5-state machine records *what happened*; the **step** field records *which gate was hit*.
Together they make skips detectable: `check-ledger` validates the states, `check-coverage`
validates the gates.

### Step list (canonical order)

| Step | Description | Conditional? |
|---|---|---|
| `investigate` | Understand repository context before editing | no |
| `implement` | Make the code change (reproduce → implement → verify) | no (code-change flows) |
| `evaluate` | `completion-evaluator` gate passes | no |
| `review` | `self-reviewer` + `independent-reviewer` fan-out | no (code-change flows) |
| `judge` | `review-judge` Mode A merges reports | no (code-change flows) |
| `fix` | `fixer` closes judge's must-fix issues | yes (only after `needs_fix`) |
| `rejudge` | `review-judge` Mode B after a fix | yes (only after a fix round) |
| `final-evaluate` | Final `completion-evaluator` pass before `done` | no (code-change flows) |
| `script-record` | Record an actual standalone test/debug script run without dispatching code agents | no (standalone-script flow) |
| `status-record` | Record an explicitly verified no-behavior file change without dispatching code agents | no (status-only flow) |
| `validate` | `check-ledger` exits 0 before declaring completion | no |

### Recording steps

Each event may carry a `step` field naming the step(s) it records — a single string, or a list when
one transition closes one gate and opens the next. Gate steps should also carry their evidence
snapshot (`evaluation` / `judge`), e.g.:

```jsonc
{ "t": 1755000010, "from": "active", "to": "reviewing",
  "is_complete": true, "has_code_change": true,
  "step": ["evaluate", "review"],
  "evaluation": { "is_complete": true, "confidence": 0.95 },
  "reviewers": ["self", "indep:security", "indep:correctness"] },
{ "t": 1755000040, "from": "reviewing", "to": "done",
  "step": ["judge", "final-evaluate"],
  "judge": { "passed": true, "round": 1 } }
```

A minimal status-only ledger records the changed file and explicit promotion checks:

```json
{
  "work_item": {
    "id": "wi-doc-1",
    "change_class": "status-only",
    "changed_files": ["docs/usage.md"],
    "status_only": {
      "reason": "text",
      "behavior_changed": false,
      "control_flow_changed": false,
      "public_api_changed": false,
      "data_model_changed": false,
      "dependency_changed": false,
      "import_changed": false,
      "auth_security_changed": false,
      "concurrency_changed": false,
      "transaction_changed": false,
      "retry_changed": false,
      "external_call_changed": false,
      "explicit_test_request": false,
      "uncertain": false
    }
  },
  "events": [
    {"from": null, "to": "active", "step": "investigate"},
    {"from": "active", "to": "done", "is_complete": true,
     "has_code_change": false, "change_class": "status-only", "status_only": true,
     "step": ["status-record", "validate"]}
  ]
}
```

**Convention for steps without their own transition.** Some steps (e.g. `implement`, `validate`)
complete *inside* a state and have no dedicated transition. Record them on the transition that
proves them done:

- `implement` rides on `active -> reviewing` (that transition can only fire once implementation is
  finished), so a typical L3 entry is `"step": ["implement", "evaluate", "review"]`.
- `validate` rides on the final `-> done` event (the ledger is validated before completion is
  declared), e.g. `"step": ["rejudge", "final-evaluate", "validate"]`.

### Coverage rule

`check-coverage` asserts the mandatory steps for the work item's flow are all present:

| Flow | Mandatory steps |
|---|---|
| code change | `investigate`, `implement`, `evaluate`, `review`, `judge`, `final-evaluate`, `validate` |
| standalone test/debug script | `investigate`, `script-record`, `validate` |
| status-only file change | `investigate`, `status-record`, `validate` |
| no file change | `investigate`, `evaluate`, `validate` |

`fix` / `rejudge` are conditional and checked implicitly (a `needs_fix` round without a matching
`fix` step is a state error, not a coverage error). A ledger with **no** `step` fields at all is
reported as un-checkable (exit 2), which is the prompt to backfill the fields — the whole point of
this field is to make skipping a gate visible rather than silent.
