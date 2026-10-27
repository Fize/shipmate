# Verify the changed behavior

Use this reference for stateful async, cancellation, retry and recovery changes. Keep checks
proportional to the actual contract; do not apply every category to a pure text/layout edit.

Before editing, identify what the change invalidates, acquires or temporarily disables, who owns
it, and how the system becomes usable again. Check the actual implementation and existing callers.

| Relevant change | Evidence to establish |
|---|---|
| Successful transition | New result becomes visible or usable at the right boundary |
| Rejected/failed operation | Failure is reported under the existing contract; busy/lock/resource state is released |
| Recovery or next attempt | A subsequent status observation, retry or new input still progresses |
| Stale result or error | Superseded work cannot overwrite the current result, including delayed failures |
| Cancellation/disposal | The cancelled owner cannot mutate later state; relevant timers/listeners/requests stop |

Only select rows affected by this diff. Use controlled promises, fake clocks, temporary resources
or existing focused tests when they provide direct evidence; do not use arbitrary sleeps or start
production services to manufacture confidence. Reproduce the original defect if feasible, then
check its fix and the adjacent negative outcome introduced by the fix. For example, aborting an
old observation before an action must not permanently stop observation when the action rejects.
This example illustrates ownership and recovery, not a required implementation or UI design.

After failure, assert both the immediate state and a later useful transition. Seeing an error
once or merely asserting that a controller was aborted does not prove recovery. Preserve the
existing error-clearing/display contract; do not add persistent error messages or other product
behavior solely to satisfy the test. Dispose/unmount checks apply when the diff affects disposal.

Record a short success/failure/recovery coverage note in the existing verify or diff-check evidence,
with actual test names or commands and outcomes. Omit inapplicable rows with a brief reason. Reuse
existing checks rather than adding tests that only restate implementation details. Do not require
a new test file, QA plan, browser session or independent reviewer for every light task.

A failed check blocks a verification pass until repaired and rechecked or reported as an unresolved
limit. A ledger validator checks structure, not behavior. If local checks leave a bounded gap,
choose standard with direct_verification=false and have one independent reviewer assess correctness,
compatibility and verification sufficiency; keep unperformed runtime checks explicitly unverified.
Escalate critical uncertainty under the existing strict policy. Do not silently enlarge the task.
