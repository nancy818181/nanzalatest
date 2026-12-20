"""Make pytest-based modules importable AND runnable by the repository's unittest-only runs.

With pytest installed, the real pytest is used (the GitHub pytest workflows).
Without it (the project's unittest rule, AI_RULES §3), the stand-in below keeps what the decorators declare
(parametrize values, xfail markers, fixtures) on the test functions, and `raises` really checks the exception.
tests/test_pytest_style_under_unittest.py then runs every one of those test functions under unittest
(audit F-10, 18-12-2026: before, unittest imported these modules but executed none of their tests).
"""

import re
from contextlib import contextmanager

try:
    import pytest as pytest
except ModuleNotFoundError:
    class _Mark:
        """An xfail marker: usable as a decorator or inside pytest.param(..., marks=...)."""
        def __init__(self, strict=False, reason=""):
            self.strict, self.reason = bool(strict), str(reason or "")

        def __call__(self, function):
            function._compat_xfail = self
            return function

    class _Param:
        def __init__(self, values, marks=()):
            self.values = values
            self.marks = tuple(marks) if isinstance(marks, (list, tuple)) else (marks,)

    class _Marks:
        @staticmethod
        def parametrize(argnames, argvalues, *_args, **_kwargs):
            names = tuple(n.strip() for n in argnames.split(",")) if isinstance(argnames, str) else tuple(argnames)
            cases = []
            for value in argvalues:
                marks = ()
                if isinstance(value, _Param):
                    marks = value.marks
                    value = value.values[0] if len(names) == 1 else value.values
                cases.append(((value,) if len(names) == 1 else tuple(value), marks))

            def decorate(function):
                function._compat_params = [(names, cases)] + list(getattr(function, "_compat_params", []))
                return function
            return decorate

        @staticmethod
        def xfail(*args, strict=False, reason="", **_kwargs):
            if args and callable(args[0]):  # bare @pytest.mark.xfail
                return _Mark()(args[0])
            return _Mark(strict, reason)

    class _PytestUnavailable:
        mark = _Marks()

        @staticmethod
        def param(*values, marks=()):
            return _Param(values, marks)

        @staticmethod
        def fixture(*args, **_kwargs):
            def decorate(function):
                function._compat_fixture = True
                return function
            if args and callable(args[0]):
                return decorate(args[0])
            return decorate

        @staticmethod
        @contextmanager
        def raises(expected, match=None):
            try:
                yield None
            except expected as exc:
                if match is not None and not re.search(match, str(exc)):
                    raise AssertionError(f"{type(exc).__name__} raised, but {str(exc)!r} does not match {match!r}") from exc
                return
            raise AssertionError(f"DID NOT RAISE {getattr(expected, '__name__', expected)}")

    pytest = _PytestUnavailable()
