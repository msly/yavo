#!/usr/bin/env python3
"""Check fix reports, replay each published patch, and inspect actual source bytes."""
import argparse
from collections import Counter
import errno
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

if os.name == "posix":
    import resource

import selfhost_driver as driver
import selfhost_fix_snapshot as snapshot
import csv_support as support
import producer_equivalence


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), "duplicate JSON key")
    return data


def replay(source, proposals):
    edits = []
    for proposal in proposals:
        require(all(isinstance(proposal[key], str) and proposal[key] for key in ("id", "title", "impact")),
                "missing repair description")
        require(proposal["preconditions"] and all(isinstance(p, str) and p for p in proposal["preconditions"]),
                "missing precondition")
        category = proposal["applicability"]
        scopes = {"candidate": "single-candidate", "automatic": "automatic-set"}
        require(proposal["recheck"] == "passed" and scopes[category] == proposal["recheck_scope"], "unverified edit")
        parts = proposal["edits"]
        canonical = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        require(parts and proposal["patch_id"] == proposal["id"] + ":" + sha(canonical), "wrong patch identity")
        for item in parts:
            a, b = item["start"], item["end"]
            require(type(a) is int and type(b) is int and 0 <= a <= b <= len(source), "invalid byte range")
            source[:a].decode("utf-8")
            source[:b].decode("utf-8")
            replacement = item["replacement"].encode("utf-8")
            require(replacement != source[a:b], "advertised empty edit")
            edits.append((a, b, replacement))
    result = source
    next_start = len(source) + 1
    for a, b, replacement in sorted(set(edits), reverse=True):
        require(b <= next_start and a < next_start, "overlapping edits")
        result = result[:a] + replacement + result[b:]
        next_start = a
    return result


COMPLEX_RECEIVER_SOURCE = b'''
fn pick(v: inout Vec[Vec[int]]) -> &inout Vec[int] of v {
    println("receiver")
    return &v[0]
}
fn argument(v: Vec[Vec[int]]) -> int {
    println("argument")
    return v.len()
}
fn main() {
    var v: Vec[Vec[int]] = [[1]]
    pick(&v).push(argument(v))
    println(v[0].len())
}
'''


def complex_receiver_evidence(binary, label, evidence_dir):
    """Replay the original published candidate and execute its explicit order change."""
    evidence_dir.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="complex-receiver-", dir=evidence_dir)).resolve()
    source = directory / "original.yv"
    source.write_bytes(COMPLEX_RECEIVER_SOURCE)
    commands = []

    def execute(name, args, env, code, stdout=None):
        record, out, err = support.execute(args, directory / name, directory, os.environ, env, 300)
        commands.append({"id": name, "command": record})
        require(record["exit_code"] == code and not record["timed_out"] and record["launch_error"] is None
                and err == b"" and (stdout is None or out == stdout), "complex receiver " + name)
        return out

    offline = {"PATH": str(directory / "no-tools"), "YAVO_HOME": str(directory / "no-home")}
    check = json.loads(execute("check-original", [binary, "check", source, "--json"], offline, 1), object_pairs_hook=unique)
    require(check["error_count"] == 1 and check["diagnostics"][0]["code"] == "E0403"
            and any(f["id"] == "hoist-argument" for f in check["diagnostics"][0]["fixes"]),
            "complex receiver must report exactly one borrow conflict with the candidate")
    report = json.loads(execute("fix-original", [binary, "fix", source, "--json"], offline, 1), object_pairs_hook=unique)
    require(report["changed"] is False and report["would_change"] is False and report["automatic"] == []
            and report["applied"] == [] and source.read_bytes() == COMPLEX_RECEIVER_SOURCE,
            "candidate-only fix changed the original")
    candidates = [c for c in report["candidates"] if c["id"] == "hoist-argument"]
    require(len(candidates) == 1 and candidates[0]["applicability"] == "candidate"
            and candidates[0]["recheck"] == "passed", "missing checked hoist candidate")
    edited = replay(COMPLEX_RECEIVER_SOURCE, candidates)
    trial = directory / "independent-candidate.yv"
    trial.write_bytes(edited)
    check = json.loads(execute("check-candidate", [binary, "check", trial, "--json"], offline, 0), object_pairs_hook=unique)
    require(check["error_count"] == 0 and trial.read_bytes() == edited, "published candidate does not recheck")
    builds = []
    for mode in ("debug", "release"):
        target = directory / mode
        target.mkdir()
        executable = target / ("program" + driver.EXE)
        emitted = target / "program.c"
        env = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1", "YAVO_NO_PCH": "1", "YAVO_CC": "",
               "ZIG_GLOBAL_CACHE_DIR": str(directory / "empty-caches/global"),
               "ZIG_LOCAL_CACHE_DIR": str(directory / "empty-caches/local")}
        args = [binary, "build", trial, "--emit-c", emitted, "-o", executable]
        if mode == "release":
            args.append("--release")
        execute("build-" + mode, args, env, 0, b"")
        execute("run-" + mode, [executable], {"YAVO_ALLOC_CHECK": "1"}, 0, b"argument\nreceiver\n2\n")
        builds.append({"mode": mode, "c": support.identity(emitted), "executable": support.identity(executable)})
    require(source.read_bytes() == COMPLEX_RECEIVER_SOURCE and trial.read_bytes() == edited, "execution changed source bytes")
    return {"producer": label, "origin_revision": "82ed3252026e240abb584697727308b5bb95c954",
            "origin_file": "compiler/tests/mutref_returns.rs",
            "origin_file_sha256": "d2435939078b9cc79efcfc2f4b29b6a9fbf45d14d36d2609f52d822658cf7618",
            "origin_test": "complex_receiver_fix_remains_candidate_only_and_changes_order_explicitly",
            "source": support.identity(source), "candidate": support.identity(trial), "commands": commands,
            "builds": builds, "stdout_hex": b"argument\nreceiver\n2\n".hex(), "alloc_check": True}


