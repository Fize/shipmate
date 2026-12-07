---
name: workflow-orchestrator
description: >-
  Deliver a requested software change using a risk-appropriate light, standard or strict
  execution profile. Use for implementation, bug fixes, features and refactoring, including
  verification and review. Follow scenario-standards for applicable technical checks and
  coding-tactics for the implementation method. Do not trigger for standalone investigation,
  planning, explanation or repository questions without an implementation task.
metadata:
  author: shipmate
  version: "3.0.0"
  openclaw:
    emoji: "🧭"
    requires:
      bins:
        - python3
---

# Workflow Orchestrator

## Choose the execution profile

Inspect the relevant code, call paths, existing checks and acceptance criteria before editing.
Then choose the shortest path that satisfies the actual risk and verification needs. New work
items are recorded only through `scripts/wf.py` (see Recording below), which derives a
**root `schema_version: 3`** ledger with `work_item.execution_profile` and
`profile_decision.policy_version: 2`. Existing v2, explicit v1 and no-version ledgers retain
their original protocol; never silently migrate or reinterpret them as light. Legacy
`routing.tier` is informational and cannot select gates.

Keep three decisions separate: `scenario` determines applicable technical concerns,
`execution_profile` determines steps and roles, and `method` determines how to implement and
verify. A local bug fix can use `light` with TDD. Selecting Direct does not imply light.

| Profile | Admission | Required path | Mandatory subagents |
|---|---|---|---|
| `light` | All incremental risks low; clear acceptance, bounded impact, direct verification and rollback | investigate → implement → verify → diff-check → validate | none; main agent executes directly |
| `standard` | Bounded medium impact or a non-critical verification gap needing independent review | investigate → implement → verify → diff-check → independent review → validate | one `independent-reviewer` with `general` lens |
| `strict` | Material high impact to authority, integrity, recovery or important external operations; unresolved critical impact after inspection | investigate → implement → verify → diff-check → evaluate → parallel review → judge → final-evaluate → validate | implementer, completion-evaluator, self-reviewer, independent security and correctness reviewers, review-judge; fixer on failure |

Select the lowest sufficient profile after investigation: all low + eligible → light; any
medium → at least standard; any high → strict. Domain involvement (async code, an API, sensitive
content) alone does not select strict. Choosing above the minimum requires a specific
`profile_override` reason and evidence. Do not select strict simply because it feels safer.

For permission, containment, sensitive-data or destructive-operation changes, apply
[authority-boundaries.md](references/authority-boundaries.md) before deciding standard versus
strict. Compare effective authority before/after, then trace failure consequences to an actual
independent enforcement/recovery boundary. Unchanged configuration and passing tests alone do
not prove that a changed sole guard's failure is contained.

Read [execution-profiles.md](references/execution-profiles.md) for impact boundaries, the compact
policy-2 decision format, legacy policy compatibility, upgrades and evidence rules. Missing
investigation cannot be treated as low risk. A work item's decision policy is fixed at creation.
Use roughly 6:3:1 as an observational target across tasks, never a quota that weakens risk ratings.
File count, line count, a test request or a Markdown extension alone never select the profile.
Behavior-changing Skill/AGENTS/CI edits require the same risk investigation as code.

Explicit `standalone-script` and `status-only` classifications retain `investigate →
script-record/status-record → validate` and their existing factual promotion checks. They never
claim a review ran. A v2 record still requires a valid profile decision. No-change work omits
`implement`; the profile's remaining verification/review gates apply.

## Scope and execution discipline

1. Execute the authorized task only. Establish scope and acceptance from the user's instructions
   and repository evidence; ask only when a material ambiguity cannot be resolved there.
2. State intended mutations and the rollback path before editing or other side effects. Obtain
   explicit authorization for irreversible actions. Preserve unrelated user changes.
3. Use `inspect/reproduce → implement → verify`. Choose verification that actually establishes
   acceptance, and report real command output. Never fabricate results or report skipped roles
   as executed. `diff-check` means inspect scope, correctness and verification sufficiency.
4. Protect secrets. Never print passwords, tokens, private keys or sensitive environment values.
5. Do not call an out-of-scope phase or create a formal artifact merely to satisfy a template.
   Record an inapplicable technical checklist item with its concrete reason.
