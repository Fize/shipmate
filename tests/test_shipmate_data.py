"""Suite-wide tests for script-produced data: the shared recorder and qa_collect.

Run: python3 -m unittest discover -s tests
Every test uses a throwaway git repository and XDG_DATA_HOME, never the user's data.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILLS = ["workflow-orchestrator", "qa-suite", "scenario-standards", "coding-tactics",
          "architecture-principles", "git-workflow", "first-principles"]


def recorder(skill):
    return str(ROOT / skill / "scripts" / "shipmate_record.py")


class Box(object):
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
        self.write("a.py", "x = 1\n")
        self.git("add", ".")
        self.git("commit", "-qm", "init")

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *args):
        subprocess.run(["git"] + list(args), cwd=self.repo, env=self.env, check=True, capture_output=True)

    def write(self, name, text):
        path = os.path.join(self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def call(self, script, argv, expect=0):
        result = subprocess.run([sys.executable, script] + argv, cwd=self.repo, env=self.env,
                                capture_output=True, text=True)
        if expect is not None and result.returncode != expect:
            raise AssertionError("%s %s -> %d\n%s\n%s" % (script, argv, result.returncode,
                                                          result.stdout, result.stderr))
        return result

    def records(self):
        directory = os.path.join(self.data, "workflow-orchestrator", "repo")
        logs = [n for n in os.listdir(directory) if n.startswith("skill-records-")]
        self.log = os.path.join(directory, logs[0])
        with open(self.log) as handle:
            return [json.loads(line) for line in handle if line.strip()]


class RecorderTest(unittest.TestCase):
    def setUp(self):
        self.box = Box()

    def tearDown(self):
        self.box.close()

    def test_copies_are_byte_identical(self):
        digests = {hashlib.sha256(pathlib.Path(recorder(s)).read_bytes()).hexdigest() for s in SKILLS}
        self.assertEqual(1, len(digests), "every skill must ship the same shipmate_record.py")

    def test_run_records_facts_and_returns_exit_code(self):
        box = self.box
        box.write("a.py", "x = 2\n")
        result = box.call(recorder("coding-tactics"), ["run", "--expect", "fail", "--",
                                                       sys.executable, "-c", "raise SystemExit(5)"], expect=5)
        self.assertIn("met=True", result.stderr)
        run = box.records()[-1]
        self.assertEqual(("run", "coding-tactics", 5, True), (run["type"], run["skill"],
                                                             run["data"]["exit_code"], run["data"]["met"]))
        self.assertEqual(1, run["git"]["files"])
        self.assertTrue(os.path.isfile(run["data"]["log"]))
        self.assertEqual(0, box.call(recorder("qa-suite"), ["verify", "--file", box.log]).returncode)

    def test_notes_are_typed_and_owned(self):
        box = self.box
        scope = {"scenario": "bug-fix", "phase": "backend", "affected_files": ["a.py"],
                 "scope_boundary": ["a.py"], "acceptance_criteria": ["x is 2"], "non_goals": []}
        box.call(recorder("scenario-standards"), ["note", "scope", "--data", json.dumps(scope)])
        bad = dict(scope, scenario="bugfix", extra="free text")
        result = box.call(recorder("scenario-standards"), ["note", "scope", "--data", json.dumps(bad)], expect=2)
        self.assertIn("unknown field 'extra'", result.stderr)
        box.call(recorder("coding-tactics"), ["note", "scope", "--data", json.dumps(scope)], expect=2)
        types = [r["type"] for r in box.records()]
        self.assertEqual(["note", "rejected", "rejected"], types)

    def test_derive_scope_and_tdd(self):
        box = self.box
        ct, ss = recorder("coding-tactics"), recorder("scenario-standards")
        box.call(ss, ["note", "scope", "--data", json.dumps({
            "scenario": "feature", "phase": "backend", "affected_files": ["a.py", "docs/"],
            "scope_boundary": ["a.py"], "acceptance_criteria": ["x"], "non_goals": []})])
        box.call(ct, ["note", "method", "--data", json.dumps({"method": "tdd", "checkpoints": ["red", "green"],
                                                               "selected_by": "auto"})])
        box.call(ct, ["run", "--expect", "fail", "--", sys.executable, "-c", "raise SystemExit(1)"], expect=1)
        box.write("a.py", "x = 3\n")
        box.write("b.py", "y = 1\n")
        box.call(ct, ["run", "--expect", "pass", "--", sys.executable, "-c", "pass"])
        tdd = json.loads(box.call(ct, ["derive", "tdd"]).stdout)
        self.assertEqual((1, True), (tdd["red_runs"], tdd["red_before_green"]))
        scope = json.loads(box.call(ss, ["derive", "scope"]).stdout)
        self.assertEqual((["b.py"], 1), (scope["outside"], scope["declared_untouched_count"]))

    def test_commits_and_doc_facts(self):
        box = self.box
        box.write("a.py", "x = 4\n")
        box.git("commit", "-qam", "fix(core): handle empty input\n\nBody line.\n\nCo-Authored-By: A <a@b>")
        box.write("a.py", "x = 5\n")
        box.git("commit", "-qam", "updated stuff")
        data = json.loads(box.call(recorder("git-workflow"), ["commits", "--last", "2"]).stdout)
        first, second = data["commits"]
        self.assertEqual((True, "fix", "core", 1), (first["conventional"], first["type"], first["scope"],
                                                    first["co_authored_by"]))
        self.assertFalse(second["conventional"])
        doc = box.write("notes/study.md", "# T\n## 1. Root\n## 2. Prims\n## 5. Validation\n"
                                          "| Prediction | Reality |\n|---|---|\n| a | b |\n| c | d |\n## 7. Card\n")
        facts = json.loads(box.call(recorder("first-principles"), ["doc", doc]).stdout)
        self.assertEqual(([1, 2, 5, 7], [3, 4, 6], 2), (facts["sections_present"], facts["missing_sections"],
                                                        facts["prediction_rows"]))
        box.call(recorder("qa-suite"), ["doc", doc], expect=2)

    def test_tampering_breaks_the_chain(self):
        box = self.box
        rec = recorder("architecture-principles")
        decision = {"status": "complete", "decision": "use sqlite", "principles_applied": [1, 3],
                    "build_vs_buy": "open-source", "tradeoffs": ["single writer"], "open_questions": []}
        box.call(rec, ["note", "decision", "--data", json.dumps(decision)])
        box.call(rec, ["note", "decision", "--data", json.dumps(decision)])
        box.records()
        with open(box.log) as handle:
            lines = handle.readlines()
        with open(box.log, "w") as handle:
            handle.writelines(lines[1:])
        self.assertEqual(1, box.call(rec, ["verify", "--file", box.log], expect=None).returncode)


JUNIT = """<?xml version="1.0"?>
<testsuite name="s">
  <testcase classname="tests.test_login" name="test_ok" time="0.1"/>
  <testcase classname="tests.test_login" name="test_bad_password" time="0.2">
    <failure message="expected 401">AssertionError: 200 != 401</failure>
    <system-out>[[ATTACHMENT|shots/bad.png]]</system-out>
  </testcase>
  <testcase classname="tests.test_misc" name="test_extra" time="0.1"/>
