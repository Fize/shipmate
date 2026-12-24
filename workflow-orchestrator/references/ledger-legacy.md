# Legacy Ledger Schemas (v1 / v2)

Hand-recorded historical ledger formats retained for read/validation compatibility. For new work (schema v3, script-produced), see [`ledger-format.md`](ledger-format.md).

## Schema version 2 (hand-recorded, legacy)

V2 ledgers put `"schema_version": 2` **only at the root** beside `work_item` and `events`,
and `"policy_version": 2` inside every `profile_decision`. Schema version defines the event/gate
format; decision policy version defines risk admission. The policy version stays fixed throughout
a work item. Absent/explicit policy 1 preserves the original boolean-risk admission; do not migrate
old records. See [execution-profiles.md](execution-profiles.md) for both supported policies.
Unknown/non-integer versions and a second version inside work_item are rejected. No-version and
explicit version 1 ledgers retain the legacy sections below; no automatic migration is performed.

| Required work_item field | Type | Meaning |
|---|---|---|
| `execution_profile` | light / standard / strict | Sole v2 gate selector; routing.tier, if retained, is informational |
| `profile_decision` | object | Final policy version, rationale, shared evidence, complete impact checks and eligibility; see [execution-profiles.md](execution-profiles.md) |
| `change_revision` | non-negative integer | Final revision, matching the last event |
| `routing` (code work) | object | scenario, phase, method, architecture_required, required, used, handoffs |

A compact policy-2 admission example (all fixed domains are still inspected):

```json
{
  "policy_version": 2,
  "rationale": "Local view change; existing data and authority boundaries unchanged",
  "evidence": ["source-inspection.txt", "scope.diff"],
  "risk_checks": {
    "security": {"level": "low"}, "funds": {"level": "low"},
    "sensitive_data": {"level": "low"}, "migration": {"level": "low"},
    "concurrency": {"level": "low"}, "transactions": {"level": "low"},
    "retry_behavior": {"level": "low"}, "public_contract": {"level": "low"},
    "runtime_dependencies": {"level": "low"}, "production_behavior": {"level": "low"},
    "external_side_effects": {"level": "low"}, "irreversible": {"level": "low"},
    "large_blast_radius": {"level": "low"}, "uncertainty": {"level": "low"}
  },
  "light_eligibility": {
    "clear_acceptance": true, "bounded_impact": true,
    "direct_verification": true, "reversible": true
  }
}
```

This decision selects light. Medium/high entries additionally require impact, controls and source
evidence; choosing above the calculated minimum requires `profile_override` reason and evidence.
The existing index exposes `profile_policy_version`, `initial_execution_profile`, final
`execution_profile`, `profile_reason` and `profile_upgrades` for comparisons; it does not enforce
any target proportion. Historical records stay unchanged.

Light/standard may record routing directly with empty required/used arrays and an empty handoffs
object. Strict requires completed scenario-standards, coding-tactics and qa-suite handoffs;
architecture_required additionally requires architecture-principles. Existing handoff fields
listed below remain in force for strict, except tier is informational. routing.method is mandatory
for v2 code work and identifies the independent implementation-method decision.

Every event records execution_profile, change_revision, from and to. The first event is
null → active at revision 0 with investigate and the initial profile_decision. An upgrade event
records a new decision in profile_upgrade; the final work_item decision must match that history.
Mutation revisions advance by one and never roll back. A strict implementer adopting existing
work after promotion uses implement evidence with action=adopt at the existing revision.

Every explicitly recorded step has exactly one evidence snapshot, e.g.:

```json
{"from": "active", "to": "done", "execution_profile": "light", "change_revision": 1,
 "is_complete": true, "has_code_change": true,
 "step": ["implement", "verify", "diff-check", "validate"],
 "evidence": {
   "implement": {"revision": 1, "outcome": "pass", "actor": "main", "references": ["diff.patch"]},
   "verify": {"revision": 1, "outcome": "pass", "actor": "main", "references": ["check-output.txt"]},
   "diff-check": {"revision": 1, "outcome": "pass", "actor": "main", "references": ["diff-review.txt"]},
   "validate": {"revision": 1, "outcome": "pass", "actor": "main", "references": ["validator-output.txt"]}
 }}
```

This is a terminal-event example; the ledger must also include the full work_item and initial
investigation/decision event. References must identify actual evidence, not planned commands.
Gate snapshots must refer to the current change revision. V2 does not infer missing step data
from states. Light/standard must not carry evaluation/judge snapshots claiming skipped roles ran.

Standard review evidence uses actor indep:general and explicit p0, p1, requires_adjudication
booleans. Strict review collection uses actor main and additionally contains `reports` keyed by
every reviewer in the entry roster, each with revision, outcome and non-empty references. The
roster must include self, indep:security and indep:correctness. The judge and evaluator steps use
their actual role identities. A failing review/judge with verified P0/P1 records outcome=fail and
enters needs_fix; standard repairs return to the same independent reviewer, while strict repairs
use fixer and Mode B rejudge. See [execution-profiles.md](execution-profiles.md) for all actors,
upgrade fields and current-evidence replacement after repair.