def original_fix_edges(binary, label, evidence_dir, effectful_source):
    """Retain the three original fix.rs controls whose assertions include execution or spans."""
    original = {
        "control-flow": b'fn main() {\n    var v: Vec[int] = [1]\n    if false {\n        v.push(v.len())\n    }\n    while v.len() < 4 {\n        v.push(v.len())\n    }\n    println(v.len())\n}\n',
        "side-effecting-argument": b'fn read(v: Vec[int]) -> int {\n    println("read")\n    return v.len()\n}\nfn main() {\n    var v: Vec[int] = [1, 2]\n    v.push(read(v))\n}\n',
        "conditional-argument": b'fn main() {\n    var v: Vec[int] = [1, 2]\n    let n: ?int = 1\n    v.push(n ?? v.len())\n}\n',
        "unsupported-receiver": effectful_source.encode(),
        "diagnostic-span": b'fn main() {\n    var v: Vec[int] = [1]\n    v.push(v.pop() ?? 0)\n}\n',
    }
    evidence_dir.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="original-fix-edges-", dir=evidence_dir)).resolve()
    commands, sources, artifacts = [], {}, []
    offline = {"PATH": str(directory / "no-tools"), "YAVO_HOME": str(directory / "no-home")}

    def execute(name, args, env, codes, stdout=None):
        row, out, err = support.execute(args, directory / "commands" / name, directory, os.environ, env, 300)
        commands.append({"id": name, "command": row})
        require(row["exit_code"] in codes and row["timed_out"] is False and row["launch_error"] is None
                and err == b"" and (stdout is None or out == stdout), "original fix edge " + name)
        return out

    for name, data in original.items():
        source = directory / (name + ".yv")
        source.write_bytes(data)
        sources[name] = support.identity(source)
        operation = "check" if name == "diagnostic-span" else "fix"
        report = json.loads(execute(name, [binary, operation, source, "--json"], offline,
                                   [1] if name == "diagnostic-span" else [0, 1]), object_pairs_hook=unique)
        require(source.read_bytes() == data, name + " changed original bytes")
        if operation == "fix":
            require(report["automatic"] == [] and report["applied"] == [] and report["changed"] is False,
                    name + " unexpectedly hoisted an expression")
            if name == "control-flow":
                require(commands[-1]["command"]["exit_code"] == 0, "valid receiver reads rejected")
        else:
            require(report["schema"] == "yavo-diagnostics/p0", "original diagnostic schema")
            errors = [d for d in report["diagnostics"] if d["code"] == "E0403"]
            require(len(errors) == 1 and errors[0]["line"] == 3 and isinstance(errors[0]["primary"], dict),
                    "original actionable diagnostic location")
            fixes = errors[0]["fixes"]
            require(len(fixes) == 1 and fixes[0]["id"] == "hoist-argument"
                    and fixes[0]["applicability"] == "candidate" and fixes[0]["recheck"] == "passed",
                    "original diagnostic must expose exactly one checked candidate")
            replay(data, fixes)
    for mode in ("debug", "release"):
        target = directory / mode
        target.mkdir()
        executable, emitted = target / ("program" + driver.EXE), target / "program.c"
        env = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1", "YAVO_NO_PCH": "1", "YAVO_CC": "",
               "ZIG_GLOBAL_CACHE_DIR": str(directory / "empty-caches/global"),
               "ZIG_LOCAL_CACHE_DIR": str(directory / "empty-caches/local")}
        args = [binary, "build", directory / "control-flow.yv", "--emit-c", emitted, "-o", executable]
        if mode == "release":
            args.append("--release")
        execute("build-" + mode, args, env, [0], b"")
        execute("run-" + mode, [executable], {"YAVO_ALLOC_CHECK": "1"}, [0], b"4\n")
        artifacts.append({"mode": mode, "c": support.identity(emitted), "executable": support.identity(executable)})
    require(all((directory / (name + ".yv")).read_bytes() == data for name, data in original.items()),
            "original fix sources changed during execution")
    return {"producer": label, "origin_revision": "82ed3252026e240abb584697727308b5bb95c954",
            "origin_file": "compiler/tests/fix.rs", "origin_file_sha256": "241ff004287b81f6a5480dad3512e510e09ad648b77e25819f1dbf5315fae335",
            "origin_tests": ["receiver_reads_in_arguments_compile_without_splitting",
                "side_effecting_conditional_and_unsupported_receivers_are_never_automatically_hoisted",
                "check_json_exposes_actionable_fixes_without_writing_the_source"],
            "sources": sources, "commands": commands, "artifacts": artifacts,
            "additional_control": "Release and ALLOC_CHECK strengthen the original Debug stdout assertion"}