6. Keep one writer unless file sets are proven disjoint. Read-only strict reviewers may run in
   parallel without seeing peer reports; only the judge receives all raw reports.

## Verification proportional to the change

Light removes review roles, not failure-path verification. Before recording `verify: pass`,
identify the changed behavior's success path and the relevant failure/recovery or cleanup path.
Use a few concrete observations in existing test/command evidence; a separate report is not
required. For async state, request ownership, retries or cancellation, read
[verification.md](references/verification.md) and verify that invalidating stale work also leaves
the current task usable after rejection, retry or disposal. A green happy-path test is not enough.

If a bounded verification gap remains, record `direct_verification: false`, explain it and select
at least standard for an independent general review. Unknown critical consequences require strict
or further investigation. Review does not turn an untested behavior into a verified claim.

## Subskill routing

For light/standard, the main agent records `routing.scenario`, `phase` and `method` directly.
Load scenario/method guidance as needed; no separate routing report or role dispatch is required.
Invoke QA when the actual testing task requires strategy, setup or integration/E2E execution.
Running a relevant existing test does not itself require a QA strategy artifact.

Strict code work requires completed structured handoffs from `scenario-standards`,
`coding-tactics` and `qa-suite` before implementation. Architecture impact additionally requires
`architecture-principles`; it is also a reason to recheck the risk profile. Handoffs retain their
existing fields as documented in [ledger-format.md](references/ledger-format.md), with v2 method
also recorded at `routing.method`. Internal calls inherit the authorized scope and acceptance;
they do not repeat a confirmation already supplied by the user. Method selection and execution
remain separate decisions. Missing required strict handoffs block implementation.

## Roles and gates

Load a role contract only when that profile requires its dispatch. The shared dispatch and identity
rules in [agents/README.md](agents/README.md) apply to actual subagents, not to main-agent work in
light/standard. Record who actually performed each step. The main agent can implement, verify,
self-check and fix a standard item; its independent reviewer provides a fresh review of the current
revision. Completion-evaluator, separate self-reviewer, review-judge and fixer roles are mandatory
only in strict (and in the unchanged legacy code pipeline).

For strict, preserve the barriers: implementer → evaluator pass → self-review plus independent
security/correctness reviews → judge → optional exclusive fixer → Mode B rejudge → final evaluator.
All dispatched roles receive their full canonical contracts and required inputs. Built-in role
resolution must pass the capability probe; otherwise use the canonical skill contract. Serial
subagent dispatch is the fallback when parallel dispatch is unavailable. If a required subagent
cannot be run, record the failure and escalate; never claim its gate passed.

**P0/P1 block completion; P2/P3 never block.** In standard, actionable review failures lead to a
narrow main-agent fix, new verification and re-review by the same independent reviewer. Conflicting
or unresolved opinions needing adjudication require an upgrade to strict. In strict, the judge
owns findings and fix acceptance. Preserve review-fix budget 3, execution retries 3, and consecutive
autonomous answer/fix budgets 2. An upgrade must not reset those counters.

## Recording (script-only)

Never write or edit ledger JSON. `scripts/wf.py` is the only writer: it appends hash-chained
records to `<work-item>.events.jsonl`, collects the facts itself (git tree state, command exit
codes and durations, report hashes, parsed role outputs) and rebuilds `<work-item>.json` after
every change. Requests that would create an invalid ledger are refused and kept as `rejected`
records. `S=workflow-orchestrator/scripts` below.

```bash
python3 $S/wf.py start --title "..." --kind feature        # prints the id; export SHIPMATE_WORK_ITEM=<id>
python3 $S/wf.py decide --profile light --decision @$TMPDIR/decision.json --scenario bug-fix --phase backend --method tdd
python3 $S/wf.py run --expect fail -- <test command>            # TDD only: the new test fails first
# edit files, then:
python3 $S/wf.py step implement                              # snapshots the changed files, advances the revision
python3 $S/wf.py run --step verify -- <test command>         # executes and records exit code/output
python3 $S/wf.py step verify                                 # outcome computed from the recorded runs
python3 $S/wf.py step diff-check --outcome pass              # your judgment; diff facts are added by the script
python3 $S/wf.py finish                                      # adds validate, runs full validation, ends done
```