</testsuite>
"""


class QaCollectTest(unittest.TestCase):
    def setUp(self):
        self.box = Box()
        self.script = str(ROOT / "qa-suite" / "scripts" / "qa_collect.py")
        self.gate = str(ROOT / "qa-suite" / "scripts" / "validate_qa_gate.py")

    def tearDown(self):
        self.box.close()

    def plan(self, severity="P2", extra=()):
        tests = [{"id": "test_ok", "type": "integration", "category": "Happy Path", "severity": "P1"},
                 {"id": "test_bad_password", "type": "integration", "category": "Failure path", "severity": severity}]
        tests += list(extra)
        return self.box.write("plan.json", json.dumps({"task": "login", "tests": tests, "coverage_matrix": [
            {"category": "Happy Path", "element": "login", "status": "covered"}]}))

    def test_counts_come_from_runner_output(self):
        box = self.box
        box.write("shots/bad.png", "png")
        junit = box.write("results.xml", JUNIT)
        result = box.call(self.script, ["--plan", self.plan(), "--junit", junit, "--out", "qa.json",
                                        "--markdown", "qa.md"], expect=2)
        self.assertIn("CONDITIONAL_PASS", result.stdout)
        report = json.load(open(os.path.join(box.repo, "qa.json")))
        self.assertEqual({"planned": 2, "executed": 2, "passed": 1, "failed": 1, "skipped": 0, "not_found": 0,
                          "unplanned": 1, "runner_results": 3}, report["summary"])
        self.assertTrue(report["failures"][0]["screenshots"][0]["exists"])
        self.assertEqual(2, box.call(self.gate, ["check", os.path.join(box.repo, "qa.json")], expect=None).returncode)
        record = box.records()[-1]
        self.assertEqual(("qa-report", "CONDITIONAL_PASS"), (record["type"], record["data"]["gate_verdict"]))

    def test_missing_planned_test_blocks(self):
        box = self.box
        junit = box.write("results.xml", JUNIT)
        missing = {"id": "test_lockout", "type": "e2e", "category": "Robustness", "severity": "P1"}
        box.call(self.script, ["--plan", self.plan(extra=[missing]), "--junit", junit, "--out", "qa.json"], expect=1)
        report = json.load(open(os.path.join(box.repo, "qa.json")))
        self.assertEqual(["test_lockout"], report["not_found"])

    def test_hand_written_report_is_malformed(self):
        box = self.box
        path = box.write("qa.json", json.dumps({"summary": {"planned": 1, "executed": 1, "passed": 1,
                                                            "failed": 0, "skipped": 0}, "failures": []}))
        self.assertEqual(3, box.call(self.gate, ["check", path], expect=None).returncode)

    def test_go_json_input(self):
        box = self.box
        lines = [{"Action": "run", "Package": "p", "Test": "TestOk"},
                 {"Action": "pass", "Package": "p", "Test": "TestOk", "Elapsed": 0.1},
                 {"Action": "output", "Package": "p", "Test": "TestBad", "Output": "bad.go:3: boom\n"},
                 {"Action": "fail", "Package": "p", "Test": "TestBad", "Elapsed": 0.2}]
        gojson = box.write("go.json", "\n".join(json.dumps(l) for l in lines) + "\n")
        plan = box.write("plan.json", json.dumps({"tests": [
            {"id": "TestOk", "type": "unit", "category": "Happy Path", "severity": "P1"},
            {"id": "TestBad", "type": "unit", "category": "Failure path", "severity": "P0"}]}))
        box.call(self.script, ["--plan", plan, "--go-json", gojson, "--out", "qa.json"], expect=1)
        report = json.load(open(os.path.join(box.repo, "qa.json")))
        self.assertIn("boom", report["failures"][0]["error"])


if __name__ == "__main__":
    unittest.main()
