#!/usr/bin/env python3
"""wf.py - the only writer of workflow-orchestrator work items (ledger schema v3).

Agents never write ledger JSON. They call these commands; the script collects
the facts (time, git tree state, command results, report hashes, parsed role
outputs), appends hash-chained records to ``<work-item>.events.jsonl`` and
rebuilds the derived ledger ``<work-item>.json`` after every change. Invalid
requests are refused and recorded as ``rejected`` records.

Lifecycle:
  wf.py start --title T --kind K [--slug S] [--change-class code|none|status-only|standalone-script]
  wf.py decide --profile light|standard|strict --decision @decision.json
               [--scenario S --phase P --method M] [--architecture-required]
  wf.py upgrade --to standard|strict --reason R --evidence REF [--evidence REF] --decision @decision.json
  wf.py run [--step verify] [--expect pass|fail] -- CMD ...        (same as shipmate_record.py run)
  wf.py attach [--step verify] FILE...
  wf.py step implement [--dispatch N] [--adopt] | fix [--dispatch N]
  wf.py step verify | diff-check --outcome pass|fail
  wf.py step evaluate|final-evaluate --dispatch N | judge|rejudge --dispatch N
  wf.py step review --dispatch N [--dispatch N ...] [--requires-adjudication]
  wf.py step status-record --data @fields.json | script-record --run SEQ --data @fields.json
  wf.py dispatch --role ROLE [--lens LENS] [--mode A|B]
  wf.py collect --dispatch N --report FILE [--outcome pass|fail]
  wf.py transition --to active|reviewing|needs_fix [--reason R] [--explicit] [--reviewers a,b]
  wf.py finish [--escalate --reason R | --needs-user-decision]
  wf.py status | ledger [--check]

The work item is taken from --wi, else $SHIPMATE_WORK_ITEM, else the single open
work item of the current project.

Exit codes: 0 ok, 1 refused (validation failed; a rejected record is written),
2 invalid usage, 4 data directory not writable. ``run`` returns the command's code.
"""

import argparse
import contextlib
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shipmate_record as rec  # noqa: E402
import _workflow_ledger as wl  # noqa: E402
import _workflow_steps as steps  # noqa: E402
import validate_workflow as vw  # noqa: E402

PRODUCER = "workflow-orchestrator/scripts/wf.py"
ROLES = ("implementer", "completion-evaluator", "self-reviewer", "independent-reviewer",
         "review-judge", "fixer")
LENSES = sorted({"general"} | vw.ALLOWED_LENSES)
CHANGE_CLASSES = ("code", "none", "status-only", "standalone-script")
RANKS = {"light": 0, "standard": 1, "strict": 2}
TERMINAL = ("done", "escalated")
STEP_ROLES = {"implement": "implementer", "fix": "fixer", "evaluate": "completion-evaluator",
              "final-evaluate": "completion-evaluator", "judge": "review-judge",
              "rejudge": "review-judge"}


class Refused(rec.RecorderError):
    """The request would produce an invalid record; it is logged as rejected."""

    exit_code = 1

    def __init__(self, errors):
        self.errors = [errors] if isinstance(errors, str) else list(errors)
        rec.RecorderError.__init__(self, "; ".join(self.errors))


# --------------------------------------------------------------------------- context

def open_items():
    directory = rec.project_dir()
    items = []
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return items
    for name in names:
        if not name.endswith(".events.jsonl"):
            continue
        try:
            with open(wl.ledger_path(os.path.join(directory, name)), "r", encoding="utf-8") as handle:
                state = json.load(handle)["work_item"].get("state")
        except (OSError, ValueError, KeyError):
            state = None
        if state not in TERMINAL:
            items.append(name[:-len(".events.jsonl")])
    return items


def resolve(wi):
    wi = wi or os.environ.get("SHIPMATE_WORK_ITEM")
    if wi:
        return rec.work_item_log(wi), wi
    items = open_items()
    if len(items) == 1:
        return rec.work_item_log(items[0]), items[0]
    raise rec.RecorderError("pass --wi or set SHIPMATE_WORK_ITEM (open work items: %s)"
                            % (", ".join(items) or "none; run wf.py start"))


