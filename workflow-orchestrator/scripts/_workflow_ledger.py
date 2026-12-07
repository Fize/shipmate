"""Build a schema-v3 workflow ledger deterministically from a work item's record log.

The ledger JSON is a *derived view*: every field is computed from the append-only
``<work-item>.events.jsonl`` written by wf.py and shipmate_record.py. Rebuilding
from the same log always yields the same ledger, which is how validate_workflow.py
detects hand edits (rebuild equality + hash chain).

Events keep the schema-v2 shape so the v2 profile/evidence rules apply unchanged;
evidence references point at records (``rec:<seq>``) instead of free text.
"""

import hashlib
import json
import os

import shipmate_record as rec
from _workflow_steps import resolve_execution_path

SCHEMA_VERSION = 3
PRODUCER = "workflow-orchestrator/scripts/_workflow_ledger.py"

# Display/event order. `fix` replaces `implement` in a fix round, so it sorts
# where implement does (the v2 step_sequence after a fix is the same shape).
STEP_ORDER = ["investigate", "script-record", "status-record", "implement", "fix", "verify",
              "diff-check", "evaluate", "review", "judge", "rejudge", "final-evaluate", "validate"]
SNAPSHOT_STEPS = ("implement", "fix", "status-record", "script-record")
CANONICAL_SKILLS = ["scenario-standards", "coding-tactics", "qa-suite", "architecture-principles"]
NOTE_SKILLS = {"scope": "scenario-standards", "method": "coding-tactics",
               "qa-strategy": "qa-suite", "decision": "architecture-principles"}


def ref(seq):
    return "rec:%d" % seq


def sort_steps(names):
    return sorted(names, key=STEP_ORDER.index)


def replay(records):
    """Fold records into workflow state. Pure function of the record list."""
    st = {"start": None, "profile": None, "decision": None, "flags": {}, "state": None,
          "revision": 0, "events": [], "pending": {}, "snapshot": None, "upgraded": False,
          "roster": None, "has_code": False, "change_class": "code"}
    if records and records[0].get("type") == "start":
        st["start"] = records[0]
        st["change_class"] = records[0]["data"].get("change_class", "code")
    st["has_code"] = st["change_class"] == "code" and any(
        r.get("type") == "step" and r["data"]["step"] in ("implement", "fix") for r in records)
    for record in records:
        rtype, data = record.get("type"), record.get("data") or {}
        if rtype == "decision" and st["state"] is None:
            st.update(profile=data["profile"], decision=data["decision"], flags=data.get("routing") or {})
            st["events"].append(_event(st, record, None, "active", 0,
                                       {"investigate": data["evidence"]},
                                       {"profile_decision": data["decision"]}))
            st["state"] = "active"
        elif rtype == "upgrade":
            upgrade = {k: data[k] for k in ("from", "to", "reason", "evidence", "decision")}
            st["profile"], st["decision"], st["upgraded"] = data["to"], data["decision"], True
            st["events"].append(_event(st, record, "active", "active", st["revision"], {},
                                       {"reason": "profile-upgrade", "profile_upgrade": upgrade}))
        elif rtype == "step":
            name = data["step"]
            if name in SNAPSHOT_STEPS:
                st["pending"] = {k: v for k, v in st["pending"].items() if k in SNAPSHOT_STEPS and k != name}
                st["snapshot"] = record
            st["pending"][name] = record
        elif rtype == "transition":
            frm, to = st["state"], data["to"]
            evidence = {name: r["data"]["evidence"] for name, r in st["pending"].items()}
            extra = {}
            for key in ("reason", "explicit", "needs_user_decision"):
                if data.get(key) not in (None, False):
                    extra[key] = data[key]
            if to == "reviewing":
                extra["reviewers"] = list(data["reviewers"])
                st["roster"] = list(data["reviewers"])
            if frm == "active" and to in ("reviewing", "done"):
                extra.update(is_complete=True, has_code_change=st["has_code"])
            elif to == "escalated" and st["has_code"]:
                extra["has_code_change"] = True
            if frm == "active" and to == "active" and data.get("reason") in ("answer", "fix"):
                extra["is_complete"] = False
            if to == "done" and st["change_class"] in ("status-only", "standalone-script"):
                extra["change_class"] = st["change_class"]
                extra["status_only" if st["change_class"] == "status-only" else "standalone_script"] = True
            st["events"].append(_event(st, record, frm, to, window_revision(st), evidence, extra))
            st["revision"] = window_revision(st)
            st["pending"] = {}
            st["state"] = to
    return st


