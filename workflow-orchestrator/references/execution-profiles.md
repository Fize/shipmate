# Execution profiles (schema v2 and v3)

The ledger root owns `schema_version: 2` (hand-recorded) or `3` (script-produced by `wf.py`;
same rules, see [ledger-format.md](ledger-format.md)). `work_item.execution_profile` is its only
gate selector.
The root version is passed explicitly into the shared resolver; profile-like fields in v1 never
change its legacy path. Unknown versions, profiles, checks or missing evidence fail validation.

## Admission and impact policy (new work)

New work (schema v3 via `wf.py decide`, or hand-recorded v2) sets `profile_decision.policy_version: 2`. Inspect the actual diff,
callers, failure impact and relevant checks before deciding. Select the lowest sufficient
profile. A risk domain being involved is not itself high impact. Missing investigation is
not evidence of low impact; investigate first. Clarify material missing requirements before
implementation. Review cannot replace a clear task or make an unresolved failure acceptable.

`profile_decision` requires `rationale`, shared non-empty source `evidence`, `risk_checks`
and `light_eligibility`. Keep exactly these risk domains:

```text
security, funds, sensitive_data, migration, concurrency, transactions,
retry_behavior, public_contract, runtime_dependencies, production_behavior,
external_side_effects, irreversible, large_blast_radius, uncertainty
```

Classify **the incremental change's impact**, not the importance of the surrounding system:

| Level | Meaning | Minimum profile |
|---|---|---|
| `low` | Inspected local impact; relevant boundaries unchanged; direct verification and rollback available | light if eligible |
| `medium` | Bounded state/contract changes or verification gaps need an independent check; containment is evidenced | standard |
| `high` | Material risk to authority, data integrity, recovery or important external operations; or unresolved critical impact after inspection | strict |

Each low check is `{"level": "low"}` and shares the decision's investigation evidence. It may
add a non-empty `evidence` array. Each medium/high check has **exactly** `level`, non-empty
`impact` and `controls` strings, and non-empty `evidence` source references. Explain the actual
failure consequence and how it is contained, verified or recovered. Controls do not automatically
reduce high impact. Unknown levels and missing domains/evidence are invalid; do not invent low
ratings. Unresolved critical impact is recorded as high `uncertainty` with investigation evidence.

`light_eligibility` always contains exactly `clear_acceptance`, `bounded_impact`,
`direct_verification`, `reversible`, each an explicit boolean supported by shared evidence.
All low + all four true selects light. Any medium, or a non-critical eligibility gap, selects
standard. Any high selects strict. Explain eligibility gaps in the rationale. An unclear user
requirement still needs clarification; choosing standard is not a substitute.

To choose above that minimum, add `profile_override` with exactly a specific non-empty `reason`
and non-empty `evidence` references, such as an explicit user request or a reviewer conflict.
An override cannot select below the minimum or bypass gates. Do not use a generic preference for
more review as the reason. Initial selection follows investigation; subsequent profiles only
upgrade. A repaired high-risk item keeps its selected gates and original decision history.

### Domain boundaries and examples

| Domain | Usually low/medium after inspection | High-impact trigger |
|---|---|---|
| security / sensitive_data | Existing authorized view, metadata or escaped text rendering with access/collection/storage boundaries unchanged | Material expansion of effective authority/exposure, or an uncontained critical enforcement failure; see authority-boundaries.md |
| funds / transactions | Read-only display or bounded internal writes under unchanged transaction guarantees | Monetary correctness, important multi-resource atomicity or durable integrity can fail |
| concurrency / retry_behavior | Local view polling, stale response guard or bounded timer change with direct tests and no durable/shared ownership changes | Cross-session ownership, job isolation, recovery or duplicate important external operations |
| migration | Reversible additive schema change with known readers/writers and a tested recovery path | Destructive conversion, significant data loss or incompatible concurrent readers/writers |
| public_contract | Compatible internal endpoint/field addition with inspected consumers | Material breaking behavior for existing external consumers or authority/write semantics |
| runtime_dependencies | Bounded dependency update with inspected use and direct platform checks | Privileged execution, critical native loading or broad compatibility impact without containment |
| production_behavior / external_side_effects | Local code change under an existing bounded operation contract | Significant rollout/configuration effects, changed recipient/authorization or duplicate/irreversible external actions |
| irreversible / large_blast_radius | Local source rollback or contained recoverable behavior | Material loss without recovery or failure propagating across services/users/data |
| uncertainty | A bounded verification gap that independent review can address | Critical impact remains unresolved after targeted investigation |