class Ctx(object):
    def __init__(self, path, wi, log):
        self.path, self.wi, self.log = path, wi, log
        self.records = log.records
        self.st = wl.replay(self.records)
        self.root = rec.repo_root()
        self.base = rec.work_item_base(self.records)
        self._tree = None

    def tree(self):
        if self._tree is None:
            self._tree = rec.git_state(self.root, self.base) or {
                "files": {}, "stats": {}, "diff_hash": rec.tree_hash({}), "head": None,
                "branch": None, "base": None}
        return self._tree

    def envelope(self, rtype, data):
        return rec.envelope(rtype, data, self.wi, rec.compact_git(self.tree()), PRODUCER)

    def append(self, records, validate=None):
        """Append records, optionally refusing if the resulting ledger is invalid."""
        if validate:
            candidate = list(self.records)
            seq = self.log.next_seq()
            for offset, record in enumerate(records):
                candidate.append(dict(record, seq=seq + offset, prev=""))
            ledger = wl.build(self.path, candidate)
            errors, _ = vw.v2_errors(ledger, partial=validate == "partial", schema_version=3)
            if errors:
                raise Refused(errors)
        return [self.log.append(record) for record in records]


@contextlib.contextmanager
def mutate(path, wi):
    problems = rec.verify_chain(path)
    if problems:
        raise rec.RecorderError("record log failed integrity check (%s); it must not be edited" % problems[0])
    with rec.open_log(path, create=False) as log:
        yield Ctx(path, wi, log)


def require_open(ctx, decided=True):
    if decided and ctx.st["state"] is None:
        raise Refused("record the profile decision first: wf.py decide")
    if ctx.st["state"] in TERMINAL:
        raise Refused("work item is %s; reopen with wf.py transition --to active --explicit" % ctx.st["state"])


def require_current_tree(ctx):
    expected = wl.current_hash(ctx.st)
    if ctx.tree()["diff_hash"] != expected:
        raise Refused("the working tree changed since the last recorded implement/fix; record "
                      "wf.py step implement (or fix) before recording more evidence")


def ref(seq):
    return wl.ref(seq)


# --------------------------------------------------------------------------- role report parsing

def _json_objects(text):
    for block in reversed(re.findall(r"```(?:json)?[ \t]*\n(.*?)```", text, re.S)):
        try:
            value = json.loads(block)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value
    try:
        value = json.loads(text.strip())
        if isinstance(value, dict):
            yield value
    except ValueError:
        pass
    decoder = json.JSONDecoder()
    positions = [m.start() for m in re.finditer(r"\{", text)]
    for position in reversed(positions[-200:]):
        try:
            value, _ = decoder.raw_decode(text[position:])
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value


def _first_json(text, required):
    for value in _json_objects(text):
        if set(required) <= set(value):
            return value
    return None


def _strip_fences(text):
    return re.sub(r"```.*?```", "", text, flags=re.S)


def parse_findings(text, role):
    counts = {"p0": 0, "p1": 0, "p2": 0, "p3": 0}
    item = re.compile(r"^###\s+\S") if role == "independent-reviewer" else re.compile(r"^\s*\d+\.\s+\S")
    severity, sections, recommendation, in_final = None, 0, None, False
    for line in _strip_fences(text).splitlines():
        heading = re.match(r"^##\s+(.*)$", line)
        if heading:
            title = heading.group(1)
            match = re.search(r"\bP([0-3])\b", title)
            severity = "p" + match.group(1) if match else None
            sections += bool(match)
            in_final = "final recommendation" in title.lower()
            continue
        if in_final and recommendation is None:
            match = re.search(r"\b(need-fix|pass)\b", line, re.I)
            if match:
                recommendation = match.group(1).lower()
        if severity and item.match(line) and not re.search(r"no issues", line, re.I):
            counts[severity] += 1
    if not sections and recommendation is None:
        return None
    blocking = counts["p0"] + counts["p1"] > 0
    counts.update(severity_sections=sections, recommendation=recommendation,
                  recommendation_conflict=recommendation is not None and (recommendation == "need-fix") != blocking)
    return counts


