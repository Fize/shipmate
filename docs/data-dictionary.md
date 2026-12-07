# Shipmate Data Dictionary

Every Shipmate skill produces quantifiable data while an agent uses it, and **all of it is
written by scripts**. Agents provide only typed judgments (a scenario, a method, a decision),
which the scripts validate. Facts (time, git state, exit codes, durations, hashes, counts,
parsed role outputs) are always measured by the scripts. Nothing is keyed by agent, so the
same records work for any agent and any repository.

## Where the data lives

```
${XDG_DATA_HOME:-~/.local/share}/workflow-orchestrator/      (legacy: dev-workflow/)
└── <project>/                                 basename of the git root
    ├── <work-item>.events.jsonl               records of one workflow work item
    ├── <work-item>.json                       ledger derived from that log (schema v3)
    ├── skill-records-YYYY-MM.jsonl            records made by skills outside a work item
    └── logs/                                  full command output, collected role reports
```

A skill writes into a work item's log when `SHIPMATE_WORK_ITEM` (or `--wi`) is set, which is
what `wf.py start` asks the agent to export. Otherwise it writes to the monthly standalone log.
If the directory is not writable the scripts exit with code 4. They never fall back to another
location.

## Writers

| Script | Copies | Writes |
|---|---|---|
| `<skill>/scripts/shipmate_record.py` | byte-identical in all 7 skills (tested) | `run`, `attach`, `note`, `derived`, `commits`, `doc`, `rejected` |
| `workflow-orchestrator/scripts/wf.py` | — | `start`, `decision`, `upgrade`, `step`, `dispatch`, `return`, `transition`, `rejected` (+ `run`/`attach` passthrough) |
| `qa-suite/scripts/qa_collect.py` | — | `qa-report` (plus the QA report JSON/Markdown) |

## Record envelope

Each line is canonical JSON (sorted keys, compact) with these fields:

