"""End-to-end tests for the script-only workflow recorder (ledger schema v3).

Every flow runs the real CLIs in a throwaway git repository with XDG_DATA_HOME
pointing at a temporary directory, so nothing touches the user's data.
"""
import contextlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "workflow-orchestrator" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import _workflow_steps as steps  # noqa: E402
import validate_workflow as validator  # noqa: E402
import index_workflow  # noqa: E402

WF = str(SCRIPTS / "wf.py")


def recorder(skill):
    return str(ROOT / skill / "scripts" / "shipmate_record.py")


def decision(minimum):
    checks = {k: {"level": "low"} for k in steps.PROFILE_RISK_CHECKS}
    if minimum in ("standard", "strict"):
        checks["public_contract"] = {"level": "medium" if minimum == "standard" else "high",
                                     "impact": "changes a public function", "controls": "tests",
                                     "evidence": ["app.py:1"]}
    return {"policy_version": 2, "rationale": "inspected app.py call sites", "evidence": ["app.py:1"],
            "risk_checks": checks, "light_eligibility": {k: True for k in steps.LIGHT_ELIGIBILITY}}


INDEPENDENT_P1 = """## 📋 Review Summary
One issue.
## 🔴 Must Fix (P0)
## 🟠 Strongly Recommended (P1)
### Missing guard
- **Location**: `app.py:2`
## 🟡 Recommended (P2)
## 🟢 Consider (P3)
## Final Recommendation
`need-fix` - guard missing
"""
INDEPENDENT_CLEAN = """## 📋 Review Summary
Clean.
## 🔴 Must Fix (P0)
## 🟠 Strongly Recommended (P1)
## 🟡 Recommended (P2)
### Naming nit
- **Location**: `app.py:1`
## 🟢 Consider (P3)
## Final Recommendation
`pass`
"""
SELF_CLEAN = """## P0 (must fix, blocks merge)
no issues found
## P1 (should fix)
## P2 (suggested improvement)
1. **Location**: app.py:1
## P3 (optional / nit)
## Overall assessment
fine
"""
EVALUATOR_PASS = json.dumps({"is_complete": True, "confidence": 0.9, "summary": "ok", "missing_items": [],
                             "detected_questions": [], "can_answer_autonomously": False,
                             "autonomous_answers": "", "can_fix_autonomously": False,
                             "autonomous_fix_instruction": ""})
JUDGE_PASS = json.dumps({"passed": True, "summary": "ok", "issues_to_fix": [], "confidence": 0.9})


def implementer_report(path):
    body = {"status": "complete", "changed_files": [{"path": path, "action": "modified", "intent": "x"}],
            "verification": [{"command": "python3 app.py", "ran": True, "outcome": "pass", "evidence": "1"}],
            "instruction_checklist": [{"instruction": "do it", "state": "done", "note": ""}],
            "blocked": [], "notes": "none"}
    return "Report.\n```json\n%s\n```\n" % json.dumps(body)