def parse_report(role, text, tree):
    """Return (parsed, outcome) or (None, None) when the report breaks its contract."""
    if role == "implementer":
        obj = _first_json(text, ["status", "changed_files", "verification"])
        if not obj or obj.get("status") not in ("complete", "partial", "blocked"):
            return None, None
        claimed = sorted({f.get("path") for f in obj.get("changed_files") or [] if isinstance(f, dict)} - {None})
        checks = [v for v in obj.get("verification") or [] if isinstance(v, dict)]
        actual = set(tree["files"])
        parsed = {
            "status": obj["status"], "claimed_files": len(claimed),
            "claimed_not_changed": len([p for p in claimed if p not in actual]),
            "changed_not_claimed": len([p for p in actual if p not in claimed]),
            "verification": {o: sum(1 for v in checks if v.get("outcome") == o) for o in ("pass", "fail", "not_run")},
            "unran_pass_claims": sum(1 for v in checks if v.get("ran") is False and v.get("outcome") == "pass"),
            "checklist_not_done": sum(1 for c in obj.get("instruction_checklist") or []
                                      if isinstance(c, dict) and c.get("state") == "not_done"),
            "blocked": len(obj.get("blocked") or []),
        }
        return parsed, "pass" if obj["status"] == "complete" and not parsed["unran_pass_claims"] else "fail"
    if role == "completion-evaluator":
        obj = _first_json(text, ["is_complete", "confidence"])
        if not obj or type(obj["is_complete"]) is not bool or not isinstance(obj["confidence"], (int, float)):
            return None, None
        missing = obj.get("missing_items") if isinstance(obj.get("missing_items"), list) else []
        parsed = {"is_complete": obj["is_complete"], "confidence": obj["confidence"],
                  "missing_items": len(missing), "detected_questions": len(obj.get("detected_questions") or [])}
        ok = obj["is_complete"] and obj["confidence"] >= 0.7 and not missing
        return parsed, "pass" if ok else "fail"
    if role == "review-judge":
        obj = _first_json(text, ["passed"])
        if not obj or type(obj["passed"]) is not bool:
            return None, None
        issues = obj.get("issues_to_fix") if isinstance(obj.get("issues_to_fix"), list) else []
        parsed = {"passed": obj["passed"], "issues_to_fix": len(issues), "confidence": obj.get("confidence")}
        return parsed, "pass" if obj["passed"] and not issues else "fail"
    if role in ("self-reviewer", "independent-reviewer"):
        parsed = parse_findings(text, role)
        if parsed is None:
            return None, None
        return parsed, "fail" if parsed["p0"] + parsed["p1"] else "pass"
    if role == "fixer":
        rows = {"fixed": 0, "not-fixed": 0}
        for line in text.splitlines():
            if not line.strip().startswith("|"):
                continue
            for cell in line.strip().strip("|").split("|"):
                value = cell.strip().strip("`*").lower()
                if value in rows:
                    rows[value] += 1
                    break
        if not sum(rows.values()):
            return None, None
        return {"rows": sum(rows.values()), "fixed": rows["fixed"], "not_fixed": rows["not-fixed"]}, "pass"
    return None, None


def find_return(ctx, dispatch, role, lens=None):
    if dispatch is None:
        raise Refused("--dispatch N is required: evidence for this step comes from a collected %s report" % role)
    found = [r for r in ctx.records if r["type"] == "return" and r["data"]["dispatch"] == dispatch]
    if not found:
        raise Refused("dispatch %d has no collected report (wf.py collect --dispatch %d --report FILE)"
                      % (dispatch, dispatch))
    ret = found[-1]
    if ret["data"]["role"] != role or (lens and ret["data"].get("lens") != lens):
        raise Refused("dispatch %d is %s/%s, expected %s/%s" % (dispatch, ret["data"]["role"],
                                                              ret["data"].get("lens"), role, lens))
    if ret["data"]["diff_hash"] != ctx.tree()["diff_hash"]:
        raise Refused("dispatch %d reviewed a different tree than the current one; dispatch again" % dispatch)
    return ret


# --------------------------------------------------------------------------- commands

def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-")
    return slug or "task"


def cmd_start(args):
    if args.change_class not in CHANGE_CLASSES:
        raise rec.RecorderError("--change-class must be one of %s" % ", ".join(CHANGE_CLASSES))
    if not args.title.strip() or not args.kind.strip():
        raise rec.RecorderError("--title and --kind must be non-empty")
    root = rec.repo_root()
    wi = "%s-%s-%s" % (time.strftime("%Y%m%d"), slugify(args.slug or args.title), os.urandom(3).hex())
    path = os.path.join(rec.project_dir(root), wi + ".events.jsonl")
    state = rec.git_state(root)
    data = {"title": args.title.strip(),
            "kind": "standalone-script" if args.change_class == "standalone-script" else args.kind.strip(),
            "change_class": args.change_class, "base": state["base"] if state else None,
            "project": rec.project_name(root), "repo_id": rec.repo_id(root),
            "dirty_at_start": len(state["files"]) if state else 0}
    git = rec.compact_git(state) or {"diff_hash": rec.tree_hash({})}
    with rec.open_log(path) as log:
        log.append(rec.envelope("start", data, wi, git, PRODUCER))
    ledger = wl.write_ledger(path)
    print(json.dumps({"work_item": wi, "log": path, "ledger": ledger}, indent=2))
    print("export SHIPMATE_WORK_ITEM=%s   # lets every skill's recorder attach to this work item" % wi,
          file=sys.stderr)


def _evidence_refs(decision):
    refs = list(decision.get("evidence") or [])
    for check in (decision.get("risk_checks") or {}).values():
        if isinstance(check, dict):
            refs.extend(check.get("evidence") or [])
    refs.extend((decision.get("profile_override") or {}).get("evidence") or [])
    return [r for r in refs if isinstance(r, str)]