def suite(binary, label, root, receipt, save, fixture, active, evidence_dir):
    app = root / "source file.yv"
    trial = root / "independent trial.yv"
    # fix/check must work offline, even if no external compiler is installed.
    env = {**os.environ, "PATH": str(root / "no-tools"), "YAVO_HOME": str(root / "no-home")}

    def start_case(name):
        active.update(case=name, phase="setup")

    def invoke(*args, preexec_fn=None):
        if args[0] == "fix":
            active["phase"] = "dry-run" if "--dry-run" in args else "apply"
        else:
            active["phase"] = args[0]
        return subprocess.run([binary, *args], cwd=root, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=60, preexec_fn=preexec_fn)

    def payload(proc, code):
        require(proc.returncode == code and not proc.stderr,
                f"expected {code}, got {proc.returncode}: {proc.stderr[:500]!r}, {proc.stdout[:500]!r}")
        return json.loads(proc.stdout, object_pairs_hook=unique)

    def log():
        name = active["case"]
        receipt["cases"].append({"producer": label, "case": name})
        save()
        print(f"{label}/{name}: passed", flush=True)

    def single(name, source, expected=None, autos=(), candidates=(), *, error=False, blocked=False,
               candidate_edits=None, check_trace=None, exact_error_codes=None):
        start_case(name)
        source = source.encode()
        expected = source if expected is None else expected.encode()
        app.write_bytes(source)
        if check_trace:
            check_trace("trace-before-repair")
        dry_exit = int(error)
        apply_exit = 0 if expected != source else dry_exit
        dry = payload(invoke("fix", "--dry-run", app.name, "--json-diagnostics"), dry_exit)
        require(app.read_bytes() == source, name + " dry-run wrote to file")
        require(dry["schema"] == "yavo-fix/1" and dry["file"] == app.name, name + " schema/path")
        require(dry["dry_run"] is True and dry["changed"] is False and dry["applied"] == [], name + " dry-run flags")
        require(dry["would_change"] is (expected != source) and dry["blocked_automatic"] is blocked, name + " planning flags")
        require(dry["source_sha256"] == dry["result_sha256"] == sha(source) and dry["preview_sha256"] == sha(expected),
                name + " snapshot/preview hashes")
        require(Counter(f["id"] for f in dry["automatic"]) == Counter(autos), name + " automatic IDs: " + str(dry["automatic"]))
        require(Counter(f["id"] for f in dry["candidates"]) == Counter(candidates), name + " candidate IDs: " + str(dry["candidates"]))
        require(all(f["applicability"] == "automatic" for f in dry["automatic"]), name + " automatic classification")
        require(all(f["applicability"] == "candidate" for f in dry["candidates"]), name + " candidate classification")
        published = dry["automatic"] + dry["candidates"]
        attached = {f["patch_id"] for d in dry["original_diagnostics"] for f in d["fixes"]}
        require(len(published) == len(attached) and {f["patch_id"] for f in published} == attached, name + " unattached repair")
        require(dry["original_diagnostics"] == dry["diagnostics"] and
                dry["error_count"] == sum(d["severity"] == "ERROR" for d in dry["diagnostics"]) and
                dry["warning_count"] == sum(d["severity"] == "WARN" for d in dry["diagnostics"]), name + " diagnostic counts")
        if exact_error_codes is not None:
            require([d["code"] for d in dry["diagnostics"] if d["severity"] == "ERROR"] == exact_error_codes,
                    name + " exact original error multiplicity")
        require(replay(source, dry["automatic"]) == expected, name + " automatic edit replay")
        if published:
            checked = payload(invoke("check", app.name, "--json"), dry_exit)
            advertised = {f["patch_id"] for d in checked["diagnostics"] for f in d["fixes"]}
            require(advertised == attached and app.read_bytes() == source, name + " check/fix proposals differ")
        actual_edits = []
        for f in dry["candidates"]:
            trial.write_bytes(replay(source, [f]))
            actual_edits.extend(part["replacement"] for part in f["edits"])
            outcome = invoke("check", trial.name, "--json")
            require(outcome.returncode == 0, name + " candidate does not compile: " + repr(outcome.stdout[:400]))
        if candidate_edits is not None:
            require(sorted(actual_edits) == sorted(candidate_edits), name + " candidate alternatives")
        applied = payload(invoke("fix", "--json", app.name), apply_exit)
        require(applied["automatic"] == dry["automatic"] and applied["candidates"] == dry["candidates"], name + " unstable plan")
        require(applied["original_diagnostics"] == dry["original_diagnostics"] and applied["source_sha256"] == sha(source),
                name + " lost original diagnostics")
        require(applied["changed"] is (expected != source) and applied["would_change"] is (expected != source)
                and applied["dry_run"] is False and applied["blocked_automatic"] is blocked, name + " apply flags")
        require(applied["applied"] == dry["automatic"] and app.read_bytes() == expected and
                applied["result_sha256"] == applied["preview_sha256"] == sha(expected), name + " publication")
        if expected != source:
            require(applied["error_count"] == 0 and invoke("check", app.name).returncode == 0, name + " edited file rejected")
            second = payload(invoke("fix", app.name, "--json"), 0)
            require(second["applied"] == [] and second["automatic"] == [] and second["changed"] is False
                    and app.read_bytes() == expected, name + " second run changed the result")
        if check_trace:
            check_trace("trace-after-repair")
        log()

    start_case("option-errors")
    for args in ([], ["--json"], [app.name, "other.yv"], [app.name, "--bogus"], [app.name, "--release"],
                 [app.name, "--emit-c", "unexpected.c"], [app.name, "-o", "unexpected.bin"]):
        p = invoke("fix", *args)
        require(p.returncode == 2 and not p.stdout and p.stderr, "usage: " + repr(args))
    log()
    single("clean", 'fn main() { println("ok") }\n')
    src = '// 中文\r\nfn main() {\r\n\tlet count = 2 // 未用\r\n\tlet _count = 3\r\n\tprintln(_count)\r\n}\r\n'
    single("utf8-crlf-name-collision", src, src.replace("let count", "let _count2"), ["rename-unused"])
    src = "fn main() {\n var count = 0\n count = 3\n println(0)\n}\n"
    single("rename-write-only-binding", src, src.replace("count", "_count"), ["rename-unused"])
    single("write-through-inout", "fn change(n: inout int) { n = 9 }\nfn main() { var n = 1\n change(&n)\n println(n) }\n")
    src = ('struct Resource: Drop {\n tag: String\n fn drop(inout self) { println("drop ${self.tag}") }\n}\n'
           'fn fail() -> int ! Resource { return err(Resource{tag: "error".toString()}) }\n'
           'fn fallback() -> int { println("fallback")\n return 7 }\n'
           'fn main() {\n let unused = Resource{tag: "local".toString()}\n'
           ' let n = fail() catch failure => fallback()\n println(n)\n println("body")\n}\n')
    trace = b"fallback\ndrop error\n7\nbody\ndrop local\n"
    def run_resource(phase):
        active["phase"] = phase
        evidence_dir.mkdir(parents=True, exist_ok=True)
        for release in (False, True):
            mode = "release" if release else "debug"
            directory = Path(tempfile.mkdtemp(prefix=phase + "-" + mode + "-", dir=evidence_dir))
            source, emitted = directory / "original.yv", directory / "program.c"
            source.write_bytes(app.read_bytes())
            executable = directory / ("program" + driver.EXE)
            env = {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1", "YAVO_NO_PCH": "1", "YAVO_CC": ""}
            env.update(ZIG_GLOBAL_CACHE_DIR=str(directory / "empty-caches/global"),
                       ZIG_LOCAL_CACHE_DIR=str(directory / "empty-caches/local"))
            argv = [binary, "build", source, "-o", executable, "--emit-c", emitted]
            if release:
                argv.append("--release")
            built, out, err = support.execute(argv, directory / "build", directory, os.environ, env, 300)
            require(built["exit_code"] == 0 and not built["timed_out"] and built["launch_error"] is None,
                    "resource " + phase + "/" + mode + " build: " + repr((out, err[:450])))
            ran, out, err = support.execute([executable], directory / "run", directory, os.environ, env, 30)
            require(ran["exit_code"] == 0 and not ran["timed_out"] and ran["launch_error"] is None
                    and out == trace and err == b"", "resource " + phase + "/" + mode + " exact destruction trace")
            require(source.read_bytes() == app.read_bytes(), "resource trace modified source")
            receipt.setdefault("resource_trace", []).append({
                "producer": label, "phase": phase, "mode": mode, "source": support.identity(source),
                "generated_c": support.identity(emitted), "binary": support.identity(executable),
                "build": built, "run": ran, "expected_stdout": trace.decode(), "expected_stderr": "",
                "allocation_check": True})
            save()
    single("catch-and-drop-lifetimes", src, src.replace("let unused", "let _unused").replace("catch failure", "catch _failure"),
           ["rename-unused", "rename-unused"], check_trace=run_resource)
    src = "fn keep(_n: int) { let _x = 1 }\nfn main() { let x = 2\n keep(1) }\n"
    single("function-local-fresh-name", src, src.replace("let x", "let _x"), ["rename-unused"])
    src = "fn _count() -> int { return 7 }\nfn main() {\n    let count = 1\n    println(_count())\n}\n"
    single("fresh-name-does-not-shadow-call", src, src.replace("let count", "let _count2"), ["rename-unused"])
    src = 'fn literal(static: str) -> str of static {\n    return "x"\n}\nfn main() {\n    println(literal("arg"))\n}\n'
    single("static-parameter-preserves-return-contract", src,
           src.replace("literal(static:", "literal(_static:"), ["rename-unused"])
    single("compound-write-and-interpolation-reads", 'fn main() {\n    var count = 0\n    count = 3\n    count += 4\n'
           '    let message = "ok"\n    println("${message}")\n}\n')
    src = 'use std/{io, math, os} // grouped\nfn main() { println(math.sqrt(9.0)) }\n'
    single("remove-grouped-imports", src, src.replace("io, math, os", "math"), ["remove-unused-import"])
    src = 'use std/math // keep the comment\nfn main() {\n    println("math.sqrt(9.0) // text")\n}\n'
    single("import-removal-preserves-comment-and-string", src, src.replace("use std/math", ""), ["remove-unused-import"])
    src = '// 中文\r\nfn main() {\r\n println(math.sqrt(9.0))\r\n}\r\n'
    single("add-import-crlf", src, "use std/math\r\n" + src, ["add-import"], error=True)
    src = 'fn main() { println(math.sqrt(9.0))\n println(os.args().len()) }\n'
    single("multiple-missing-modules", src, "use std/math\nuse std/os\n" + src, ["add-import"], error=True)
    src = "use std/math\nuse std/math\nfn main() { let count = 1 }\n"
    single("duplicate-import-blocks-automatic-set", src, error=True, blocked=True)
    src = 'use std/io // keep\nfn main() {\n let unused = 8\n println(math.sqrt(9.0)) }\n'
    expected = src.replace("use std/io", "").replace("fn main", "use std/math\nfn main").replace("let unused", "let _unused")
    single("group-wide-recheck", src, expected, ["rename-unused", "add-import", "remove-unused-import"], error=True)
    src = 'use std/math\npub fn rooted[T](_x: T) -> int {\n println("sqrt=${math.sqrt(4.0)}")\n return 2\n}\nfn main() { println("ok") }\n'
    single("import-in-uninstantiated-generic", src)
    generics = [
        ("math", "direct", "pub fn rooted[T](_value: T) -> f64 {\n    return math.sqrt(4.0)\n}\n"),
        ("sync", "type", 'pub fn rooted[T](_value: T) -> int {\n    let shared: Arc[String] = Arc("x".toString())\n    return shared.len()\n}\n'),
        ("math", "interpolation", 'pub fn rooted[T](_value: T) -> int {\n    println("sqrt=${math.sqrt(4.0)}")\n    return 2\n}\n'),
    ]
    for module, kind, body in generics:
        src = "use std/" + module + "\n" + body + 'fn main() {\n    println("ok")\n}\n'
        name = "generic-import-later-instantiation-" + kind
        app.write_bytes(src.encode())
        checked = payload(invoke("check", app.name, "--json"), 0)
        # The Rust test's W0003 setup premise is historical. The accepted fix89
        # rule protects every syntactic use, including an uninstantiated body;
        # retain that repair contract and the later-instantiation assertion.
        receipt.setdefault("historical_diagnostic_dispositions", []).append({
            "producer": label, "case": name, "source_sha256": sha(src.encode()),
            "origin_revision": "82ed3252026e240abb584697727308b5bb95c954",
            "historical_test": "compiler/tests/fix.rs::imports_used_only_by_uninstantiated_generics_survive_fix_and_later_instantiation",
            "historical_warning_premise": "W0003", "current_diagnostic_codes": [d["code"] for d in checked["diagnostics"]],
            "accepted_rule": "fix89 import-in-uninstantiated-generic; fix_imports.removeGroup requires no syntactic reference",
            "retained_assertions": ["fix preserves source and import", "no automatic/applied edits", "later instantiation checks successfully"]})
        single(name, src)
        start_case(name + "-instantiated")
        instantiated = src.replace('println("ok")', "println(rooted(1))").encode()
        app.write_bytes(instantiated)
        payload(invoke("check", app.name, "--json"), 0)
        require(app.read_bytes() == instantiated, name + " instantiated check modified source")
        log()
    generic = "fn f[T](x: T, y: T) -> T { let unused = 1\n return x }\n"
    single("unused-generic-body", generic + "fn main() {}\n")
    src = generic + "fn main() { println(f(1, 3)) }\n"
    single("instantiated-generic-warnings", src, src.replace(" y: T", " _y: T").replace("let unused", "let _unused"),
           ["rename-unused", "rename-unused"])
    single("two-phase-receiver", fixture("T-V1"))
    single("blocked-unrelated-error", "fn main() {\n let unused = 1\n missing()\n}\n", error=True, blocked=True)
    single("unknown-module-no-guessing", "fn main() { println(maths.sqrt(9.0)) }\n", error=True)
    single("return-source", fixture("T-GF1"), candidates=["add-of"], error=True, candidate_edits=[" of text"])
    src = 'fn literal(a: str, b: str) -> str {\n return "x"\n}\nfn main() { println(literal("a", "b")) }\n'
    single("return-source-choices", src, candidates=["add-of"] * 4, error=True, blocked=True,
           candidate_edits=[" of a", " of b", " of (a, b)", " of static"])
    src = fixture("T-F2")
    single("owned-field-choices", src, candidates=["borrow", "clone", "take"], error=True)
    shadow = "fn take(s: &String) -> String { return s.clone() }\n"
    single("shadowed-take", src.replace("fn main()", shadow + "fn main()"), candidates=["borrow", "clone"], error=True)
    single("candidate-recheck-other-error", src.replace("keep(b.name)", "keep(b.name)\n    missing()"), error=True)
    single("effectful-receiver", fixture("T-V3"), candidates=["hoist-argument"], error=True,
           exact_error_codes=["E0403"])
    start_case("original-complex-candidate-execution-order")
    receipt.setdefault("complex_receiver_trace", []).append(complex_receiver_evidence(binary, label, evidence_dir))
    log()
    start_case("original-fix-control-flow-arguments-and-span")
    receipt.setdefault("original_fix_edges", []).append(original_fix_edges(binary, label, evidence_dir, fixture("T-V3")))
    log()

    start_case("invalid-utf8")
    bad = b'fn main() {}\n\xff\x00'
    app.write_bytes(bad)
    for flags in (["--json"], ["--dry-run", "--json"]):
        report = payload(invoke("fix", app.name, *flags), 1)
        require(report["source_sha256"] == report["result_sha256"] == report["preview_sha256"] == sha(bad),
                "invalid UTF-8 byte hash")
        require(report["error_count"] == 1 and report["diagnostics"][0]["code"] == "E0020" and
                not report["changed"] and not report["would_change"] and not report["automatic"] and
                not report["applied"] and not report["candidates"] and app.read_bytes() == bad, "invalid UTF-8 edits")
    log()
    start_case("multi-file-existing-and-missing")
    src = b"use lib\nfn main() { let unused = 1\n println(lib.answer()) }\n"
    lib = root / "lib.yv"
    app.write_bytes(src)
    for exists in (False, True):
        if exists:
            lib.write_bytes(b"pub fn answer() -> int { return 7 }\n")
        for flag in ([], ["--dry-run"]):
            report = payload(invoke("fix", app.name, *flag, "--json"), 1)
            require(report["schema"] == "yavo-diagnostics/p0" and report["diagnostics"][0]["code"] == "U0001",
                    "multi-file refusal")
            require(app.read_bytes() == src and lib.exists() is exists, "multi-file refusal wrote source")
            if exists:
                require(lib.read_bytes() == b"pub fn answer() -> int { return 7 }\n", "imported file changed")
    log()
    start_case("human-output")
    src = b"fn main() { let unused = 7 }\n"
    app.write_bytes(src)
    p = invoke("fix", app.name, "--dry-run")
    require(p.returncode == 0 and not p.stdout and b"dry run" in p.stderr and app.read_bytes() == src, "text preview")
    p = invoke("fix", app.name)
    require(p.returncode == 0 and not p.stdout and b"fixed" in p.stderr and
            app.read_bytes() == src.replace(b"unused", b"_unused"), "text apply")
    log()
    start_case("file-errors-and-read-only")
    app.write_bytes(src)
    for target in (root, root / "missing.yv"):
        p = invoke("fix", target, "--json")
        require(p.returncode == 2 and p.stderr and not p.stdout, "non-file accepted: " + str(target))
    app.chmod(stat.S_IREAD)
    try:
        require(invoke("fix", app.name, "--dry-run", "--json").returncode == 0, "read-only preview")
        p = invoke("fix", app.name, "--json")
        require(p.returncode == 4 and not p.stdout and p.stderr and app.read_bytes() == src, "read-only source replaced")
    finally:
        app.chmod(stat.S_IREAD | stat.S_IWRITE)
    log()
    if os.name == "posix":
        start_case("link-refusal-and-permissions")
        alias = root / "alias.yv"
        alias.symlink_to(app)
        p = invoke("fix", alias.name, "--json")
        require(p.returncode == 2 and not p.stdout and alias.is_symlink() and app.read_bytes() == src, "followed symlink")
        alias.unlink()
        os.link(app, alias)
        p = invoke("fix", app.name, "--json")
        require(p.returncode == 4 and not p.stdout and alias.samefile(app) and app.read_bytes() == src, "replaced hard link")
        alias.unlink()
        app.chmod(0o640)
        p = invoke("fix", app.name, "--json")
        require(p.returncode == 0 and app.stat().st_mode & 0o777 == 0o640 and app.read_bytes() != src, "source mode changed")
        require(not list(root.glob(".yavo-fix-*.tmp")), "unreleased temporary file")
        log()

        start_case("repair-checker-descriptor-limit")
        app.write_bytes(src)
        # Stdio and runWith's three redirected streams leave one descriptor for its two-ended pipe.
        def limit_descriptors():
            resource.setrlimit(resource.RLIMIT_NOFILE, (7, 7))

        expected = f"cannot start repair checker: Io(code: {errno.EMFILE})\n".encode()
        for flags in (["--dry-run"], []):
            p = invoke("fix", app.name, "--json", *flags, preexec_fn=limit_descriptors)
            unchanged = app.read_bytes() == src
            require(p.returncode == 4 and p.stdout == b"" and p.stderr == expected and unchanged,
                    f"descriptor limit: exit {p.returncode}, source unchanged {unchanged}, "
                    f"stdout {p.stdout[:500]!r}, stderr {p.stderr[:500]!r}")
        log()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--candidate", type=Path)
    group.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--coalesce-identical-producers", action="store_true",
                        help="Core only: execute byte-identical bootstrap producers once")
    parser.add_argument("--output", type=Path, default=driver.ROOT / "compiler/target/ci/selfhost-fix")
    args = parser.parse_args()
    if args.coalesce_identical_producers and args.candidate:
        parser.error("--coalesce-identical-producers requires --bootstrap-output")
    bound = {}
    receipt = {"schema": "yavo-selfhost-fix/2" if args.coalesce_identical_producers else "yavo-selfhost-fix/1",
               "status": "running", "cases": [], "fixture_inputs": {}}

    def save():
        driver.save(args.output / "receipt.json", receipt)

    def fixture(name):
        active.update(case=name, phase="load-fixture")
        path = driver.ROOT / "yavo-tests/fix" / (name + ".yv")
        receipt["fixture_inputs"][name] = driver.bind(bound, path)
        return path.read_bytes().decode("utf-8")

    active = {"phase": "bind-inputs"}
    try:
        for path in (Path(__file__), Path(support.__file__), Path(snapshot.__file__),
                     driver.ROOT / "tools/ci/selfhost_fix_snapshot_evidence.py",
                     snapshot.EXCERPT, driver.ROOT / "tools/ci/windows_support.py"):
            driver.bind(bound, path)
        if args.candidate:
            producers = [("candidate", args.candidate.resolve())]
        else:
            producers, receipt["bootstrap"] = driver.bootstrap_drivers(args.bootstrap_output, bound)
        receipt["producers"] = {label: driver.bind(bound, binary) for label, binary in producers}
        if args.coalesce_identical_producers:
            driver.bind(bound, producer_equivalence.__file__)
            producers = producer_equivalence.select(receipt, producers)
        if args.bootstrap_output:
            receipt["snapshot_fixture"] = driver.bind(bound, snapshot.FIXTURE)
            if os.name == "posix":
                receipt["threaded_snapshot_fixture"] = driver.bind(bound, snapshot.THREAD_FIXTURE)
        for label, binary in producers:
            if args.coalesce_identical_producers:
                producer_equivalence.validate(receipt)
            active = {"producer": label, "case": "guarded-source-replacement", "phase": "snapshot"}
            if args.bootstrap_output:
                with tempfile.TemporaryDirectory(prefix="yavo-fix-stamp-") as tmp:
                    snapshot.suite(binary, Path(tmp).resolve())
                evidence_root = args.output.resolve() / "snapshot-evidence" / label
                evidence_root.mkdir(parents=True, exist_ok=True)
                work = Path(tempfile.mkdtemp(prefix="attempt-", dir=evidence_root))
                receipt.setdefault("snapshot_evidence", {})[label] = snapshot.original_suite(binary, work, label)
                receipt.setdefault("checked_replacement", []).append(label)
                save()
            with tempfile.TemporaryDirectory(prefix="yavo-fix-") as temp:
                suite(binary, label, Path(temp).resolve(), receipt, save, fixture, active,
                      args.output.resolve() / "resource-evidence" / label)
        active = {"phase": "recheck-inputs"}
        require(all(driver.digest(path) == value for path, value in bound.items()), "bound inputs changed during acceptance")
        if args.coalesce_identical_producers:
            producer_equivalence.validate(receipt)
        if args.bootstrap_output:
            receipt["snapshot_verification"] = snapshot.replay_snapshot_evidence(receipt)
        receipt["status"] = "preliminary_passed" if args.candidate else "passed"
    except Exception as error:
        if os.name == "posix":
            active["harness_nofile_limits"] = resource.getrlimit(resource.RLIMIT_NOFILE)
        receipt.update(status="failed", error=repr(error), failure_context=active)
        raise
    finally:
        save()


if __name__ == "__main__":
    main()