Both `check-ledger` and `check-coverage` validate the shared v2 contract, transitions, roster,
evidence order and revision validity. Missing or unknown profile/risk evidence fails both commands.
Profile-omitted steps appear as skipped/not applicable in progress, never completed. Failed
evidence and evidence for earlier revisions do not appear as a current passing gate.

## Legacy top-level shape (no version or version 1)

```jsonc
{
  "work_item": { "id": "wi-1" },
  "events": [ /* one object per state transition, in order */ ]
}
```

| Field | Type | Required | Meaning |
|---|---|---|---|
| `work_item` | object | yes | Identifies the work item and carries optional task metadata (below). |
| `work_item.id` | string | yes | Work item identifier, shown in report titles and validator output. |
| `events` | array | yes | Ordered list of state transitions for the work item. |

### Optional `work_item` metadata (for the task list / statistics)

The scripts ignore these fields, but the HTML report and task index surface them, and they are
what a "what did I work on this week" summary needs. Record them when starting a work item:

| Field | Type | Meaning |
|---|---|---|
| `title` | string | One-line human summary of the task (shown in the task list). |
| `kind` | string | Task category for statistics, e.g. `feature` / `bugfix` / `refactor` / `chore` / `standalone-script`. |
| `started_at` | number | Unix epoch seconds when the agent started the item. Falls back to the first event's `t`. |
| `completed_at` | number | Unix epoch seconds when the item reached `done`. Falls back to the last `done` event's `t`. |
| `changed_files` | array of string | Files touched by the task (for change-scope stats). |
| `routing` | object | Structured subskill-routing decision and handoffs. Required when any event declares `has_code_change: true`; status-only may use tier `L1-status-only` without subskill handoffs. |
| `agent_resolution` | array | Optional, sanitized record of built-in-versus-skill role resolution attempts; observational only and never a gate. |
| `change_class` | string | `none`, `status-only`, `standalone-script`, or `code`; explicit classification distinguishes independent scripts and no-behavior changes from code changes. |
| `status_only` | object | Required for `change_class: "status-only"`; records the reason and all promotion checks, which must be explicitly false. |
| `standalone_script` | object | Required for `change_class: "standalone-script"`; records the arbitrary script path, actual command, exit code, outcome, result, and promotion checks. |

### `work_item.routing` schema

The routing object makes subskill invocation machine-visible. A prose reference such as
"follow scenario-standards" does not satisfy this metadata.

| Field | Type | Required | Meaning |
|---|---|---|---|
| `scenario` | string | yes for code changes | `greenfield` / `feature` / `bug-fix` / `refactor` / `deploy` |
| `phase` | string | yes for code changes | `requirement` / `architecture` / `backend` / `frontend` / `devops` |
| `tier` | string | yes for routed changes | `L1` / `L1-status-only` / `L1-standalone-script` / `L2` / `L2-observability` / `L3`; L3 is the default for logic or dependency changes |
| `architecture_required` | boolean | yes for code changes | Whether architecture-principles is required for this item |
| `required` | array of string | yes for code changes | Required subskills; always includes `scenario-standards` and `coding-tactics`; L3 also includes `qa-suite`; architecture-required items include `architecture-principles` (legacy names accepted for compatibility) |
| `used` | array of string | yes for code changes | Subskills actually routed; must contain every item in `required` |
| `handoffs` | object | yes for code changes | One complete structured handoff per required subskill |
| `observability` | object | required when `tier` is `L2-observability` | Safety classification for lightweight log/metric/trace-only changes (schema below) |

Each required handoff must contain `status: "complete"` and the fields below. The `scenario-standards`
handoff also includes `tier`, which MUST match `routing.tier`.

- `scenario-standards`: `tier`, `scenario`, `phase`, `scope_boundary`, `affected_files`, `acceptance_criteria`, `non_goals`.
- `coding-tactics`: `method` (`tdd`, `bdd`, `api-first`, `security-first`, or `direct`) and a non-empty `checkpoints` array.
- `qa-suite`: `project_profile`, non-empty `test_types`, `frameworks`, and `verify_commands` arrays, plus `gaps`.
- `architecture-principles`: non-empty `decision`, plus `principles_applied`, `tradeoffs`, and `open_questions` arrays.

When `change_class` is `standalone-script`, `work_item.kind` MUST be `standalone-script` and
`work_item.standalone_script` MUST contain non-empty `path`, actual `run_command`, integer
`exit_code`, `outcome` (`pass`, `fail`, or `reproduced`), non-empty sanitized `result`, and exactly
these boolean `promotion_checks`: `production_code_changed`, `dependency_changed`,
`dependency_used`, `persistent_side_effect`, `api_touched`, `security_touched`,
`concurrency_touched`, `deployment_touched`, `ci_touched`, `explicit_project_test_request`, and
`uncertain`. Every check must be present and `false`; missing, invalid, or true checks promote the
work to L3. The path may be anywhere; it is not restricted to a repository directory. A standalone
script does not require subskill routing, tests, or review, but it must record an actual run and
pass ledger/coverage validation. Adding or using a dependency, changing production code, or
uncertain scope is never standalone-script.