- standard: after diff-check, `transition --to reviewing`; `dispatch --role independent-reviewer
  --lens general` → run the reviewer → `collect --dispatch N --report FILE` → `step review
  --dispatch N` → `finish`. P0/P1 → `transition --to needs_fix`, fix, `step fix`, verify,
  diff-check, `transition --to reviewing`, fresh dispatch of the same reviewer.
- strict: every role output enters through `dispatch` + `collect`; the evidence steps
  (`implement`, `evaluate`, `review`, `judge`, `fix`, `rejudge`, `final-evaluate`) take
  `--dispatch N`, and their outcomes are parsed from the role's output contract. An unparseable
  report is refused; `collect --outcome` is a recorded fallback, not the normal path.
- Subskills record their handoffs with their own `scripts/shipmate_record.py note` (scope,
  method, qa-strategy, decision); routing and handoffs are derived from those notes.
- Evidence is current only for the tree it was recorded on. Editing files after verify or a
  review makes later steps refuse until `step implement`/`step fix` records the new revision.
- `--kind` is a free label for the task list; use the scenario spelling (`bug-fix`, `feature`,
  `refactor`, ...). `decide` records the `investigate` step; there is no separate command.
- Keep helper inputs (`decision.json`, saved role reports) outside the repository, e.g. under
  `$TMPDIR`: every file in the working tree counts as part of the measured change.
- Decision `evidence` entries are source references such as `path/to/file.py:42`; the script
  records how many resolve to existing files.
- `run` exits with the command's own code (a met `--expect fail` still exits non-zero) and prints
  `met=` on stderr. `--step verify` marks runs that `step verify` evaluates.
- Save a dispatched role's final reply verbatim to a file and pass it to `collect --report`.
- `wf.py status` shows completed, pending and remaining steps, validation errors and the facts.
- Data lives under `${XDG_DATA_HOME:-~/.local/share}/workflow-orchestrator/`, or the legacy
  `dev-workflow/` when only that exists. If it is not writable the scripts exit 4; never redirect
  `XDG_DATA_HOME`.

## Evidence and completion

`wf.py` keeps the append-only history. Every mutation advances `change_revision`; current verification
and review evidence must identify that revision. Upgrades only move light → standard → strict
(or light → strict), with reason, source evidence and a new risk decision. Keep valid existing work;
strict implementers may explicitly inspect/adopt it without claiming they originally wrote it.
After relevant edits, repeat affected checks and review gates. Earlier reports remain history and
cannot prove the new diff passed. A ledger that differs from what the scripts build from its
intact record log fails validation.

The shared resolver in `scripts/_workflow_steps.py` determines required steps, evidence, transitions,
roles and subskills for validation and progress. Omitted profile steps are `skipped` with a reason,
never `done`. The schema and examples are in [ledger-format.md](references/ledger-format.md).
`wf.py finish` refuses until the ledger is complete and valid. Both commands must also exit 0:

```bash
python3 workflow-orchestrator/scripts/validate_workflow.py check-ledger <ledger.json>
python3 workflow-orchestrator/scripts/validate_workflow.py check-coverage <ledger.json>
```

The scripts use Python 3.9+ standard library; no environment setup or installation is required.
Use `self-check` to check tables, `index_workflow.py` for the task index, `serve_workflow.py` for the
live dashboard, and `visualize_workflow.py` / `render_workflow.py` for ledger-derived exports.
Start a dashboard only when it helps the requested delivery. Ledger storage and invocation details
are in [ledger-format.md](references/ledger-format.md); do not invent a separate visualization.

Return a concise result, changed-file/diff summary, actual verification commands and outcomes,
remaining material limitations, and a ✓/✗ checklist against every requested requirement. Do not
claim complete while any required item or gate is outstanding.

Further detail is loaded on demand: [execution profiles](references/execution-profiles.md),
[state machine](references/workflow-state-machine.md), [severity and budgets](references/severity-and-gates.md),
[parallel dispatch](references/parallel-dispatch.md), and [role contracts](agents/README.md).
