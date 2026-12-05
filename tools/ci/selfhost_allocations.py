#!/usr/bin/env python3
"""Validate allocation effects, evidence graphs and source identity on real compilers."""
import argparse
from collections import deque
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import selfhost_driver as driver


FIXTURES = driver.ROOT / "selfhost/tests/allocations90"
SPAWN = driver.ROOT / "selfhost/tests/threads78/run_unclaimed_results.yv"
MAY = "may_alloc"
UNKNOWN = "unknown"
NONE = "no_alloc"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON property")
    return result


def effect(obj):
    status = obj["status"]
    unknown = obj["has_unknown"]
    require(status in (MAY, NONE, UNKNOWN) and type(unknown) is bool, "invalid allocation effect")
    require(status != NONE or not unknown, "no_alloc erased unknown evidence")
    require(status != UNKNOWN or unknown, "unknown omitted its evidence bit")
    return status == MAY, unknown


def join(effects):
    effects = list(effects)
    return any(may for may, _ in effects), any(unknown for _, unknown in effects)


def report_graph(report, root):
    require(report["schema"] == "yavo-allocations/1" and report["analysis"]["mode"] == "conservative" and
            report["analysis"]["path_sensitive"] is False, "schema or analysis policy")
    require(report["diagnostics"]["schema"] == "yavo-diagnostics/p0" and
            report["diagnostics"]["error_count"] == 0, "successful query omitted checked diagnostics")
    subject = report["function_id"]
    functions = {subject: report}
    for fn in report["functions"]:
        require(fn["id"] not in functions and isinstance(fn["name"], str) and fn["name"], "duplicate or unnamed function")
        functions[fn["id"]] = fn
    require(all(type(i) is int and i >= 0 for i in functions), "invalid function ID")
    edges = {i: set() for i in functions}
    contents = {}

    def operations(ops, owner):
        require(isinstance(ops, list), "operation list")
        for op in ops:
            place = op["location"]
            path = root / place["file"]
            if path not in contents:
                contents[path] = path.read_bytes()
            data = contents[path]
            a, b = place["start"], place["end"]
            require(type(a) is int and type(b) is int and 0 <= a <= b <= len(data), "out-of-file byte offsets")
            lead = data[:a].decode()
            data[a:b].decode()
            require(place["line"] == lead.count("\n") + 1 and place["column"] == len(lead.rsplit("\n", 1)[-1]) + 1,
                    f"line/column disagree with UTF-8 byte location in {op['name']}")
            params = op["parameters"]
            callee = op["callee"]
            require(op["kind"] and op["name"] and callee["name"] == op["name"] and callee["reason"], "unlabelled operation")
            require(effect(params) == operations(params["operations"], owner), "argument effects do not match their evidence")
            nested = [operations(callee["operations"], owner)]
            for target in callee["targets"]:
                dest = target["id"]
                require(dest in functions and effect(target) == effect(functions[dest]), "unbound or unsolved target")
                if dest != subject:
                    require(target["name"] == functions[dest]["name"], "target name changed")
                edges[owner].add(dest)
                nested.append(effect(target))
            cm, cu = effect(callee)
            nm, nu = join(nested)
            require((not nm or cm) and (not nu or cu), "callee dropped nested or transitive effects")
            require(effect(op) == join((effect(params), effect(callee))), "operation erased an effect")
        return join(effect(op) for op in ops)

    for i, fn in functions.items():
        require(operations(fn["operations"], i) == effect(fn), "function summary disagrees with operations")
    seen = {subject}
    pending = deque([subject])
    while pending:
        for dest in edges[pending.popleft()] - seen:
            seen.add(dest)
            pending.append(dest)
    require(seen == set(functions), "report contains unrelated functions")


def find_operation(ops, name=None, kind=None):
    for op in ops:
        if (name is None or op["name"] == name) and (kind is None or op["kind"] == kind):
            yield op
        yield from find_operation(op["parameters"]["operations"], name, kind)
        yield from find_operation(op["callee"]["operations"], name, kind)


