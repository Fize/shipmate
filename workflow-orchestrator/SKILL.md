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
  version: "3.0.1"
  openclaw:
    emoji: "🧭"
    requires:
      bins:
        - python3
---

# workflow-orchestrator

## Execution Profile

Inspect code, call paths, checks, and acceptance criteria before editing, then pick the lowest sufficient profile. New work items are created only via `scripts/wf.py` (root `schema_version: 3`, `profile_decision.policy_version: 2`). Existing v1/v2/unversioned ledgers keep their original protocol; never migrate them silently. Legacy `routing.tier` is informational only.

Keep `scenario` (technical concerns), `execution_profile` (steps & roles), and `method` (how to implement) separate.

| Profile | Admission | Path | Mandatory subagents |
|---|---|---|---|
| `light` | All incremental risks low; clear acceptance, bounded impact, direct verification, reversible | investigate → implement → verify → diff-check → validate | none |
| `standard` | Bounded medium impact or non-critical verification gap | investigate → implement → verify → diff-check → independent review → validate | one `independent-reviewer` (`general` lens) |
| `strict` | Material high impact to authority, integrity, recovery, or key external ops; unresolved critical impact | investigate → implement → verify → diff-check → evaluate → parallel review → judge → final-evaluate → validate | implementer, completion-evaluator, self-reviewer, indep security & correctness reviewers, review-judge; fixer on failure |

- Above-minimum profile requires explicit `profile_override` reason + evidence. Do not pick `strict` just to feel safe.
- Permission, containment, sensitive-data, or destructive changes: apply `references/authority-boundaries.md` before choosing `standard` vs `strict`.
- Details & upgrades (light → standard → strict, never backward): `references/execution-profiles.md`. Rough 6:3:1 is observational only, never a quota.
- `standalone-script` and `status-only` keep `investigate → script-record/status-record → validate`. No-change work omits `implement`.

## Core Discipline

1. Execute authorized scope only; ask only for unresolvable material ambiguity.
2. State intended mutations and rollback path before editing; obtain explicit authorization for irreversible ops.
3. `inspect/reproduce → implement → verify`. Report real command output; never fabricate results or claim skipped roles ran.
4. Never print secrets, tokens, private keys, or sensitive env values.
5. Do not create formal artifacts solely to satisfy a template; mark inapplicable checklist items with factual reasons.
6. One writer unless file sets are disjoint. Strict reviewers run read-only in parallel without peer reports; only the judge sees all raw reports.

## Verification

`light` removes review roles, not failure-path checks. Verify both success and relevant failure/recovery/cleanup paths. For async state, retries, ownership, or cancellation, read `references/verification.md`. Bounded verification gaps require `direct_verification: false` and at least `standard`.

## Subskill Routing

- `light`/`standard`: Main agent records `routing.scenario`, `phase`, and `method` directly; invoke `/qa-suite` only when strategy, setup, or integration/E2E execution is needed.
- `strict`: Completed structured handoffs from `scenario-standards`, `coding-tactics`, and `qa-suite` (plus `architecture-principles` when architecture is impacted) are required before implementation. See `references/ledger-format.md`.

## Roles & Gates

Load role contracts from `agents/README.md` only when dispatched. Record who actually performed each step.

- `strict` barriers: implementer → evaluator pass → self-review + indep security/correctness reviews → judge → optional exclusive fixer → Mode B rejudge → final evaluator. Serial dispatch is the fallback if parallel is unavailable.
- **P0/P1 block; P2/P3 never block.** `standard` P0/P1 → `needs_fix`, narrow fix, re-verify, same reviewer re-review. Adjudication conflicts require upgrade to `strict`.
- Budgets (never reset on upgrade): review-fix `3`, execution retries `3`, consecutive autonomous answer/fix `2`.

## Recording (`wf.py` only)

Never hand-edit ledger JSON. `S=workflow-orchestrator/scripts`:

```bash
python3 $S/wf.py start --title "..." --kind feature        # export SHIPMATE_WORK_ITEM=<id>
python3 $S/wf.py decide --profile light --decision @$TMPDIR/decision.json --scenario bug-fix --phase backend --method tdd
python3 $S/wf.py run --expect fail -- <test command>       # TDD red
python3 $S/wf.py step implement
python3 $S/wf.py run --step verify -- <test command>
python3 $S/wf.py step verify
python3 $S/wf.py step diff-check --outcome pass
python3 $S/wf.py finish
```

- `standard`: after `diff-check`, `transition --to reviewing` → `dispatch --role independent-reviewer --lens general` → `collect --dispatch N --report FILE` → `step review --dispatch N` → `finish`.
- `strict`: every role output enters via `dispatch` + `collect`; evidence steps (`implement`, `evaluate`, `review`, `judge`, `fix`, `rejudge`, `final-evaluate`) take `--dispatch N`. Save each role's final reply verbatim for `collect --report` (`--outcome` is a recorded fallback only).
- `decide` records the `investigate` step (no separate command). Decision `evidence` entries should be source references like `path/to/file.py:42` so the script can verify file resolution.
- `run --expect fail` exits with the command's own code (so a met expected failure still exits non-zero) and prints `met=` on stderr; pass `--step verify` to mark runs evaluated by `step verify`.
- Subskills record handoffs via their `scripts/shipmate_record.py note`.
- Keep helper inputs (`decision.json`, role reports) outside the repo (e.g. `$TMPDIR`).
- Edits after `verify` or review invalidate later steps until `step implement`/`step fix` records the new revision.
- `wf.py status` shows progress and validation errors. Storage: `${XDG_DATA_HOME:-~/.local/share}/workflow-orchestrator/` (exit 4 if unwritable; never redirect `XDG_DATA_HOME`).

## Validation & Completion

Both must exit 0 before declaring done (`wf.py finish` enforces completeness):

```bash
python3 workflow-orchestrator/scripts/validate_workflow.py check-ledger <ledger.json>
python3 workflow-orchestrator/scripts/validate_workflow.py check-coverage <ledger.json>
```

Helpers (stdlib Python 3.9+): `self-check`, `index_workflow.py`, `serve_workflow.py`, `visualize_workflow.py`, `render_workflow.py`.

Final reply: concise result, changed files/diff summary, actual verification commands/outcomes, material limitations, and ✓/✗ checklist against requirements.

References (load on demand): `references/execution-profiles.md`, `references/workflow-state-machine.md`, `references/severity-and-gates.md`, `references/parallel-dispatch.md`, `references/ledger-format.md`, `agents/README.md`.
