"""Independent source/stream oracle; deliberately never executes a compiler."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "driverjson81_frozen_diagnostics50", ROOT.parent / "diagnostics50/oracle.py")
frontend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(frontend)


def document(source, directory=None):
    return frontend.evaluate(source, directory)["document"]


def check_prefix(expected, stdout):
    """Consume exactly the first physical line; all remaining bytes stay opaque."""
    prefix, separator, tail = stdout.partition(b"\n")
    failures = []
    if not separator or b"\r" in prefix or not prefix.startswith(b"{") or not prefix.endswith(b"}"):
        failures.append("one compact JSON document plus LF prefix required")
    try:
        actual = json.loads(prefix.decode("utf-8", errors="strict"),
                            object_pairs_hook=frontend.no_duplicates,
                            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
        if not frontend.strict_equal(actual, expected):
            failures.append("JSON prefix fields/types/values differ")
    except (UnicodeError, ValueError) as error:
        failures.append("invalid JSON prefix: " + str(error))
    return failures, tail


def check_result(source, case, stdout, stderr, exit_code, directory=None):
    expected = case["expected"]
    failures = []
    if type(exit_code) is not int or exit_code != expected["exit"]:
        failures.append("driver exit status")
    tail = stdout
    if case["json"] and case["phase"] not in ("usage", "read"):
        prefix_failures, tail = check_prefix(document(source, directory), stdout)
        failures += prefix_failures
    if tail != bytes.fromhex(expected["stdout_tail_hex"]):
        failures.append("raw stdout tail bytes")
    constraint = expected["stderr"]
    if constraint["kind"] == "exact":
        if stderr != bytes.fromhex(constraint["hex"]):
            failures.append("stderr bytes")
    elif constraint["kind"] == "usage":
        if b"usage:" not in stderr or not stderr.endswith(b"\n"):
            failures.append("usage diagnostic with LF")
    elif constraint["kind"] == "contains":
        if not stderr.endswith(b"\n") or any(bytes.fromhex(value) not in stderr for value in constraint["hex"]):
            failures.append("stderr required byte sequences")
    else:
        failures.append("unknown stderr constraint")
    return failures