def window_revision(st):
    """Revision of the steps recorded since the last event."""
    for record in st["pending"].values():
        if record["data"]["step"] in SNAPSHOT_STEPS and not record["data"].get("adopt"):
            return st["revision"] + 1
    return st["revision"]


def _event(st, record, frm, to, revision, evidence, extra):
    names = sort_steps(evidence)
    event = {"from": frm, "to": to, "execution_profile": st["profile"], "change_revision": revision,
             "step": names, "evidence": {n: evidence[n] for n in names},
             "record": record["seq"], "ts": record["ts"]}
    event.update(extra)
    return event


def current_hash(st):
    """diff_hash the tree must still have for recorded evidence to be current."""
    if st["snapshot"] is not None:
        return st["snapshot"]["data"]["diff_hash"]
    start = st["start"]
    return ((start or {}).get("git") or {}).get("diff_hash")


def _latest_notes(records):
    notes = {}
    for record in records:
        if record.get("type") == "note":
            notes[record["data"]["kind"]] = record
    return notes


def _routing(st, records, events, work_item):
    notes = _latest_notes(records)
    flags = st["flags"]
    scope = notes["scope"]["data"]["fields"] if "scope" in notes else None
    method = notes["method"]["data"]["fields"] if "method" in notes else None
    routing = {
        "scenario": scope["scenario"] if scope else flags.get("scenario"),
        "phase": scope["phase"] if scope else flags.get("phase"),
        "method": method["method"] if method else flags.get("method"),
        "architecture_required": bool(flags.get("architecture_required")),
        "required": [], "used": [], "handoffs": {},
        "sources": {kind: ref(r["seq"]) for kind, r in sorted(notes.items())},
    }
    try:
        probe = dict(work_item, routing=routing)
        routing["required"] = resolve_execution_path(events, probe, SCHEMA_VERSION)["required_subskills"]
    except (ValueError, TypeError, KeyError):
        routing["required"] = []
    handoffs = {}
    if scope:
        handoffs["scenario-standards"] = dict({"status": "complete"}, **{
            k: scope[k] for k in ("scenario", "phase", "scope_boundary", "affected_files",
                                  "acceptance_criteria", "non_goals")})
    if method:
        handoffs["coding-tactics"] = {"status": "complete", "method": method["method"],
                                      "checkpoints": method["checkpoints"]}
    if "qa-strategy" in notes:
        qa = notes["qa-strategy"]["data"]["fields"]
        handoffs["qa-suite"] = {"status": "complete",
                                "project_profile": {k: qa[k] for k in ("language", "platform", "maturity")},
                                "test_types": qa["test_types"], "frameworks": qa["frameworks"],
                                "verify_commands": qa["verify_commands"], "gaps": qa["gaps"]}
    if "decision" in notes:
        arch = notes["decision"]["data"]["fields"]
        handoffs["architecture-principles"] = dict(
            {"status": arch["status"]},
            **{k: arch[k] for k in ("decision", "principles_applied", "build_vs_buy", "tradeoffs", "open_questions")})
    routing["handoffs"] = handoffs
    routing["used"] = [s for s in CANONICAL_SKILLS if s in handoffs]
    return routing


