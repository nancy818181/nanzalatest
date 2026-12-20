"""Run the pytest-style accounting tests under unittest (audit F-10, 18-12-2026).

The modules below are written as pytest functions (fixtures, parametrize, xfail). The project's rule is one unittest run
(AI_RULES §3), which imported them but executed none of their 54 tests. Without pytest, tests/pytest_compat.py keeps what
their decorators declare; this module expands every parametrized case into its own unittest test, provides the fixtures
they use (synthetic_db as in tests/conftest.py, tmp_path, and the module's own fixtures), and keeps xfail semantics
(an expected failure; a strict xfail that passes is reported as an unexpected success, which fails the run).
When pytest itself is installed, these tests are left to pytest (the GitHub workflows) and this module runs nothing.
"""
import importlib
import inspect
import itertools
import tempfile
import unittest
from pathlib import Path

from tests.pytest_compat import pytest

MODULES = ("tests.test_golden_ledger", "tests.test_accounting_safety_net", "tests.test_phase2a_vat_and_rounding_gaps",
           "tests.test_phase2a_storage_vat_cases", "tests.test_float_precision_measurement")
PYTEST_AVAILABLE = not hasattr(pytest, "param") or type(pytest).__name__ != "_PytestUnavailable"


class _Fixtures:
    """Fixture values for one test call; generator fixtures are closed (their teardown runs) afterwards."""

    def __init__(self, module):
        self.module, self.values, self.closers = module, {}, []
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)

    def get(self, name):
        if name in self.values: return self.values[name]
        if name == "tmp_path":
            value = Path(self.folder.name)
        elif name == "synthetic_db":  # same as tests/conftest.py
            import nanza_paths  # noqa: F401
            from database import Database
            db_path = (Path(self.folder.name) / "synthetic-company.db").resolve()
            value = Database(db_path); value.initialize("Synthetic-Only-Test-Password-2026")
            self.closers.append(value.release)
        else:
            function = getattr(self.module, name, None)
            if not getattr(function, "_compat_fixture", False): raise LookupError(f"fixture {name!r} not available")
            value = function(**{arg: self.get(arg) for arg in inspect.signature(function).parameters})
            if inspect.isgenerator(value):
                generator = value; value = next(generator)
                self.closers.append(lambda g=generator: next(g, None))
        self.values[name] = value
        return value

    def close(self):
        for closer in reversed(self.closers):
            try: closer()
            except Exception: pass
        self.folder.cleanup()


def _cases(function):
    groups = getattr(function, "_compat_params", [])
    if not groups: return [({}, ())]
    result = []
    for combination in itertools.product(*[[(names, values, marks) for values, marks in cases] for names, cases in groups]):
        kwargs, marks = {}, ()
        for names, values, case_marks in combination:
            kwargs.update(zip(names, values)); marks += tuple(case_marks)
        result.append((kwargs, marks))
    return result


def _make_test(module, function, kwargs):
    def test(self):
        fixtures = _Fixtures(module)
        try:
            arguments = {name: kwargs[name] if name in kwargs else fixtures.get(name)
                         for name in inspect.signature(function).parameters}
            function(**arguments)
        finally:
            fixtures.close()
    return test


class PytestStyleAccountingTests(unittest.TestCase):
    """One unittest test per pytest test case of MODULES (filled in below)."""


if not PYTEST_AVAILABLE:
    for module_name in MODULES:
        module = importlib.import_module(module_name)
        short = module_name.rsplit(".", 1)[-1].replace("test_", "", 1)
        for name, function in sorted(vars(module).items()):
            if not name.startswith("test_") or not inspect.isfunction(function) or function.__module__ != module.__name__:
                continue
            for index, (kwargs, marks) in enumerate(_cases(function)):
                test = _make_test(module, function, kwargs)
                label = ",".join(f"{k}={v}" for k, v in kwargs.items())
                test.__doc__ = f"{module_name}.{name}" + (f"[{label}]" if label else "")
                xfail = getattr(function, "_compat_xfail", None) or next((m for m in marks if hasattr(m, "strict")), None)
                if xfail is not None:
                    test = unittest.expectedFailure(test)
                setattr(PytestStyleAccountingTests, f"test_{short}__{name[5:]}__{index:02d}", test)


if __name__ == "__main__":
    unittest.main()