class Sandbox(object):
    def __init__(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        self.data = os.path.join(self.tmp, "data")
        os.makedirs(self.repo)
        os.makedirs(self.data)
        self.env = dict(os.environ, XDG_DATA_HOME=self.data, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@e",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@e")
        self.env.pop("SHIPMATE_WORK_ITEM", None)
        self.git("init", "-q")
        self.write("app.py", "print(1)\n")
        self.git("add", ".")
        self.git("commit", "-qm", "init")
        self.wi = None

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *args):
        subprocess.run(["git"] + list(args), cwd=self.repo, env=self.env, check=True, capture_output=True)

    def write(self, name, text):
        with open(os.path.join(self.repo, name), "w") as handle:
            handle.write(text)
        return os.path.join(self.repo, name)

    def call(self, argv, expect=0, script=WF):
        result = subprocess.run([sys.executable, script] + argv, cwd=self.repo, env=self.env,
                                capture_output=True, text=True)
        if expect is not None and result.returncode != expect:
            raise AssertionError("%s -> %d (expected %s)\nstdout:%s\nstderr:%s" % (
                argv, result.returncode, expect, result.stdout, result.stderr))
        return result

    def json(self, argv, expect=0, script=WF):
        return json.loads(self.call(argv, expect, script).stdout)

    def start(self, change_class="code"):
        out = self.json(["start", "--title", "Add guard", "--kind", "feature", "--change-class", change_class])
        self.wi = out["work_item"]
        self.env["SHIPMATE_WORK_ITEM"] = self.wi
        return out

    def decide(self, profile, minimum=None):
        path = self.write("../decision.json", json.dumps(decision(minimum or profile)))
        return self.json(["decide", "--profile", profile, "--decision", "@" + path, "--scenario", "feature",
                          "--phase", "backend", "--method", "direct"])

    def collect(self, role, text, lens=None, mode=None):
        argv = ["dispatch", "--role", role] + (["--lens", lens] if lens else []) + (["--mode", mode] if mode else [])
        dispatch = self.json(argv)["dispatch"]
        report = self.write("../report-%d.md" % dispatch, text)
        self.json(["collect", "--dispatch", str(dispatch), "--report", report])
        return dispatch

    def verify(self):
        self.call(["run", "--step", "verify", "--expect", "pass", "--", sys.executable, "app.py"])
        return self.json(["step", "verify"])

    def ledger(self):
        path = os.path.join(self.data, "workflow-orchestrator", "repo", self.wi + ".json")
        with open(path) as handle:
            return json.load(handle), path

    def check(self, expected=0):
        ledger, _ = self.ledger()
        return quiet(validator.check_ledger, ledger) == expected and quiet(validator.check_coverage, ledger) == expected


