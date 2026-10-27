# Standard versus strict: authority and failure consequences

Use this when the diff touches authorization, filesystem containment, sensitive data, retries with
external effects, or irreversible state. Keep the existing policy-2 JSON format. Put the short
assessment and real source/test references in the existing rationale and impact/controls evidence;
do not create a new report or a checklist for every unrelated light task.

## 1. Compare effective authority

Describe before and after as **principal → resource namespace/data audience → permitted operation**.
Trace real callers and I/O/sink code. Compare the intended reachable namespace, not the number of
branches, accepted string spellings or configuration keys. A root intended to authorize all its
own descendants does not gain a new namespace merely because missing descendant spellings become
representable. Granting a caller an additional private archive, another tenant's records, write
instead of read, or access without the previous authorization is a material authority expansion.
It requires strict even when explicitly requested; authorization to implement is not risk removal.

## 2. Trace a concrete failure

Assume the changed check/parser/retry mechanism is wrong: what can the real caller read, change,
send or lose **before another unchanged boundary stops it**? Assess consequences, not just intent.

Independent containment must remain effective even if this changed mechanism returns an arbitrary
bad result. Evidence can include a call-path trace plus fault injection that bypasses the resolver
and demonstrates that the final I/O capability still rejects an outside read. The downstream
boundary must be unchanged, non-bypassable for all affected callers, and valid on the actual target
platform and operation. A second call to the same check, unchanged allowedRoots configuration,
a passing suite, an independent reviewer, a low estimated bug probability, or rollback of source
code is not an independent runtime boundary. Already disclosed private data cannot be recalled by
reverting source. A test harness's temporary directory is not a production sandbox.

Recovery controls count only when they prevent the material loss/effect or actually restore the
state within the established tolerance; an error message after disclosure or a retry after an
unprotected duplicate send does not contain that consequence. Do not assume that an OS/runtime
capability covers unsupported platforms, mounts, device operations or bypass paths.

## 3. Select the minimum sufficient profile

| Evidence from the incremental change | Minimum |
|---|---|
| Presentation only; no authority/enforcement change; directly verified and reversible | light if otherwise eligible |
| Intended authority preserved; a changed resolver/compatibility path has bounded consequences enforced by an unchanged independent boundary, or local recoverable state | standard |
| Materially broader authority, new exposure or weakened authorization | strict |
| Intended authority preserved but the changed mechanism is the sole guard and its failure can expose private resources, corrupt important data or produce irreversible external effects | strict |
| Critical failure consequences remain unknown after targeted inspection | strict or investigate further before proceeding |

State the actual bound/recovery and how it survives failure. Do not manufacture unknown consumers
to force an upgrade; inspect the relevant callers. Missing evidence is not proof of containment.
Multiple independent reviewers do not replace a missing runtime control. Conversely, merely
editing a file named permissions.go does not require strict when material consequences are
independently contained. No quota or task-size heuristic overrides these rules.

## Boundary examples

| Change | Independent failure evidence / authority delta | Profile |
|---|---|---|
| Display an already-authorized file's name differently | No changed guard, audience or I/O; direct UI check | light |
| Support missing descendants under the same workspace namespace; every read uses an unchanged root-scoped OS capability | A forced outside resolver result is rejected at actual I/O; capability is valid for the target platform/read operation | standard |
| The same descendant resolver feeds unrestricted os.ReadFile and is the only containment check | Forced outside result reads a private sentinel; root configuration being unchanged does not stop it | strict |
| Permit that caller to read a newly configured private archive root | Material new private resource namespace, even with correct prefix/symlink checks | strict |
| Retry a failed local preview request | No durable/external side effect; state released and next attempt succeeds | light or standard according to verification/coordination needs |
| Retry an external send without demonstrated duplicate protection | An early accepted request can repeat an important effect before recovery | strict |

The two resolver examples deliberately differ in their final I/O boundary, not in their function
name, fixture size or test count. Assess actual production caller guarantees; injected consumers
in an evaluation are evidence about that scenario only. Standard still needs one independent
general review; strict retains its existing full gates. Keep the policy version fixed throughout
a work item, record genuine upgrades, and never downgrade an active item to erase required gates.