| Field | Type | Meaning |
|---|---|---|
| `seq` | int | Position in the file, contiguous from 1. |
| `prev` | hex | sha256 of the previous line. Editing, inserting or removing a line breaks the chain (`shipmate_record.py verify`). |
| `v` | int | Record format version (1). |
| `type` | string | One of the types below. |
| `ts` | float | Unix time, set by the script. |
| `skill`, `skill_version` | string | Skill whose script copy wrote the record, read from its SKILL.md. |
| `producer` | string | `<skill>/scripts/<script>.py`. |
| `work_item` | string\|null | Work item id, or null for standalone records. |
| `git` | object\|null | `head`, `branch`, `base`, `files`, `insertions`, `deletions`, `diff_hash` (identifies the working tree's content relative to base). |
| `data` | object | Type-specific payload. |

## Record types

### Produced by every skill (`shipmate_record.py`)

| Type | `data` fields |
|---|---|
| `run` | `command`, `cwd`, `step`, `tag`, `expect` (pass/fail/null), `met`, `exit_code`, `timed_out`, `duration_s`, `dispatch`, `log` (full output path), `log_sha256`, `log_bytes`, `output_tail`, `tree_changed` |
| `attach` | `files[]` (`path`, `bytes`, `sha256`, `mtime`), `step`, `label` |
| `note` | `kind`, `fields`. Each kind belongs to one skill, and its fields are fixed and required (`shipmate_record.py kinds`): |
| | `scope` (scenario-standards): `scenario`, `phase`, `affected_files`, `scope_boundary`, `acceptance_criteria`, `non_goals` |
| | `hypothesis` (scenario-standards): `status` open/confirmed/ruled_out, `location`, `summary` |
| | `fix-result` (scenario-standards): `status`, `root_cause`, `sibling_checked`, `sibling_fixed`, `regression_guard` |
| | `method` (coding-tactics): `method`, `checkpoints`, `selected_by` user/auto |
| | `qa-strategy` (qa-suite): `language`, `platform`, `maturity`, `test_types`, `frameworks`, `verify_commands`, `gaps` |
| | `decision` (architecture-principles): `status`, `decision`, `principles_applied` (1–11), `build_vs_buy`, `tradeoffs`, `open_questions` |
| `derived` | `kind: scope`: `declared`, `changed`, `outside[]`, `outside_count`, `declared_untouched_count`. `kind: tdd`: `method`, `red_runs`, `green_after_red`, `red_before_green` |
| `commits` | `range`, `count`, `commits[]` (`sha`, `parents`, `time`, `conventional`, `type`, `scope`, `breaking`, `subject_len`, `subject_limit`, `subject_within_limit`, `body_lines`, `body_max_line`, `co_authored_by`, `files`, `insertions`, `deletions`) |
| `doc` (first-principles) | `path`, `sha256`, `bytes`, `lines`, `sections_present`, `sections_expected`, `missing_sections`, `prediction_rows`, `meta_leaks` |
| `rejected` | `command`, `errors[]`: an input the script refused |

### Produced by workflow-orchestrator (`wf.py`)

| Type | `data` fields |
|---|---|
| `start` | `title`, `kind`, `change_class`, `base`, `project`, `repo_id`, `dirty_at_start` |
| `decision` | `profile`, `decision` (policy-2 risk decision), `routing` flags, `evidence`, `facts` (`evidence_refs`, `resolvable_refs`, `unresolved_refs`, `risk_levels`, `minimum_profile`, `above_minimum`) |
| `upgrade` | `from`, `to`, `reason`, `evidence`, `decision`, `facts` |
| `step` | `step`, `evidence` (`revision`, `outcome`, `actor`, `references`, review/judge extras), `facts` (per step: verify → `commands`, `failed`, `excluded_tree_changed`, `qa_blocked`; diff-check → `files`, `insertions`, `deletions`, `outside_declared_scope`; review → `p0`..`p3`, `reviewers`; role steps → parsed `report`). Snapshot steps also have `files` (path → sha256) and `diff_hash`. |
| `dispatch` | `role`, `lens`, `mode`, `revision`, `diff_hash`, `profile` |
| `return` | `dispatch`, `role`, `lens`, `mode`, `report`, `sha256`, `bytes`, `parsed`, `outcome`, `outcome_source` (report/flag), `diff_hash`, `stale`, `latency_s` |
| `transition` | `from`, `to`, `reason`, `explicit`, `reviewers`, `needs_user_decision`, `consumed[]` |

Parsed role outputs (`return.data.parsed`):

| Role | Parsed fields |
|---|---|
| implementer | `status`, `claimed_files`, `claimed_not_changed`, `changed_not_claimed`, `verification` (pass/fail/not_run), `unran_pass_claims`, `checklist_not_done`, `blocked` |
| completion-evaluator | `is_complete`, `confidence`, `missing_items`, `detected_questions` |
| review-judge | `passed`, `issues_to_fix`, `confidence` |
| self-/independent-reviewer | `p0`, `p1`, `p2`, `p3`, `severity_sections`, `recommendation`, `recommendation_conflict` |
| fixer | `rows`, `fixed`, `not_fixed` |

### Produced by qa-suite (`qa_collect.py`)

| Type | `data` fields |
|---|---|
| `qa-report` | `report`, `report_sha256`, `markdown`, `gate_verdict`, `results` (`planned`, `executed`, `passed`, `failed`, `skipped`, `not_found`, `unplanned`, `runner_results`), `by_type`, `severity`, `violations`, `inputs` |

## Derived ledger facts (`<work-item>.json` → `work_item.facts`)

These are recomputed from the record log on every write. They let you compare work items
without reading raw records:

| Fact | Definition |
|---|---|
| `records` | count of records per type |
| `rejected` | refused requests (recording friction) |
| `runs` | `total`, `nonzero_exit`, `unmet_expectation`, `timed_out`, `duration_s` |
| `notes` | handoff notes per kind |
| `dispatches`, `returns` | subagent dispatches/returns per role |
| `outcome_fallbacks` | collected reports that broke their contract and used `--outcome` |
| `review_fix_rounds` | transitions into `needs_fix` |
| `revisions` | final change revision (recorded mutations) |
| `elapsed_s` | first to last record |
| `diff` | `files`, `insertions`, `deletions` at the last record |
| `scope`, `tdd`, `commits` | latest derived scope/tdd and commit-format counts, when recorded |

Profile, final state, profile upgrades and step progress are part of the ledger itself
(`work_item.execution_profile`, `work_item.state`, `events[].profile_upgrade`), and
`index_workflow.py` collects them across projects into `tasks.json`.

## Integrity

- `shipmate_record.py verify --file LOG` checks the hash chain.
- `validate_workflow.py check-ledger` on a v3 ledger checks the chain and rebuilds the ledger
  from the log; any difference fails.
- `validate_qa_gate.py check` refuses QA reports without the collector's `generated_by` or with
  inconsistent counts.