def decision_facts(ctx, profile, decision):
    refs = _evidence_refs(decision)
    unresolved = []
    for item in refs:
        candidate = item.split(":", 1)[0].strip().strip("`")
        if not candidate or not os.path.exists(os.path.join(ctx.root, candidate)):
            unresolved.append(item)
    facts = {"evidence_refs": len(refs), "resolvable_refs": len(refs) - len(unresolved),
             "unresolved_refs": sorted(set(unresolved))[:20],
             "policy_version": decision.get("policy_version", 1)}
    if facts["policy_version"] == 2:
        levels = [c.get("level") for c in decision["risk_checks"].values()]
        facts["risk_levels"] = {lvl: levels.count(lvl) for lvl in ("low", "medium", "high")}
        facts["minimum_profile"] = steps.minimum_execution_profile(decision)
        facts["above_minimum"] = RANKS[profile] > RANKS[facts["minimum_profile"]]
    return facts


def cmd_decide(ctx, args):
    if ctx.st["state"] is not None:
        raise Refused("the profile decision is already recorded; use wf.py upgrade to raise it")
    decision = rec.load_data_arg(args.decision)
    errors = steps.profile_decision_errors(args.profile, decision)
    for field, value, choices in (("scenario", args.scenario, rec.SCENARIOS), ("phase", args.phase, rec.PHASES),
                                  ("method", args.method, rec.METHODS)):
        if value is not None and value not in choices:
            errors.append("--%s must be one of: %s" % (field, ", ".join(choices)))
    if errors:
        raise Refused(errors)
    seq = ctx.log.next_seq()
    data = {"profile": args.profile, "decision": decision,
            "routing": {"scenario": args.scenario, "phase": args.phase, "method": args.method,
                        "architecture_required": bool(args.architecture_required)},
            "evidence": {"revision": 0, "outcome": "pass", "actor": "main", "references": [ref(seq)]},
            "facts": decision_facts(ctx, args.profile, decision)}
    return ctx.append([ctx.envelope("decision", data)], validate="partial")[0]


def cmd_upgrade(ctx, args):
    require_open(ctx)
    if ctx.st["state"] != "active":
        raise Refused("profile upgrades happen in state active (current: %s)" % ctx.st["state"])
    if args.to not in RANKS or RANKS[args.to] <= RANKS[ctx.st["profile"]]:
        raise Refused("upgrade must raise the profile above %s" % ctx.st["profile"])
    decision = rec.load_data_arg(args.decision)
    errors = steps.profile_decision_errors(args.to, decision)
    if errors:
        raise Refused(errors)
    data = {"from": ctx.st["profile"], "to": args.to, "reason": args.reason, "evidence": args.evidence,
            "decision": decision, "facts": decision_facts(ctx, args.to, decision)}
    return ctx.append([ctx.envelope("upgrade", data)], validate="partial")[0]


STATUS_ONLY_SPEC = dict({"reason": ("enum", sorted(vw.STATUS_ONLY_REASONS))},
                        **{f: ("bool", None) for f in vw.STATUS_ONLY_BOOLEAN_FIELDS})
SCRIPT_SPEC = {"path": ("string", None), "outcome": ("enum", sorted(vw.STANDALONE_SCRIPT_OUTCOMES)),
               "result": ("string", None), "promotion_checks": ("object", None)}


def _snapshot_data(ctx):
    tree = ctx.tree()
    return {"files": dict(tree["files"]), "diff_hash": tree["diff_hash"],
            "facts": {"files": len(tree["files"]),
                      "insertions": sum(s[0] for s in tree["stats"].values()),
                      "deletions": sum(s[1] for s in tree["stats"].values())}}