def project_hash(manifest, root):
    parts = hashlib.sha256()
    for item in manifest:
        path = item["relative_path"].encode()
        data = (root / item["path"]).read_bytes()
        require(item["bytes"] == len(data) and item["sha256"] == sha(data), "module identity")
        for value in (path, data):
            parts.update(len(value).to_bytes(8, "little"))
            parts.update(value)
    return parts.hexdigest()


def suite(binary, label, root, record, system):
    inputs = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    env = {**os.environ, "PATH": str(root / "empty-path"), "YAVO_HOME": str(root / "no-toolchain")}

    def invoke(*args):
        return subprocess.run([binary, "allocations", *args], cwd=root, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=60)

    def payload(proc, status=0):
        require(proc.returncode == status and not proc.stderr,
                f"expected {status}, got {proc.returncode}: {proc.stderr[:320]!r} {proc.stdout[:320]!r}")
        return json.loads(proc.stdout, object_pairs_hook=unique)

    counts = 0

    def passed(name):
        nonlocal counts
        counts += 1
        record["cases"].append({"producer": label, "case": name})
        print(f"{label}/{name}: passed", flush=True)

    def query(path, subject, status, unknown=False, reaches=None):
        r = payload(invoke(subject, "--file", path, "--json"))
        require(r["subject"] == subject and r["file"] == path and r["status"] == status and
                r["has_unknown"] is unknown and r["source_sha256"] == sha((root / path).read_bytes()),
                f"{path}/{subject} expected {status}/{unknown}, got {r.get('status')}/{r.get('has_unknown')}")
        report_graph(r, root)
        if reaches is not None:
            actual = sorted(x["name"] for x in r["functions"])
            require(actual == sorted(reaches), f"{subject} reachable functions: {actual}")
        return r

    for subject, status, unknown, calls in [
        ("pure", NONE, False, []), ("dispatch", UNKNOWN, True, []), ("mixed", MAY, True, ["dispatch"]),
        ("left", MAY, False, ["right"]), ("right", MAY, False, ["left"]),
        ("pureCycle", NONE, False, []), ("coldBranch", MAY, False, []),
        ("ident", UNKNOWN, True, []), ("ident.i64", NONE, False, []), ("main", NONE, False, ["ident.i64", "pure"]),
    ]:
        report = query("calls.yv", subject, status, unknown, calls)
        if subject == "dispatch":
            require(any(find_operation(report["operations"], kind="dynamic_call")), "missing opaque dispatch evidence")
        if subject == "mixed":
            require(any(op["parameters"]["has_unknown"] and op["callee"]["status"] == MAY
                        for op in find_operation(report["operations"])), "format hid unknown argument")
        if subject == "pureCycle":
            require(any(t["id"] == report["function_id"] for op in find_operation(report["operations"])
                        for t in op["callee"]["targets"]), "missing recursive edge")
        passed("calls/" + subject)

    report = query("calls.yv", "argEffect", MAY, reaches=["allowed"])
    require(any(op["parameters"]["status"] == MAY and op["callee"]["status"] == NONE
                for op in find_operation(report["operations"], "allowed")), "argument effects leaked into pure callee")
    passed("callee-versus-arguments")
    for subject, targets in [("discarded", ["Resource.drop"]), ("nested", ["Resource.drop"]),
                             ("method", ["Resource.cost"]), ("Resource.cost", []),
                             ("partial", ["Resource.drop", "fail"])]:
        report = query("cleanup.yv", subject, MAY, reaches=targets)
        if "Resource.drop" in targets:
            require(any(find_operation(report["operations"], kind="implicit_drop")), "missing implicit cleanup")
        if subject == "discarded":
            query("cleanup.yv", "temporary", MAY, reaches=["inspect", "Resource.drop"])
        passed("cleanup/" + subject)
    for subject, status, unknown in [("heapSize", NONE, False), ("heapPop", UNKNOWN, True),
                                     ("heapPush", MAY, True), ("heapDrop", UNKNOWN, True),
                                     ("read", NONE, False), ("add", MAY, False)]:
        query("containers.yv", subject, status, unknown)
        if subject == "heapDrop":
            query("containers.yv", "captured", MAY)
            query("containers.yv", "interrupted", MAY, True)
        passed("containers/" + subject)
    report = query("containers.yv", "sorted", MAY)
    require("compare" in [f["name"] for f in report["functions"]] and
            any(op["callee"]["targets"] for op in find_operation(report["operations"], kind="callback")),
            "lifted comparator lost its captured call graph")
    query("containers.yv", "ordered", MAY, reaches=["Key.cmp"])
    passed("sort-callback")
    report = query("spawn.yv", "main", MAY, reaches=["Item.drop", "make"])
    require(any(find_operation(report["operations"], kind="spawn")), "missing spawned-work evidence")
    passed("spawn-unclaimed-drop")

    for subject, status in [("floating", UNKNOWN), ("integer", NONE), ("external", UNKNOWN), ("absolute", UNKNOWN),
                            ("startup", NONE), ("slices", MAY), ("suffix", MAY)]:
        query("stdlib.yv", subject, status, status == UNKNOWN)
    passed("stdlib-scalar-ffi-and-owned-buffers")
    path = "modules/main.yv"
    dependency = root / "modules/b/foo.yv"
    relative = ["main.yv", "left.yv", "a/foo.yv", "right.yv", "b/foo.yv"]
    for subject, status in [("main", MAY), ("here", NONE), ("a/foo.f", NONE), ("b/foo.f", MAY)]:
        report = query(path, subject, status)
        manifest = report["sources"]
        require([s["relative_path"] for s in manifest] == relative and
                report["project_sha256"] == project_hash(manifest, root), "project snapshot/order")
        if subject == "b/foo.f":
            require(any(o["location"]["file"] == "modules/b/foo.yv" and o["location"]["line"] == 2
                        and b'"original"' in dependency.read_bytes()[o["location"]["start"]:o["location"]["end"]]
                        for o in find_operation(report["operations"])), "module evidence is not located in source bytes")
        passed("module/" + subject)
    before = dependency.read_bytes()
    try:
        dependency.write_bytes(before.replace(b"original", b"modified"))
        updated = query(path, "b/foo.f", MAY)
        require(report["source_sha256"] == updated["source_sha256"] and
                updated["project_sha256"] == project_hash(updated["sources"], root) != report["project_sha256"],
                "dependency content did not change project identity")
    finally:
        dependency.write_bytes(before)
    passed("changed-module")
    for subject in ("foo.f", "doesNotExist"):
        err = payload(invoke("--json", "--file", path, subject), 2)
        require(err["schema"] == "yavo-allocations/1" and err["status"] == "unknown" and
                err["subject"] == subject and err["source_sha256"] == sha((root / path).read_bytes()) and err["error"],
                "unresolved subject")
    passed("missing-and-ambiguous")
    report = query("calls.yv", "mixed", MAY, True)
    human = invoke("--file", "calls.yv", "mixed")
    title, body = human.stdout.decode().split("\n", 1)
    require(human.returncode == 0 and title.rstrip("\r") == "mixed: may_alloc" and
            json.loads(body) == report["operations"], "human output must expose the same operation tree")
    require(payload(invoke("--json-diagnostics", "--file", "calls.yv", "mixed", "--json")) == report, "option aliases")
    passed("text-and-json-aliases")
    multibyte = root / "源 file.yv"
    # The method call starts after a non-ASCII literal on the same CRLF line.
    multibyte.write_bytes('// header\r\nfn demo() -> String { if "é甲".len() > 0 { return "bytes".toString() }\r\n return String{} }\r\nfn main() {}\r\n'.encode())
    utf = query(multibyte.name, "demo", MAY)
    require(any(o["location"]["line"] == 2 for o in find_operation(utf["operations"])), "missing UTF-8 location")
    multibyte.unlink()
    passed("utf8-columns-and-crlf")
    for args in ([], ["pure"], ["--json", "--file", "calls.yv"], ["pure", "--file"],
                 ["pure", "extra", "--file", "calls.yv"], ["pure", "--file", "calls.yv", "--target", "x"],
                 ["pure", "--file", "calls.yv", "--file", "calls.yv"], ["pure", "--file", "missing.yv", "--json"]):
        proc = invoke(*args)
        require(proc.returncode == 2 and proc.stderr and not proc.stdout, "usage/read failure: " + repr(args))
    passed("usage")
    warning = root / "warning.yv"
    warning.write_bytes(b"fn main() { let unused = 1 }\n")
    doc = query(warning.name, "main", NONE)["diagnostics"]
    require(doc["warning_count"] == 1 and doc["diagnostics"][0]["code"] == "W0001", "missing checked warning")
    human = invoke("main", "--file", warning.name)
    require(human.returncode == 0 and b"W0001" in human.stderr, "text warning routed incorrectly")
    for body in (b'fn main() { let math = "x"\n println(math.len()) }\n',
                 b'fn math() -> int { return 5 }\nfn main() { println(math()) }\n'):
        warning.write_bytes(b"use std/math\n" + body)
        doc = query(warning.name, "main", NONE)["diagnostics"]
        require([d["code"] for d in doc["diagnostics"]] == ["W0003"],
                "a local binding or function consumed the unrelated std/math import")
    warning.unlink()
    passed("nonfatal-diagnostic")
    broken = root / "broken.yv"
    for source in (b"fn main() { missing() }\n", b"fn main( {}\n"):
        broken.write_bytes(source)
        d = payload(invoke("doesNotExist", "--file", "broken.yv", "--json"), 1)
        require(d["schema"] == "yavo-diagnostics/p0" and d["error_count"] > 0 and d["diagnostics"], "frontend precedence")
    helper = root / "helper.yv"
    uses_math = b"use std/math\n"
    entry = b"use helper\n" + uses_math + b"fn main() { println(math.sqrt(helper.value())) }\n"
    module = uses_math + b"pub fn value() -> f64 { return math.sqrt(4.0) }\n"
    broken.write_bytes(entry)
    helper.write_bytes(module)
    query(broken.name, "main", UNKNOWN, True)
    for file, source in [(broken, entry), (helper, module)]:
        file.write_bytes(uses_math + source)
        doc = payload(invoke("main", "--file", broken.name, "--json"), 1)
        require(doc["schema"] == "yavo-diagnostics/p0" and
                any(d["code"] == "E0011" and d["file"] == file.name for d in doc["diagnostics"]),
                "duplicate standard module import lost its source file")
        file.write_bytes(source)
    helper.unlink()
    broken.write_bytes(b"\xff")
    proc = invoke("main", "--file", "broken.yv", "--json")
    require(proc.returncode == 2 and proc.stderr and not proc.stdout, "invalid UTF-8 input")
    broken.unlink()
    passed("invalid-source")
    if system:
        for name in ("source", "exe", "stamp"):
            query("system.yv", name, MAY)
        passed("selfhost-only-standard-library")
    require(inputs == {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()},
            "query modified inputs or produced files")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--bootstrap-output", type=Path)
    group.add_argument("--candidate", type=Path)
    parser.add_argument("--frozen-reference", action="store_true", help="test only the frozen compiler's standard library")
    parser.add_argument("--output", type=Path, default=driver.ROOT / "compiler/target/ci/selfhost-allocations")
    args = parser.parse_args()
    if args.frozen_reference and not args.candidate:
        parser.error("--frozen-reference requires --candidate")
    bound = {}
    result = {"schema": "yavo-selfhost-allocation-acceptance/1", "status": "running", "cases": []}
    try:
        if args.candidate:
            producers = [("candidate", args.candidate.resolve())]
        else:
            producers, result["bootstrap"] = driver.bootstrap_drivers(args.bootstrap_output, bound)
        result["producers"] = {label: driver.bind(bound, p) for label, p in producers}
        result["fixtures"] = {p.relative_to(driver.ROOT).as_posix(): driver.bind(bound, p)
                              for p in [*sorted(FIXTURES.rglob("*.yv")), SPAWN, Path(__file__).resolve()]}
        for label, binary in producers:
            with tempfile.TemporaryDirectory(prefix="yavo-alloc-") as tmp:
                root = Path(tmp)
                shutil.copytree(FIXTURES, root, dirs_exist_ok=True)
                shutil.copyfile(SPAWN, root / "spawn.yv")
                suite(binary, label, root, result, not args.frozen_reference)
        require(all(driver.digest(p) == h for p, h in bound.items()), "bound inputs changed")
        result["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as exc:
        result["error"] = repr(exc)
        result["status"] = "failed"
        raise
    finally:
        driver.save(args.output / "receipt.json", result)


if __name__ == "__main__":
    main()
