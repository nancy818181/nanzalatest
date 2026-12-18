"""Audit runner: execute the existing unittest suite one module per subprocess.

Why per module: the project's own VALIDATION_REPORT.md records that a single monolithic
run stalls on Tk timers. Running each module in its own interpreter, with a timeout,
keeps one hung GUI test from hiding the results of the others. Nothing is skipped or
filtered: every tests/test_*.py module discovered by unittest is executed.

Usage (repository root, Linux, under Xvfb):
    xvfb-run -a python3.12 audit/tools/run_existing_suite.py audit/results/existing_suite            # the project's tests/
    xvfb-run -a python3.12 audit/tools/run_existing_suite.py audit/results/audit_suite audit/tests   # the audit tests

Writes <out>/summary.json and <out>/<module>.log. Uses unittest only.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHILD = r'''
import json, sys, unittest, time
sys.argv = ["x"]
loader = unittest.TestLoader()
pattern, start = sys.stdin.readline().strip().split("|")
suite = loader.discover(start, pattern=pattern, top_level_dir=start if start != "tests" else ".")
class R(unittest.TextTestResult):
    def __init__(s, *a, **k):
        super().__init__(*a, **k); s.ok = []
    def addSuccess(s, t):
        super().addSuccess(t); s.ok.append(t.id())
runner = unittest.TextTestRunner(verbosity=2, resultclass=R, stream=sys.stderr)
t0 = time.time(); res = runner.run(suite)
out = {"run": res.testsRun, "passed": res.ok,
       "failures": [[t.id(), tb] for t, tb in res.failures],
       "errors": [[t.id(), tb] for t, tb in res.errors],
       "skipped": [[t.id(), r] for t, r in res.skipped],
       "expected_failures": [[t.id(), tb] for t, tb in res.expectedFailures],
       "unexpected_successes": [t.id() for t in res.unexpectedSuccesses],
       "seconds": round(time.time() - t0, 2)}
print("@@RESULT@@" + json.dumps(out))
'''


def main(out_dir, tests_dir="tests", timeout=1800):
    out = ROOT / out_dir
    out.mkdir(parents=True, exist_ok=True)
    modules = sorted(p.name for p in (ROOT / tests_dir).glob("test_*.py"))
    summary = {"python": sys.version, "modules": {}, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    for name in modules:
        t0 = time.time()
        try:
            proc = subprocess.run([sys.executable, "-c", CHILD], input=name + "|" + tests_dir + "\n", cwd=ROOT,
                                  capture_output=True, text=True, timeout=timeout,
                                  env={**os.environ, "PYTHONHASHSEED": "0"})
            (out / (name + ".log")).write_text(proc.stderr + "\n" + proc.stdout, encoding="utf-8")
            marker = [l for l in proc.stdout.splitlines() if l.startswith("@@RESULT@@")]
            if marker:
                result = json.loads(marker[-1][len("@@RESULT@@"):])
            else:
                result = {"crashed": True, "returncode": proc.returncode, "tail": proc.stderr[-3000:]}
        except subprocess.TimeoutExpired as exc:
            result = {"timeout": True, "seconds": timeout,
                      "tail": (exc.stderr or b"")[-3000:].decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else str(exc.stderr)[-3000:]}
        result["wall_seconds"] = round(time.time() - t0, 2)
        summary["modules"][name] = result
        (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        print(name, {k: (len(v) if isinstance(v, list) else v) for k, v in result.items() if k != "tail"}, flush=True)
    summary["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "audit/results/existing_suite", sys.argv[2] if len(sys.argv) > 2 else "tests")