For a local stale-response fix, light is appropriate when ownership boundaries stay unchanged and
acceptance is directly verified; use standard for bounded lifecycle coordination needing review.
An additive endpoint alone does not force strict. A task involving credentials still needs strict
if it changes credential handling or access boundaries. Assess interacting medium risks together:
upgrade when their combined failure has high impact, not simply because multiple domains appear.

For standard/strict boundary decisions involving permissions or critical side effects, read
[authority-boundaries.md](authority-boundaries.md). A representation change within an existing
namespace may preserve intended authority while still needing strict if it changes the sole
runtime guard against private-file exposure. Standard requires evidenced bounded consequences,
not just an unchanged root list, a reversible source diff or confidence in tests. Material grants
to new principals/resources/actions remain strict even when the user authorized the feature.

Keep lightweight records compact: investigation plus a combined implement/verify/diff-check/
validate event is sufficient when the real evidence permits it. Reuse actual diff/command-output
references instead of making separate reports for each low check. Load only the selected roles.
A relevant existing check or direct observable behavior can establish acceptance; do not create
new tests, QA strategy documents or dashboards solely to satisfy a template.

A light:standard:strict ratio around 6:3:1 is a monitoring goal, never a quota or a classifier input.
Use the existing task index's initial/final profiles, policy version and upgrade reasons to inspect
a subsequent batch. Keep policy-1 records separate when comparing distributions. A heavily risky
batch may legitimately differ; never split tasks or understate impact to achieve the ratio.

### Establishing direct verification

For light admission, direct verification covers the affected contract, including relevant negative
outcomes and the state after them. Link the actual evidence when recording verify/diff-check. For
stateful async changes use [verification.md](verification.md); do not infer full behavior from
only a final success snapshot. If the checks expose a defect, fix it within the authorized scope
and repeat affected checks before completing, even when the ledger structure is already valid.

A bounded cross-consumer compatibility change may use standard when local tests cannot establish
a consumer/lifecycle interaction and a fresh reviewer can assess that gap. A user request for
independent compatibility review also justifies standard with an evidenced profile_override when
the inspected minimum is otherwise light. Neither circumstance requires separate evaluator,
security/correctness review groups or a judge. Disclose unavailable runtime/consumer checks;
never claim that a reviewer actually ran them. Do not create uncertainty or invent missing
consumers merely to obtain a standard example or hit a target proportion.

### Compatibility

Absent or explicit `policy_version: 1` preserves the original schema-v2 policy: each fixed risk
check is exactly `{"present": false, "evidence": ["source reference"]}`; any true requires strict.
Light requires all four eligibility flags true. Original policy permits standard/strict choices
without an override, and that historical behavior is unchanged. Never reinterpret or migrate an
old record. Unknown/non-integer policy versions fail validation. The policy version is fixed for
the entire work item, including its initial decision, upgrades and final decision; changing the
marker or switching formats mid-task is rejected. Old validators reject policy-2 risk shapes.
No-version/schema-v1 ledgers continue their legacy protocol.

## Steps and actors

| Profile | Required steps, in order | Actor rules |
|---|---|---|
| light | investigate, implement, verify, diff-check, validate | main |
| standard | investigate, implement, verify, diff-check, review, validate | main except `review`: indep:general |
| strict | investigate, implement, verify, diff-check, evaluate, review, judge, final-evaluate, validate | main investigation/diff-check/collection/validation; implementer implementation/verification; completion-evaluator evaluations; review-judge adjudication |

Strict `reviewers` contains `self`, `indep:security`, `indep:correctness`, and optional distinct
recognized specialist lenses. Its collected review evidence references a report for every roster
member. Standard's roster is exactly `["indep:general"]`: one independent reviewer covers
correctness, verification sufficiency, security and other relevant risks. It receives no peer
reports. Separate evaluator, self-reviewer and judge roles do not apply to standard or light.