When `change_class` is `status-only`, `work_item.changed_files` MUST be non-empty and
`work_item.status_only` MUST contain exactly `reason` plus these boolean fields:
`behavior_changed`, `control_flow_changed`, `public_api_changed`, `data_model_changed`,
`dependency_changed`, `import_changed`, `auth_security_changed`, `concurrency_changed`,
`transaction_changed`, `retry_changed`, `external_call_changed`, `explicit_test_request`, and
`uncertain`. `reason` must be `format`, `text`, `comment`, or `version-metadata`; every boolean
must be present and `false`. Dependency or import changes, including adding or newly using a
package, are not status-only and must be routed as `L3`.

When `tier` is `L2-observability`, `routing.observability` is required and MUST contain exactly
these fields: `kind` (`log`, `metric`, `trace`, or `mixed`), `files` (integer `1..2`), and the
boolean safety fields `control_flow_changed`, `error_path_changed`, `public_api_changed`,
`data_model_changed`, `dependency_changed`, `auth_security_changed`, `concurrency_changed`,
`transaction_changed`, `retry_changed`, `external_call_changed`, `sensitive_data_logged`,
`hot_path`, and `explicit_test_request`. Every safety field MUST be present and `false`. Any true
value, invalid type, extra field, or promotion
condition means the work MUST be promoted to `L3` (and routed through the full QA blueprint as
applicable), not recorded as `L2-observability`.

Example:

```json
{
  "routing": {
    "scenario": "feature",
    "phase": "backend",
    "tier": "L3",
    "architecture_required": false,
    "required": ["scenario-standards", "qa-suite", "coding-tactics"],
    "used": ["scenario-standards", "qa-suite", "coding-tactics"],
    "handoffs": {
      "scenario-standards": {
        "status": "complete",
        "tier": "L3",
        "scenario": "feature",
        "phase": "backend",
        "scope_boundary": ["src/api/users.ts"],
        "affected_files": ["src/api/users.ts", "src/api/users.test.ts"],
        "acceptance_criteria": ["returns a validated user response"],
        "non_goals": ["no database schema change"]
      },
      "qa-suite": {
        "status": "complete",
        "project_profile": {"language": "TypeScript", "platform": "backend"},
        "test_types": ["unit", "integration"],
        "frameworks": ["vitest"],
        "verify_commands": ["npm test"],
        "gaps": []
      },
      "coding-tactics": {
        "status": "complete",
        "method": "tdd",
        "checkpoints": ["red", "green", "refactor"]
      }
    }
  }
}
```

For code-change ledgers, `validate_workflow.py check-ledger` and `check-coverage` reject missing,
unknown, incomplete, or contradictory routing metadata. `L2-observability` routing normally lists
only `scenario-standards` and `coding-tactics` in `required` and `used`; it skips `qa-suite` and
`architecture-principles` unless promoted. Old no-code ledgers remain readable.

### Optional `work_item.agent_resolution` schema

When role dispatch considers runtime-provided subagents, record each attempted resolution in an
optional `agent_resolution` array. This metadata is runtime-neutral and must not contain secrets,
full sensitive prompts, or private credentials.

| Field | Type | Required | Meaning |
|---|---|---|---|
| `role` | string | yes | One canonical role id: `implementer`, `completion-evaluator`, `self-reviewer`, `independent-reviewer`, `review-judge`, or `fixer`. |
| `source` | string | yes | `builtin` or `skill`; identifies the execution source, not a replacement role name. |
| `candidate` | string | yes | Sanitized or opaque runtime candidate label, or the skill contract path. |
| `probe` | string | yes | `unsupported`, `eligible`, `verified`, `failed`, or `not_needed`. |
| `adapter` | string \| `null` | yes | `identity`, a named deterministic adapter, or `null`; adapters may not invent facts or gate results. |
| `outcome` | string | yes | `verified`, `fallback`, `failed`, or `blocked`. |
| `failure_reason` | string \| `null` | yes | Sanitized reason such as `unsupported`, `probe_failed`, `contract_invalid`, `runtime_error`, or `unsafe_side_effect`. |
| `evidence` | array of string | yes | Short, sanitized facts supporting the probe/outcome. |

A candidate must be resolved independently for each role. A successful probe is not a workflow step,
and this metadata cannot replace `step`, completion-evaluator, review-judge, reviewer fan-out,
or `check-ledger`/`check-coverage` validation. Existing validators may ignore this optional metadata;
state-machine and gate semantics remain unchanged.

---