def quiet(function, *args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return function(*args)


class WorkflowCliTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()

    def tearDown(self):
        self.box.close()

    def test_light_flow(self):
        box = self.box
        box.start()
        box.decide("light")
        status = box.json(["status"])
        self.assertEqual(["investigate"], status["completed_steps"])
        self.assertEqual(["implement", "verify", "diff-check", "validate"], status["remaining_steps"])
        box.call(["run", "--expect", "fail", "--", sys.executable, "-c", "raise SystemExit(1)"], expect=1)
        box.write("app.py", "print(2)\n")
        self.assertEqual("implement", box.json(["step", "implement"])["step"])
        self.assertEqual("pass", box.verify()["evidence"]["outcome"])
        box.json(["step", "diff-check", "--outcome", "pass"])
        tdd = box.json(["derive", "tdd"], script=recorder("coding-tactics"))
        self.assertEqual(("direct", "decide", True), (tdd["method"], tdd["method_source"], tdd["red_before_green"]))
        box.json(["finish"])
        self.assertTrue(box.check(0))
        ledger, _ = box.ledger()
        wi = ledger["work_item"]
        self.assertEqual(3, ledger["schema_version"])
        self.assertEqual("done", wi["state"])
        self.assertEqual(["app.py"], wi["changed_files"])
        self.assertEqual(2, wi["facts"]["runs"]["total"])
        self.assertEqual(["investigate"], ledger["events"][0]["step"])
        self.assertEqual(["implement", "verify", "diff-check", "validate"], ledger["events"][1]["step"])
        row = index_workflow.summarize(box.ledger()[1], "repo")
        self.assertEqual("light", row["execution_profile"])
        self.assertIsNone(row["progress_error"])
        self.assertEqual({"done"}, {st["status"] for st in row["steps"] if st["status"] != "skipped"})
        self.assertIsNotNone(row["started_at"])

    def test_standard_flow_with_fix_round(self):
        box = self.box
        box.start()
        box.decide("standard")
        box.write("app.py", "print(2)\n")
        box.json(["step", "implement"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        status = box.json(["transition", "--to", "reviewing"])["status"]
        self.assertEqual(["investigate", "implement", "verify", "diff-check"], status["completed_steps"])
        self.assertEqual(["review", "validate"], status["remaining_steps"])
        first = box.collect("independent-reviewer", INDEPENDENT_P1, lens="general")
        review = box.json(["step", "review", "--dispatch", str(first)])
        self.assertEqual("fail", review["evidence"]["outcome"])
        self.assertTrue(review["evidence"]["p1"])
        box.call(["finish"], expect=1)  # P1 blocks done; refusal is recorded
        box.json(["transition", "--to", "needs_fix"])
        box.write("app.py", "print(3)\n")
        box.json(["step", "fix"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["transition", "--to", "reviewing"])
        box.call(["step", "review", "--dispatch", str(first)], expect=1)  # stale report refused
        second = box.collect("independent-reviewer", INDEPENDENT_CLEAN, lens="general")
        box.json(["step", "review", "--dispatch", str(second)])
        box.json(["finish"])
        self.assertTrue(box.check(0))
        facts = box.ledger()[0]["work_item"]["facts"]
        self.assertEqual(1, facts["review_fix_rounds"])
        self.assertEqual(2, facts["rejected"])
        self.assertEqual(2, facts["revisions"])

    def test_strict_flow_with_subskill_notes(self):
        box = self.box
        box.start()
        box.decide("strict")
        scope = {"scenario": "feature", "phase": "backend", "affected_files": ["app.py"],
                 "scope_boundary": ["app.py"], "acceptance_criteria": ["prints"], "non_goals": []}
        box.call(["note", "scope", "--data", json.dumps(scope)], script=recorder("scenario-standards"))
        box.call(["note", "method", "--data", json.dumps({"method": "direct", "checkpoints": ["run"],
                                                           "selected_by": "auto"})],
                 script=recorder("coding-tactics"))
        qa = {"language": "python", "platform": "cli", "maturity": "minimal", "test_types": ["unit"],
              "frameworks": ["unittest"], "verify_commands": ["python3 app.py"], "gaps": []}
        box.call(["note", "qa-strategy", "--data", json.dumps(qa)], script=recorder("qa-suite"))
        # A note kind owned by another skill is refused by this copy.
        box.call(["note", "scope", "--data", json.dumps(scope)], expect=2, script=recorder("qa-suite"))
        dispatch = box.json(["dispatch", "--role", "implementer"])["dispatch"]
        box.write("app.py", "print(2)\n")
        report = box.write("../impl.md", implementer_report("app.py"))
        box.json(["collect", "--dispatch", str(dispatch), "--report", report])
        box.json(["step", "implement", "--dispatch", str(dispatch)])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        evaluate = box.collect("completion-evaluator", EVALUATOR_PASS)
        box.json(["step", "evaluate", "--dispatch", str(evaluate)])
        box.json(["transition", "--to", "reviewing"])
        reviews = [box.collect("self-reviewer", SELF_CLEAN),
                   box.collect("independent-reviewer", INDEPENDENT_CLEAN, lens="security"),
                   box.collect("independent-reviewer", INDEPENDENT_CLEAN, lens="correctness")]
        argv = ["step", "review"]
        for number in reviews:
            argv += ["--dispatch", str(number)]
        box.json(argv)
        judge = box.collect("review-judge", JUDGE_PASS, mode="A")
        box.json(["step", "judge", "--dispatch", str(judge)])
        final = box.collect("completion-evaluator", EVALUATOR_PASS)
        box.json(["step", "final-evaluate", "--dispatch", str(final)])
        box.json(["finish"])
        self.assertTrue(box.check(0))
        wi = box.ledger()[0]["work_item"]
        self.assertEqual(["scenario-standards", "coding-tactics", "qa-suite"], wi["routing"]["used"])
        self.assertEqual({"method": 1, "qa-strategy": 1, "scope": 1}, wi["facts"]["notes"])

    def test_strict_requires_subskill_notes(self):
        box = self.box
        box.start()
        box.decide("strict")
        dispatch = box.json(["dispatch", "--role", "implementer"])["dispatch"]
        box.write("app.py", "print(2)\n")
        box.json(["collect", "--dispatch", str(dispatch), "--report", box.write("../i.md", implementer_report("app.py"))])
        box.json(["step", "implement", "--dispatch", str(dispatch)])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["step", "evaluate", "--dispatch", str(box.collect("completion-evaluator", EVALUATOR_PASS))])
        box.json(["transition", "--to", "reviewing"])
        argv = ["step", "review"]
        for role, lens, text in (("self-reviewer", None, SELF_CLEAN),
                                 ("independent-reviewer", "security", INDEPENDENT_CLEAN),
                                 ("independent-reviewer", "correctness", INDEPENDENT_CLEAN)):
            argv += ["--dispatch", str(box.collect(role, text, lens=lens))]
        box.json(argv)
        box.json(["step", "judge", "--dispatch", str(box.collect("review-judge", JUDGE_PASS, mode="A"))])
        box.json(["step", "final-evaluate", "--dispatch", str(box.collect("completion-evaluator", EVALUATOR_PASS))])
        result = box.call(["finish"], expect=1)
        self.assertIn("routing", result.stderr)

    def test_unrecorded_change_and_failed_verify_are_refused(self):
        box = self.box
        box.start()
        box.decide("light")
        box.write("app.py", "print(2)\n")
        box.json(["step", "implement"])
        box.call(["step", "verify"], expect=1)  # no run recorded
        box.call(["run", "--step", "verify", "--", sys.executable, "-c", "raise SystemExit(3)"], expect=3)
        self.assertEqual("fail", box.json(["step", "verify"])["evidence"]["outcome"])
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.call(["finish"], expect=1)
        box.write("app.py", "print(9)\n")  # edited after evidence: everything is stale
        box.call(["step", "diff-check", "--outcome", "pass"], expect=1)
        box.call(["finish"], expect=1)
        box.json(["step", "implement"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["finish"])
        self.assertTrue(box.check(0))

    def test_unparseable_report_needs_recorded_fallback(self):
        box = self.box
        box.start()
        box.decide("standard")
        box.write("app.py", "print(2)\n")
        box.json(["step", "implement"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["transition", "--to", "reviewing"])
        dispatch = box.json(["dispatch", "--role", "independent-reviewer", "--lens", "general"])["dispatch"]
        report = box.write("../free.md", "looks fine to me")
        box.call(["collect", "--dispatch", str(dispatch), "--report", report], expect=1)
        out = box.json(["collect", "--dispatch", str(dispatch), "--report", report, "--outcome", "pass"])
        self.assertEqual({"parse_error": True}, out["parsed"])
        box.json(["step", "review", "--dispatch", str(dispatch)])
        box.json(["finish"])
        facts = box.ledger()[0]["work_item"]["facts"]
        self.assertEqual(1, facts["outcome_fallbacks"])

    def test_hand_edits_are_detected(self):
        box = self.box
        box.start()
        box.decide("light")
        box.write("app.py", "print(2)\n")
        box.json(["step", "implement"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["finish"])
        ledger, path = box.ledger()
        ledger["work_item"]["title"] = "edited"
        self.assertEqual(1, quiet(validator.check_ledger, ledger))
        log = path[:-len(".json")] + ".events.jsonl"
        with open(log) as handle:
            lines = handle.readlines()
        lines[2] = lines[2].replace('"outcome":"pass"', '"outcome":"fail"', 1)
        with open(log, "w") as handle:
            handle.writelines(lines)
        self.assertEqual(1, quiet(validator.check_ledger, box.ledger()[0]))
        self.assertEqual(1, box.call(["verify", "--file", log], expect=None,
                                     script=recorder("qa-suite")).returncode)

    def test_status_only_flow(self):
        box = self.box
        box.start("status-only")
        box.decide("light")
        box.write("app.py", "print(1)  # comment\n")
        fields = {f: False for f in validator.STATUS_ONLY_BOOLEAN_FIELDS}
        fields["reason"] = "comment"
        box.json(["step", "status-record", "--data", json.dumps(fields)])
        box.json(["finish"])
        self.assertTrue(box.check(0))

    def test_unwritable_data_dir_fails_without_fallback(self):
        box = self.box
        os.chmod(box.data, 0o500)
        try:
            result = box.call(["start", "--title", "x", "--kind", "feature"], expect=4)
            self.assertIn("not writable", result.stderr)
        finally:
            os.chmod(box.data, 0o700)


JUDGE_FAIL = json.dumps({"passed": False, "summary": "guard missing", "issues_to_fix": ["app.py:1 guard"],
                         "confidence": 0.9})
FIXER_REPORT = """| # | Issue | Disposition | How | Files |
|---|---|---|---|---|
| 1 | guard | fixed | added guard | app.py:1 |

- **Verification record**: python3 app.py pass
- **Out-of-scope changes**: none
- **Residual risks**: none
"""


class UncoveredPathsTest(unittest.TestCase):
    def setUp(self):
        self.box = Sandbox()

    def tearDown(self):
        self.box.close()

    def strict_notes(self):
        box = self.box
        scope = {"scenario": "feature", "phase": "backend", "affected_files": ["app.py"],
                 "scope_boundary": ["app.py"], "acceptance_criteria": ["prints"], "non_goals": []}
        box.call(["note", "scope", "--data", json.dumps(scope)], script=recorder("scenario-standards"))
        box.call(["note", "method", "--data", json.dumps({"method": "direct", "checkpoints": ["run"],
                                                           "selected_by": "auto"})], script=recorder("coding-tactics"))
        qa = {"language": "python", "platform": "cli", "maturity": "minimal", "test_types": ["unit"],
              "frameworks": ["unittest"], "verify_commands": ["python3 app.py"], "gaps": []}
        box.call(["note", "qa-strategy", "--data", json.dumps(qa)], script=recorder("qa-suite"))

    def strict_review(self):
        box = self.box
        argv = ["step", "review"]
        for role, lens, text in (("self-reviewer", None, SELF_CLEAN),
                                 ("independent-reviewer", "security", INDEPENDENT_CLEAN),
                                 ("independent-reviewer", "correctness", INDEPENDENT_CLEAN)):
            argv += ["--dispatch", str(box.collect(role, text, lens=lens))]
        box.json(argv)

    def test_strict_fix_and_rejudge(self):
        box = self.box
        box.start()
        box.decide("strict")
        self.strict_notes()
        dispatch = box.json(["dispatch", "--role", "implementer"])["dispatch"]
        box.write("app.py", "print(2)\n")
        box.json(["collect", "--dispatch", str(dispatch), "--report", box.write("../i.md", implementer_report("app.py"))])
        box.json(["step", "implement", "--dispatch", str(dispatch)])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["step", "evaluate", "--dispatch", str(box.collect("completion-evaluator", EVALUATOR_PASS))])
        box.json(["transition", "--to", "reviewing"])
        self.strict_review()
        judge = box.json(["step", "judge", "--dispatch", str(box.collect("review-judge", JUDGE_FAIL, mode="A"))])
        self.assertEqual("fail", judge["evidence"]["outcome"])
        box.json(["transition", "--to", "needs_fix"])
        fixer = box.json(["dispatch", "--role", "fixer"])["dispatch"]
        box.write("app.py", "print(3)\n")
        box.json(["collect", "--dispatch", str(fixer), "--report", box.write("../f.md", FIXER_REPORT)])
        box.json(["step", "fix", "--dispatch", str(fixer)])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["transition", "--to", "reviewing"])
        box.json(["step", "rejudge", "--dispatch", str(box.collect("review-judge", JUDGE_PASS, mode="B"))])
        box.json(["step", "final-evaluate", "--dispatch", str(box.collect("completion-evaluator", EVALUATOR_PASS))])
        box.json(["finish"])
        self.assertTrue(box.check(0))
        self.assertEqual(1, box.ledger()[0]["work_item"]["facts"]["review_fix_rounds"])

    def test_upgrade_light_to_strict_with_adoption(self):
        box = self.box
        box.start()
        box.decide("light")
        box.write("app.py", "print(2)\n")
        box.json(["step", "implement"])
        path = box.write("../strict.json", json.dumps(decision("strict")))
        box.json(["upgrade", "--to", "strict", "--reason", "touches a public contract",
                  "--evidence", "app.py:1", "--decision", "@" + path])
        self.strict_notes()
        dispatch = box.json(["dispatch", "--role", "implementer"])["dispatch"]
        box.json(["collect", "--dispatch", str(dispatch), "--report", box.write("../i.md", implementer_report("app.py"))])
        box.json(["step", "implement", "--dispatch", str(dispatch), "--adopt"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["step", "evaluate", "--dispatch", str(box.collect("completion-evaluator", EVALUATOR_PASS))])
        box.json(["transition", "--to", "reviewing"])
        self.strict_review()
        box.json(["step", "judge", "--dispatch", str(box.collect("review-judge", JUDGE_PASS, mode="A"))])
        box.json(["step", "final-evaluate", "--dispatch", str(box.collect("completion-evaluator", EVALUATOR_PASS))])
        box.json(["finish"])
        self.assertTrue(box.check(0))
        ledger = box.ledger()[0]
        self.assertEqual("strict", ledger["work_item"]["execution_profile"])
        self.assertTrue(any("profile_upgrade" in e for e in ledger["events"]))

    def test_escalate_without_changes(self):
        box = self.box
        box.start()
        box.decide("light")
        box.json(["finish", "--escalate", "--reason", "needs product decision"])
        self.assertTrue(box.check(0))
        self.assertEqual("escalated", box.ledger()[0]["work_item"]["state"])

    def test_escalate_after_changes(self):
        box = self.box
        box.start()
        box.decide("standard")
        box.write("app.py", "print(2)\n")
        box.json(["step", "implement"])
        box.json(["finish", "--needs-user-decision"])
        self.assertTrue(box.check(0))

    def test_reopen_after_done(self):
        box = self.box
        box.start()
        box.decide("light")
        box.write("app.py", "print(2)\n")
        box.json(["step", "implement"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["finish"])
        box.call(["step", "implement"], expect=1)  # terminal
        box.json(["transition", "--to", "active", "--explicit", "--reason", "user reported regression"])
        box.write("app.py", "print(5)\n")
        box.json(["step", "implement"])
        box.verify()
        box.json(["step", "diff-check", "--outcome", "pass"])
        box.json(["finish"])
        self.assertTrue(box.check(0))
        self.assertEqual(2, box.ledger()[0]["work_item"]["change_revision"])

    def test_standalone_script(self):
        box = self.box
        box.start("standalone-script")
        box.decide("light")
        box.write("repro.py", "print('reproduced')\n")
        box.call(["run", "--", sys.executable, "repro.py"])
        run_seq = [r for r in map(json.loads, open(box.ledger()[0]["work_item"]["provenance"]["log_file"]))
                   if r["type"] == "run"][-1]["seq"]
        fields = {"path": "repro.py", "outcome": "reproduced", "result": "bug reproduced",
                  "promotion_checks": {k: False for k in validator.STANDALONE_SCRIPT_CHECKS}}
        box.json(["step", "script-record", "--run", str(run_seq), "--data", json.dumps(fields)])
        box.json(["finish"])
        self.assertTrue(box.check(0))
        self.assertEqual(0, box.ledger()[0]["work_item"]["standalone_script"]["exit_code"])

    def test_timeout_is_recorded(self):
        box = self.box
        box.start()
        result = box.call(["run", "--timeout", "0.5", "--", sys.executable, "-c", "import time; time.sleep(5)"],
                          expect=124)
        self.assertIn("exit=None", result.stderr)
        self.assertEqual(1, box.ledger()[0]["work_item"]["facts"]["runs"]["timed_out"])


if __name__ == "__main__":
    unittest.main()