For an explicit status/script record use the existing three-step specialized flow and factual
classification checks. Without code changes, omit implement; all other profile obligations apply.

## Evidence and repair

Every event explicitly records its `execution_profile` and non-negative integer `change_revision`.
The first event is `null → active`, revision 0, step investigate, with its `profile_decision`.
Each actual implement/fix mutation advances the revision by one. A mutation and its verification
may be recorded on the same event in execution order. No step is inferred from states in v2.
A control-only event such as a profile upgrade may omit step/evidence.

Every recorded step has a matching `evidence[step]` snapshot:

```json
{"revision": 1, "outcome": "pass", "actor": "main", "references": ["command-output.txt"]}
```

The references must locate real commands, outputs, diffs or reports; the validator checks their
structure and consistency, while the executing/reviewing agents inspect their content. JSON alone
does not prove that a referenced command ran. Verification failures cannot be marked pass.
All evidence for a step matches its event revision; current gates must match the latest revision.
Investigation remains useful history. Fresh verification and diff-check are required after edits.

A review result also includes explicit boolean `p0`, `p1`, `requires_adjudication`. Its outcome is
`fail` only for verified P0/P1 and transitions reviewing → needs_fix. Standard fixes are performed
by main: needs_fix → reviewing records fix, verify, diff-check at the new revision with the same
reviewer roster; reviewing → done records the fresh review and validate. Never remove a blocking
finding unilaterally. `requires_adjudication: true` requires strict before completion.

Strict failures retain judge/fixer ownership: reviewing → needs_fix records the failing review
and judge; needs_fix → reviewing records fixer fix, verification and main diff-check at the new
revision; reviewing → done records rejudge, final-evaluate, validate. The current Mode B decision
verifies the actual diff and closes each original finding. Original implementation/evaluation/
reviews remain historical coverage; they are not current evidence for the edited revision.
Strict current evidence after a fix requires fix, verify, diff-check, rejudge, final-evaluate,
validate. New scope or risk beyond Mode B requires fresh evaluation/review, not wider ad hoc fixes.

## Monotonic upgrades

On an active → active event use reason `profile-upgrade` and:

```json
{"from": "light", "to": "strict", "reason": "Found changed transaction behavior",
 "evidence": ["src/transaction.py:42"], "decision": {"policy_version": 2, "rationale": "...", "evidence": ["..."], "risk_checks": {}, "light_eligibility": {}}}
```

This is the `profile_upgrade` object; `decision` must contain the complete checks above and the same policy version as the initial
decision, not the abbreviated illustration. Update work_item's final profile/decision to match the event history.
The upgrade does not itself mutate code or consume/reset retry/fix budgets. From reviewing, first
record an explicit rollback to active, then upgrade. Never downgrade or restart the ledger.

Existing valid code may be retained. After promotion to strict, an implementer can record
`implement` at the existing revision with `action: "adopt"` and real inspection references. This
proves inspection/adoption of existing work, not that the implementer originally wrote it.
The remaining strict gates must run for the current revision; prior light/standard verification
can count only when still valid and attached to that revision. Skipped evaluator/judge gates
must be filled, never fabricated. The final work_item.change_revision matches the last event.

## Compatibility and progress

No-version / explicit version 1 ledgers use their existing state, routing, roster and coverage
checks. No automatic migration is performed. Mixed root/work-item version fields are rejected in
v2. `routing.tier`, if retained in v2, cannot choose a path or suppress QA/review.

Both validation commands consult the same resolver and enforce v2 state and evidence checks.
Progress is derived from current passing evidence; profile omissions appear as skipped/not
applicable. Invalid v2 metadata produces a progress error, never a fallback light path.
Progress also checks the final profile's actor and review-report obligations and their ordered
prerequisites. An earlier-profile pass is retained only when it satisfies those current
obligations. After repairs, the current fix/rejudge sequence replaces the superseded historical
gates in the progress checklist. Standard/strict may end needs_fix → escalated with an explicit
reason when the repair budget is exhausted, preserving the unresolved findings in history.