def cmd_step(ctx, args):
    require_open(ctx)
    name, st, profile = args.name, ctx.st, ctx.st["profile"]
    seq = ctx.log.next_seq()
    refs, facts, extra, data = [ref(seq)], {}, {}, {}
    actor, outcome = "main", "pass"
    snapshot = name in wl.SNAPSHOT_STEPS
    if args.adopt and (name != "implement" or profile != "strict" or not st["upgraded"]):
        raise Refused("--adopt is only for strict implement after a profile upgrade")
    if snapshot:
        data = _snapshot_data(ctx)
        if not data["files"] and not args.adopt and name != "script-record":
            raise Refused("no file differs from the work item base; nothing to record as %s" % name)
        revision = st["revision"] if args.adopt else st["revision"] + 1
    else:
        require_current_tree(ctx)
        revision = wl.window_revision(st)

    if name in ("implement", "fix"):
        role = STEP_ROLES[name]
        if profile == "strict":
            ret = find_return(ctx, args.dispatch[0] if args.dispatch else None, role)
            actor, outcome = role, ret["data"]["outcome"]
            refs.append(ref(ret["seq"]))
            facts["report"] = ret["data"]["parsed"]
        if args.adopt:
            extra["action"] = "adopt"
            data["adopt"] = True
    elif name == "verify":
        tree_hash = ctx.tree()["diff_hash"]
        runs = [r for r in ctx.records if r["type"] == "run" and r["data"].get("step") == "verify"
                and (r.get("git") or {}).get("diff_hash", rec.tree_hash({})) == tree_hash]
        usable = [r for r in runs if not r["data"].get("tree_changed")]
        latest = {}
        for r in usable:
            latest[r["data"]["command"]] = r
        if not latest:
            raise Refused("no verification run recorded for the current tree; run "
                          "`shipmate_record.py run --step verify -- <command>` (or wf.py run) first")
        failed = [r for r in latest.values()
                  if not (r["data"]["met"] if r["data"].get("expect") else r["data"]["exit_code"] == 0)]
        extras = [r for r in ctx.records if r["type"] in ("attach", "qa-report")
                  and (r.get("git") or {}).get("diff_hash") == tree_hash
                  and (r["type"] == "qa-report" or r["data"].get("step") == "verify")]
        blocked_qa = [r for r in extras if r["type"] == "qa-report"
                      and r["data"].get("gate_verdict") in ("BLOCKED", "MALFORMED")]
        refs += [ref(r["seq"]) for r in sorted(latest.values(), key=lambda r: r["seq"])]
        refs += [ref(r["seq"]) for r in extras]
        outcome = "fail" if failed or blocked_qa else "pass"
        facts = {"commands": len(latest), "failed": len(failed), "runs_at_tree": len(runs),
                 "excluded_tree_changed": len(runs) - len(usable), "attachments": len(extras) - len(blocked_qa),
                 "qa_blocked": len(blocked_qa)}
    elif name == "diff-check":
        if args.outcome is None:
            raise Refused("diff-check requires --outcome pass|fail (the main agent's judgment)")
        outcome = args.outcome
        tree = ctx.tree()
        facts = {"files": len(tree["files"]), "insertions": sum(s[0] for s in tree["stats"].values()),
                 "deletions": sum(s[1] for s in tree["stats"].values())}
        scope = [r for r in ctx.records if r["type"] == "note" and r["data"]["kind"] == "scope"]
        if scope:
            declared = scope[-1]["data"]["fields"]["affected_files"]
            outside = [p for p in sorted(tree["files"]) if not rec._matches_declared(p, declared)]
            facts.update(outside_declared_scope=len(outside), outside_files=outside[:20])
            refs.append(ref(scope[-1]["seq"]))
    elif name in ("evaluate", "final-evaluate", "judge", "rejudge"):
        role = STEP_ROLES[name]
        ret = find_return(ctx, args.dispatch[0] if args.dispatch else None, role)
        actor, outcome = role, ret["data"]["outcome"]
        refs.append(ref(ret["seq"]))
        facts["report"] = ret["data"]["parsed"]
        if role == "review-judge":
            extra.update(p0=False, p1=outcome == "fail")
    elif name == "review":
        if st["state"] != "reviewing":
            raise Refused("review evidence is recorded in state reviewing (current: %s)" % st["state"])
        roster = st["roster"] or []
        returns = {}
        for number in args.dispatch or []:
            found = [r for r in ctx.records if r["type"] == "return" and r["data"]["dispatch"] == number]
            if not found:
                raise Refused("dispatch %d has no collected report" % number)
            r = found[-1]
            member = "self" if r["data"]["role"] == "self-reviewer" else "indep:%s" % r["data"].get("lens")
            if member in returns:
                raise Refused("more than one report for reviewer %s" % member)
            returns[member] = find_return(ctx, number, r["data"]["role"], r["data"].get("lens"))
        if sorted(returns) != sorted(roster):
            raise Refused("review needs exactly one collected report per reviewer %s (got %s)"
                          % (roster, sorted(returns)))
        counts = {"p0": 0, "p1": 0, "p2": 0, "p3": 0}
        for r in returns.values():
            parsed = r["data"]["parsed"]
            for key in counts:
                counts[key] += parsed.get(key, 0) if isinstance(parsed.get(key), int) else 0
            if r["data"]["outcome_source"] == "flag" and r["data"]["outcome"] == "fail":
                counts["p1"] += 1
        outcome = "fail" if counts["p0"] + counts["p1"] else "pass"
        extra.update(p0=counts["p0"] > 0, p1=counts["p1"] > 0,
                     requires_adjudication=bool(args.requires_adjudication))
        refs += [ref(r["seq"]) for _, r in sorted(returns.items())]
        if profile == "strict":
            extra["reports"] = {m: {"revision": revision, "outcome": r["data"]["outcome"],
                                    "references": [ref(r["seq"])]} for m, r in sorted(returns.items())}
        else:
            actor = roster[0] if roster else "indep:general"
        facts = dict(counts, reviewers=len(returns))
    elif name == "status-record":
        if st["change_class"] != "status-only":
            raise Refused("status-record requires a work item started with --change-class status-only")
        fields = rec.load_data_arg(args.data)
        errors = rec.validate_fields(STATUS_ONLY_SPEC, fields, "status-record")
        if errors:
            raise Refused(errors)
        data["fields"] = fields
    elif name == "script-record":
        if st["change_class"] != "standalone-script":
            raise Refused("script-record requires a work item started with --change-class standalone-script")
        runs = [r for r in ctx.records if r["type"] == "run" and r["seq"] == args.run]
        if not runs:
            raise Refused("--run must name a recorded run (rec:<seq>) of the standalone script")
        fields = rec.load_data_arg(args.data)
        spec = dict(SCRIPT_SPEC)
        errors = rec.validate_fields({k: v for k, v in spec.items() if k != "promotion_checks"},
                                     {k: v for k, v in (fields or {}).items() if k != "promotion_checks"},
                                     "script-record") if isinstance(fields, dict) else ["--data must be an object"]
        checks = (fields or {}).get("promotion_checks") if isinstance(fields, dict) else None
        if not isinstance(checks, dict):
            errors.append("script-record: promotion_checks must be an object")
        else:
            errors += rec.validate_fields({f: ("bool", None) for f in vw.STANDALONE_SCRIPT_CHECKS},
                                          checks, "promotion_checks")
        if errors:
            raise Refused(errors)
        run = runs[0]["data"]
        data["fields"] = dict(fields, run_command=run["command"], exit_code=run["exit_code"])
        refs.append(ref(args.run))
    elif name in ("investigate", "validate"):
        raise Refused("%s is recorded automatically (by decide / finish)" % name)
    else:
        raise Refused("unknown step %s" % name)

    evidence = dict({"revision": revision, "outcome": outcome, "actor": actor, "references": refs}, **extra)
    data.update(step=name, evidence=evidence, facts=dict(data.get("facts") or {}, **facts))
    return ctx.append([ctx.envelope("step", data)])[0]


