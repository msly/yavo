"""Coalesce byte-identical Core producers within one verified bootstrap run."""
import hashlib
import json
from pathlib import Path


SCHEMAS = {"yavo-selfhost-verify/2", "yavo-selfhost-fix/2"}
SCOPE = "core-distinct-binaries"
ROLES = ("stage1", "stage2")


def require(ok, message):
    if not ok:
        raise ValueError("Core producer equivalence: " + message)


def normal(path):
    return str(path).replace("\\", "/")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def expected(receipt, read_bytes):
    """Recheck both original files, including the producer not being executed."""
    require(receipt.get("schema") in SCHEMAS and receipt.get("execution_scope") == SCOPE,
            "unknown receipt scope")
    bound = receipt["bootstrap"]
    raw = read_bytes(bound["receipt"])
    require(digest(raw) == bound["receipt_sha256"], "bootstrap receipt changed")
    bootstrap = json.loads(raw)
    require(bootstrap.get("schema") == "yavo-selfhost-bootstrap/1"
            and bootstrap.get("status") == "passed" and bootstrap.get("validation_tier") == "core"
            and bootstrap.get("reference_mode") == bound.get("reference_mode") == "frozen-fixtures"
            and bootstrap.get("self_hosted") is True and bootstrap.get("achieved") == "self-hosted-fixed-point"
            and bootstrap.get("failed") == bootstrap.get("checks_failed") == 0,
            "coalescing requires a successful frozen Core bootstrap")
    checks = {row["id"]: row for row in bootstrap["checks"]}
    require(all(checks.get(name, {}).get("passed") is True for name in
                ("inputs_unchanged_during_run", "self_compilation_fixed_point", "stage3_binary_reproduces_stage2")),
            "bootstrap lacks fixed-point or unchanged-input evidence")
    inputs = bootstrap["inputs"]
    require(bound["bundle"] == inputs["compiler_bundle"] and bound["zig"] == inputs["zig"]
            and "full_fixtures" not in bound, "bootstrap qualification changed")
    first = inputs["subset_compiler"]
    work = normal(bootstrap["work"])
    suffix = ".exe" if normal(first["path"]).endswith(".exe") else ""
    paths = {"stage1": work + "/yavo-selfhost" + suffix,
             "stage2": work + "/stages/stage2/yavo-selfhost" + suffix}
    require(normal(first["path"]) == paths["stage1"]
            and normal(bound["fixed_c"]) == work + "/stages/stage2/yavo-selfhost.c",
            "bootstrap producer paths changed")
    hashes = {"stage1": first["sha256"], "stage2": bootstrap["stages"]["stage2_sha256"]}
    all_producers = receipt["bootstrap_producers"]
    require(set(all_producers) == set(ROLES), "bootstrap producer inventory")
    contents = {}
    for role in ROLES:
        item = all_producers[role]
        require(set(item) == {"path", "bytes", "sha256"} and normal(item["path"]) == paths[role],
                "original producer path changed: " + role)
        contents[role] = read_bytes(item["path"])
        require(type(item["bytes"]) is int and item["bytes"] == len(contents[role])
                and item["sha256"] == digest(contents[role]) == hashes[role],
                "original producer bytes changed: " + role)
    if contents["stage1"] == contents["stage2"]:
        actual = {"stage2": all_producers["stage2"]}
        equivalence = {"stage1": {"executed_as": "stage2", "bytes": all_producers["stage1"]["bytes"],
                                   "sha256": all_producers["stage1"]["sha256"]}}
    else:
        actual, equivalence = dict(all_producers), {}
    return actual, equivalence


def validate(receipt, read_bytes=None):
    """Also used by pure archive readers; never invent an execution for an alias."""
    read_bytes = read_bytes or (lambda path: Path(path).read_bytes())
    actual, equivalence = expected(receipt, read_bytes)
    require(receipt["producers"] == actual, "executed producer inventory differs from current bytes")
    require(receipt["producer_equivalence"] == equivalence, "invalid equivalence claim")
    return tuple(role for role in ROLES if role in actual)


def select(receipt, producers):
    """Opt-in only; callers bind all original producer paths before selecting."""
    require(tuple(role for role, _ in producers) == ROLES, "expected both bootstrap roles")
    require(all(normal(path) == normal(receipt["producers"][role]["path"]) for role, path in producers),
            "execution path differs from the bound producer")
    receipt["execution_scope"] = SCOPE
    receipt["bootstrap_producers"] = receipt["producers"]
    actual, equivalence = expected(receipt, lambda path: Path(path).read_bytes())
    receipt["producers"], receipt["producer_equivalence"] = actual, equivalence
    validate(receipt)
    return [(role, path) for role, path in producers if role in actual]