def _facts(st, records):
    counts, notes, dispatches, returns = {}, {}, {}, {}
    runs = {"total": 0, "nonzero_exit": 0, "unmet_expectation": 0, "timed_out": 0, "duration_s": 0.0}
    fallbacks = 0
    for record in records:
        rtype, data = record.get("type"), record.get("data") or {}
        counts[rtype] = counts.get(rtype, 0) + 1
        if rtype == "run":
            runs["total"] += 1
            runs["nonzero_exit"] += data.get("exit_code") not in (0,)
            runs["unmet_expectation"] += data.get("met") is False
            runs["timed_out"] += bool(data.get("timed_out"))
            runs["duration_s"] = round(runs["duration_s"] + (data.get("duration_s") or 0), 3)
        elif rtype == "note":
            notes[data["kind"]] = notes.get(data["kind"], 0) + 1
        elif rtype == "dispatch":
            dispatches[data["role"]] = dispatches.get(data["role"], 0) + 1
        elif rtype == "return":
            returns[data["role"]] = returns.get(data["role"], 0) + 1
            fallbacks += data.get("outcome_source") == "flag"
    latest = {}
    for record in records:
        if record.get("type") in ("derived", "qa-report", "commits"):
            key = record["data"].get("kind") if record["type"] == "derived" else record["type"]
            latest[key] = record
    git = next((r["git"] for r in reversed(records) if r.get("git")), None)
    events = st["events"]
    facts = {
        "records": dict(sorted(counts.items())),
        "rejected": counts.get("rejected", 0),
        "runs": runs,
        "notes": dict(sorted(notes.items())),
        "dispatches": dict(sorted(dispatches.items())),
        "returns": dict(sorted(returns.items())),
        "outcome_fallbacks": fallbacks,
        "review_fix_rounds": sum(1 for e in events if e["to"] == "needs_fix"),
        "revisions": st["revision"],
        "elapsed_s": round(records[-1]["ts"] - records[0]["ts"], 3) if records else 0,
        "diff": {k: git[k] for k in ("files", "insertions", "deletions")} if git else None,
    }
    if "scope" in latest:
        data = latest["scope"]["data"]
        facts["scope"] = {"outside_count": data["outside_count"],
                          "declared_untouched_count": data["declared_untouched_count"]}
    if "tdd" in latest:
        data = latest["tdd"]["data"]
        facts["tdd"] = {"red_runs": data["red_runs"], "red_before_green": data["red_before_green"]}
    if "commits" in latest:
        commits = latest["commits"]["data"]["commits"]
        facts["commits"] = {"count": len(commits),
                            "conventional": sum(1 for c in commits if c["conventional"]),
                            "subject_within_limit": sum(1 for c in commits if c["subject_within_limit"])}
    return facts


def build(path, records=None):
    """Return the ledger dict for the log at ``path``."""
    records = rec.read_log(path) if records is None else records
    if not records or records[0].get("type") != "start":
        raise rec.RecorderError("%s does not begin with a start record" % path)
    st = replay(records)
    start = st["start"]["data"]
    work_item = {"id": st["start"]["work_item"], "title": start["title"], "kind": start["kind"],
                 "change_class": st["change_class"], "state": st["state"],
                 "execution_profile": st["profile"], "profile_decision": st["decision"],
                 "change_revision": st["revision"]}
    if st["change_class"] == "code":
        work_item["routing"] = _routing(st, records, st["events"], work_item)
    if st["change_class"] != "none" and st["snapshot"] is not None:
        work_item["changed_files"] = sorted(st["snapshot"]["data"]["files"])
    for record in reversed(records):
        if record.get("type") == "step" and record["data"]["step"] == "status-record":
            work_item["status_only"] = dict(record["data"]["fields"])
            break
    for record in reversed(records):
        if record.get("type") == "step" and record["data"]["step"] == "script-record":
            work_item["standalone_script"] = dict(record["data"]["fields"])
            break
    qa = [r for r in records if r.get("type") == "qa-report"]
    if qa:
        data = qa[-1]["data"]
        work_item["qa_report"] = {"record": ref(qa[-1]["seq"]), "gate_verdict": data["gate_verdict"],
                                  "results": data["results"], "report": data.get("report")}
    work_item["pending_steps"] = sort_steps(st["pending"])
    work_item["facts"] = _facts(st, records)
    work_item["provenance"] = {
        "log_file": os.path.abspath(path), "records": len(records),
        "last_hash": hashlib.sha256(rec.canonical(records[-1])).hexdigest(),
        "producer": PRODUCER,
    }
    return {"schema_version": SCHEMA_VERSION, "work_item": work_item, "events": st["events"]}


def ledger_path(log_path):
    return log_path[:-len(".events.jsonl")] + ".json"


def write_ledger(log_path, ledger=None):
    """Atomically (re)write the derived ledger JSON next to its log."""
    ledger = build(log_path) if ledger is None else ledger
    target = ledger_path(log_path)
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(ledger, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")
    os.replace(tmp, target)
    return target