def cmd_dispatch(ctx, args):
    require_open(ctx)
    if args.role == "independent-reviewer" and args.lens not in LENSES:
        raise Refused("independent-reviewer needs --lens one of: %s" % ", ".join(LENSES))
    if args.role == "review-judge" and args.mode not in ("A", "B"):
        raise Refused("review-judge needs --mode A (adjudicate) or B (re-adjudicate)")
    data = {"role": args.role, "lens": args.lens, "mode": args.mode,
            "revision": wl.window_revision(ctx.st), "diff_hash": ctx.tree()["diff_hash"],
            "profile": ctx.st["profile"]}
    return ctx.append([ctx.envelope("dispatch", data)])[0]


def cmd_collect(ctx, args):
    require_open(ctx)
    found = [r for r in ctx.records if r["type"] == "dispatch" and r["seq"] == args.dispatch]
    if not found:
        raise Refused("rec:%d is not a dispatch" % args.dispatch)
    dispatch = found[0]["data"]
    if not os.path.isfile(args.report):
        raise Refused("report not found: %s" % args.report)
    with open(args.report, "r", encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    tree = ctx.tree()
    parsed, outcome = parse_report(dispatch["role"], text, tree)
    source = "report"
    if parsed is None:
        if args.outcome is None:
            raise Refused("the %s report does not follow its output contract (agents/%s.md); ask the "
                          "agent to re-emit it, or pass --outcome as a recorded fallback"
                          % (dispatch["role"], dispatch["role"]))
        parsed, outcome, source = {"parse_error": True}, args.outcome, "flag"
    elif args.outcome is not None and args.outcome != outcome:
        raise Refused("--outcome %s contradicts the parsed report outcome %s" % (args.outcome, outcome))
    logs = os.path.join(os.path.dirname(ctx.path), "logs")
    rec.ensure_dir(logs)
    stored = os.path.join(logs, "%s-d%d-%s.md" % (ctx.wi, args.dispatch, dispatch["role"]))
    shutil.copyfile(args.report, stored)
    data = {"dispatch": args.dispatch, "role": dispatch["role"], "lens": dispatch.get("lens"),
            "mode": dispatch.get("mode"), "report": stored, "sha256": rec.sha256_file(stored),
            "bytes": os.path.getsize(stored), "parsed": parsed, "outcome": outcome,
            "outcome_source": source, "diff_hash": tree["diff_hash"],
            "stale": tree["diff_hash"] != dispatch["diff_hash"],
            "latency_s": round(time.time() - found[0]["ts"], 3)}
    return ctx.append([ctx.envelope("return", data)])[0]


def cmd_transition(ctx, args):
    if not (args.to == "active" and args.explicit and ctx.st["state"] in TERMINAL):
        require_open(ctx)
    if args.to not in ("active", "reviewing", "needs_fix"):
        raise Refused("use wf.py finish to end a work item (done or escalated)")
    if not (args.to == "active" and args.explicit):
        require_current_tree(ctx)
    reviewers = None
    if args.to == "reviewing":
        if args.reviewers:
            reviewers = [r.strip() for r in args.reviewers.split(",") if r.strip()]
        elif ctx.st["state"] == "needs_fix" and ctx.st["roster"]:
            reviewers = list(ctx.st["roster"])
        else:
            reviewers = (["indep:general"] if ctx.st["profile"] == "standard"
                         else ["self", "indep:correctness", "indep:security"])
    data = {"from": ctx.st["state"], "to": args.to, "reason": args.reason, "explicit": bool(args.explicit),
            "reviewers": reviewers, "needs_user_decision": bool(args.needs_user_decision),
            "consumed": sorted(r["seq"] for r in ctx.st["pending"].values())}
    return ctx.append([ctx.envelope("transition", data)], validate="partial")[0]


def cmd_finish(ctx, args):
    require_open(ctx)
    records = []
    if args.escalate or args.needs_user_decision:
        if not args.reason and not args.needs_user_decision:
            raise Refused("escalation needs --reason or --needs-user-decision")
        to = "escalated"
    else:
        require_current_tree(ctx)
        to = "done"
        seq = ctx.log.next_seq()
        evidence = {"revision": wl.window_revision(ctx.st), "outcome": "pass", "actor": "main",
                    "references": [ref(seq), ref(seq + 1)]}
        records.append(ctx.envelope("step", {"step": "validate", "evidence": evidence,
                                             "facts": {"validator": "validate_workflow.v2_errors schema 3"}}))
    pending = sorted(r["seq"] for r in ctx.st["pending"].values())
    records.append(ctx.envelope("transition", {
        "from": ctx.st["state"], "to": to, "reason": args.reason, "explicit": False, "reviewers": None,
        "needs_user_decision": bool(args.needs_user_decision),
        "consumed": pending + ([ctx.log.next_seq()] if to == "done" else [])}))
    return ctx.append(records, validate="full")[-1]


def summary(path):
    records = rec.read_log(path)
    ledger = wl.build(path, records)
    wi = ledger["work_item"]
    st = wl.replay(records)
    out = {"work_item": wi["id"], "title": wi["title"], "state": wi["state"],
           "profile": wi["execution_profile"], "revision": wi["change_revision"],
           "pending_steps": wi["pending_steps"], "ledger": wl.ledger_path(path)}
    tree = rec.git_state(rec.repo_root(), rec.work_item_base(records))
    out["tree_matches_evidence"] = (tree or {}).get("diff_hash", rec.tree_hash({})) == wl.current_hash(st)
    if ledger["events"]:
        progress = steps.derive_step_progress(ledger["events"], wi, 3)
        # Accepted evidence includes the in-flight ("current") step; implement is still expected
        # for a code work item that has not recorded it yet.
        done = [s["id"] for s in progress.get("steps", []) if s["status"] in ("done", "current")]
        flow = [s["id"] for s in progress.get("steps", []) if s["status"] != "skipped"]
        if wi["change_class"] == "code" and not {"implement", "fix"} & set(flow) and len(flow) > 1:
            flow.insert(1, "implement")
        out["completed_steps"] = done
        out["remaining_steps"] = [s for s in flow if s not in done and s not in wi["pending_steps"]]
        errors, _ = vw.v2_errors(ledger, partial=wi["state"] not in TERMINAL, schema_version=3)
        out["validation_errors"] = errors
    out["facts"] = wi["facts"]
    return out


# --------------------------------------------------------------------------- CLI

def build_parser():
    parser = argparse.ArgumentParser(prog="wf.py", description=__doc__.split("\n")[0])
    parser.add_argument("--wi")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("start")
    p.add_argument("--title", required=True); p.add_argument("--kind", required=True)
    p.add_argument("--slug"); p.add_argument("--change-class", default="code", choices=CHANGE_CLASSES)
    p = sub.add_parser("decide")
    p.add_argument("--profile", required=True, choices=sorted(RANKS)); p.add_argument("--decision", required=True)
    p.add_argument("--scenario"); p.add_argument("--phase"); p.add_argument("--method")
    p.add_argument("--architecture-required", action="store_true")
    p = sub.add_parser("upgrade")
    p.add_argument("--to", required=True, choices=sorted(RANKS)); p.add_argument("--reason", required=True)
    p.add_argument("--evidence", action="append", required=True); p.add_argument("--decision", required=True)
    p = sub.add_parser("run")
    p.add_argument("--step"); p.add_argument("--tag"); p.add_argument("--expect", choices=["pass", "fail"])
    p.add_argument("--timeout", type=float); p.add_argument("--dispatch", type=int); p.add_argument("--shell")
    p = sub.add_parser("attach")
    p.add_argument("files", nargs="+"); p.add_argument("--step"); p.add_argument("--label")
    p = sub.add_parser("step")
    p.add_argument("name", choices=wl.STEP_ORDER)
    p.add_argument("--dispatch", type=int, action="append"); p.add_argument("--adopt", action="store_true")
    p.add_argument("--outcome", choices=["pass", "fail"]); p.add_argument("--data"); p.add_argument("--run", type=int)
    p.add_argument("--requires-adjudication", action="store_true")
    p = sub.add_parser("dispatch")
    p.add_argument("--role", required=True, choices=ROLES); p.add_argument("--lens"); p.add_argument("--mode")
    p = sub.add_parser("collect")
    p.add_argument("--dispatch", type=int, required=True); p.add_argument("--report", required=True)
    p.add_argument("--outcome", choices=["pass", "fail"])
    p = sub.add_parser("transition")
    p.add_argument("--to", required=True); p.add_argument("--reason"); p.add_argument("--explicit", action="store_true")
    p.add_argument("--reviewers"); p.add_argument("--needs-user-decision", action="store_true")
    p = sub.add_parser("finish")
    p.add_argument("--escalate", action="store_true"); p.add_argument("--reason")
    p.add_argument("--needs-user-decision", action="store_true")
    sub.add_parser("status")
    p = sub.add_parser("ledger")
    p.add_argument("--check", action="store_true")
    return parser


HANDLERS = {"decide": cmd_decide, "upgrade": cmd_upgrade, "step": cmd_step, "dispatch": cmd_dispatch,
            "collect": cmd_collect, "transition": cmd_transition, "finish": cmd_finish}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command_argv = []
    if "--" in argv:
        index = argv.index("--")
        argv, command_argv = argv[:index], argv[index + 1:]
    args = build_parser().parse_args(argv)
    if not args.command:
        build_parser().print_help()
        return 2
    path = None
    try:
        if args.command == "start":
            cmd_start(args)
            return 0
        path, wi = resolve(args.wi)
        if args.command == "status":
            print(json.dumps(summary(path), indent=2, ensure_ascii=False))
            return 0
        if args.command == "ledger":
            target = wl.write_ledger(path)
            print(target)
            if args.check:
                with open(target, "r", encoding="utf-8") as handle:
                    return vw.check_ledger(json.load(handle))
            return 0
        if args.command == "run":
            record, code, text = rec.run_command(wi, command_argv, args.shell, args.step, args.expect,
                                                 args.tag, args.timeout, args.dispatch, PRODUCER)
            sys.stdout.write(text)
            wl.write_ledger(path)
            print("[wf] recorded run rec:%d exit=%s met=%s" % (record["seq"], record["data"]["exit_code"],
                                                              record["data"]["met"]), file=sys.stderr)
            return code if code is not None else 124
        if args.command == "attach":
            record = rec.attach_files(wi, args.files, args.step, args.label)
            wl.write_ledger(path)
            print("[wf] recorded attach rec:%d" % record["seq"], file=sys.stderr)
            return 0
        with mutate(path, wi) as ctx:
            record = HANDLERS[args.command](ctx, args)
        wl.write_ledger(path)
        output = {"record": record["seq"], "type": record["type"]}
        if record["type"] == "step":
            output.update(step=record["data"]["step"], evidence=record["data"]["evidence"],
                          facts=record["data"]["facts"])
        elif record["type"] == "return":
            output.update(outcome=record["data"]["outcome"], parsed=record["data"]["parsed"],
                          stale=record["data"]["stale"])
        elif record["type"] == "dispatch":
            output["dispatch"] = record["seq"]
        if record["type"] == "transition":
            output["status"] = summary(path)
        print(json.dumps(output, indent=2, ensure_ascii=False))
        return 0
    except rec.RecorderError as error:
        for message in getattr(error, "errors", [str(error)]):
            print("ERROR %s" % message, file=sys.stderr)
        if path and not isinstance(error, rec.NotWritable):
            rec.record_rejection(path, os.path.basename(path)[:-len(".events.jsonl")],
                                 args.command, getattr(error, "errors", [str(error)]))
            try:
                wl.write_ledger(path)
            except rec.RecorderError:
                pass
        return error.exit_code


if __name__ == "__main__":
    sys.exit(main())
