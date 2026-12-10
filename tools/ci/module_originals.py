"""Exact historical modules.rs assertions used by the module-link acceptance gate."""
import json
from pathlib import Path

import csv_support as support

ROOT = support.ROOT
FIXTURES = ROOT / "tools/ci/modules104"
MANIFEST_SHA256 = "b79c27157205c27c9184e37093970fd8e9c380b751fc5d8d603035bef1631bc5"


def require(ok, message):
    if not ok:
        raise ValueError("original modules: " + message)


def contract():
    path = FIXTURES / "manifest.json"
    require(support.digest(path) == MANIFEST_SHA256, "independent manifest identity")
    document = json.loads(path.read_bytes())
    require(document["schema"] == "yavo-modules-original-inputs/1"
            and document["source_commit"] == "82ed3252026e240abb584697727308b5bb95c954"
            and document["candidate_output_used"] is False
            and len(document["tests"]) == 17 and len(document["cases"]) == 27,
            "original test inventory")
    require(support.digest(FIXTURES / "original.txt") == document["original_sha256"], "original Rust test bytes")
    for name, value in document["inputs"].items():
        path = FIXTURES / name
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(FIXTURES.resolve())
                and value == {"bytes": path.stat().st_size, "sha256": support.digest(path)}, "original input " + name)
    require({p.relative_to(FIXTURES).as_posix() for p in (FIXTURES / "sources").rglob("*.yv")} == set(document["inputs"]),
            "complete original source inventory")
    return document


def inputs():
    manifest = contract()
    return [Path(__file__), FIXTURES / "manifest.json", FIXTURES / "original.txt",
            *[FIXTURES / name for name in manifest["inputs"]]]


def diagnostics(document, code):
    require(isinstance(document, dict) and isinstance(document.get("diagnostics"), list), "diagnostics object")
    errors = [item for item in document["diagnostics"] if item.get("severity") == "ERROR"]
    require(any(item.get("code") == code for item in errors), "original error " + code)
    return errors


def utf8_location(document, dependency, path):
    errors = diagnostics(document, "E0010")
    matches = [item for item in errors if item["code"] == "E0010" and "missing" in item.get("message", "")]
    require(matches, "missing symbol message")
    item, at = matches[0], dependency.index(b"missing")
    require(item["file"] == path.as_posix() and item["line"] == 3 and item["column"] == 12
            and item["primary"]["start"] == at and item["primary"]["end"] == at + len(b"missing")
            and item["fixes"] == [], "UTF-8 byte span and file-local coordinates")


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def allocation_locations(document, dependency, path):
    require(document["status"] == "may_alloc" and document["subject"] == "lib.make"
            and len(document["sources"]) == 2, "original allocation subject")
    files = [item for item in document["sources"] if item["relative_path"] == "lib.yv"]
    require(len(files) == 1 and files[0]["sha256"] == support.sha(dependency), "dependency source identity")
    locations = [item.get("location", {}) for item in objects(document["operations"])]
    matching = []
    for location in locations:
        if location.get("line") == 3 and location.get("file") == path.as_posix():
            a, b = location.get("start"), location.get("end")
            require(type(a) is int and type(b) is int and 0 <= a <= b <= len(dependency), "valid local byte range")
            dependency[a:b].decode("utf-8", errors="strict")
            matching.append(dependency[a:b])
    require(any(b'"text"' in part for part in matching), "allocation points at the original literal")


def exercise(work, report, stages, zig, runner, suffix):
    manifest = contract()
    # Keep the complete pre-mutation corpus inside the portable evidence. The
    # allocations-change project below must retain its path while being edited.
    names = ["manifest.json", "original.txt", *sorted(manifest["inputs"])]
    require(len(names) == 65, "63 original sources plus manifest and test text")
    for name in names:
        data = (FIXTURES / name).read_bytes()
        destination = work / "inputs" / name
        if not runner.replay:
            require(not destination.exists(), "fresh archived input " + name)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        require(runner.artifact("original-input/" + name, destination) == data,
                "archived original input bytes " + name)
    source_root = work / "original-modules"
    env = {"YAVO_HOME": str(zig.parents[2]), "YAVO_CC": "", "YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"}
    check_env = {"PATH": "", "YAVO_CC": ""}
    generated = {}
    for role, compiler in stages:
        for case in manifest["cases"]:
            label = "original-" + role + "-" + case["id"]
            # Only the dependency-change case mutates its input; each frontend gets
            # a separate real directory, preserving the same path across its two queries.
            directory = source_root / (role if case["kind"] == "allocations-change" else "shared") / case["id"]
            original = FIXTURES / case["directory"]
            sources = {p.relative_to(original).as_posix(): p.read_bytes() for p in original.rglob("*.yv")}
            for name, data in sources.items():
                destination = directory / name
                if not runner.replay and not destination.exists():
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(data)
            entry = directory / "main.yv"

            def command(step, argv, code=0, timeout=30, stderr=b"", environment=check_env):
                _, out, _ = runner.command(label + "-" + step, argv, work, environment,
                                           code=code, stdout=None, stderr=stderr, timeout=timeout)
                return json.loads(out)

            kind = case["kind"]
            if kind in ("reject", "diagnostic"):
                document = command("check", [compiler, "check", entry.as_posix(), "--json"], code=1)
                if kind == "reject":
                    diagnostics(document, case["code"])
                else:
                    utf8_location(document, sources["lib.yv"], directory / "lib.yv")
            elif kind == "run":
                if "diagnostics" in case:
                    document = command("check", [compiler, "check", entry.as_posix(), "--json"])
                    require(document["error_count"] == document["warning_count"] == 0
                            and len(document["sources"]) == case["diagnostics"]["sources"], "public module source inventory")
                for mode in ("debug", "release"):
                    build_label = label + "-" + mode
                    executable, emitted = work / (build_label + suffix), work / (build_label + ".c")
                    argv = [compiler, "build", entry.as_posix(), "-o", executable, "--emit-c", emitted]
                    if mode == "release":
                        argv.append("--release")
                    runner.command(build_label + "-build", argv, work, env, stdout=None, stderr=None, timeout=180)
                    runner.artifact(build_label + "-binary", executable)
                    data = runner.artifact(build_label + "-c", emitted)
                    if case["id"] in generated:
                        require(generated[case["id"]] == data, "two frontend/mode C bytes " + case["id"])
                    else:
                        generated[case["id"]] = data
                    runner.command(build_label + "-run", [executable], work, env,
                                   stdout=case["stdout"].encode("utf-8"), timeout=10)
            elif kind == "fix-unsupported":
                document = command("fix", [compiler, "fix", entry.as_posix(), "--json"], code=1)
                diagnostics(document, "U0001")
            elif kind == "allocations-ambiguous":
                runner.command(label + "-ambiguous", [compiler, "allocations", "foo.f", "--file", entry.as_posix(), "--json"],
                               work, check_env, code=2, stdout=None, stderr=None, timeout=30)
                for name, wanted in (("a/foo.f", "no_alloc"), ("b/foo.f", "may_alloc")):
                    document = command(name.replace("/", "-"), [compiler, "allocations", name, "--file", entry.as_posix(), "--json"])
                    require(document["subject"] == name and document["status"] == wanted, "full module path query")
            elif kind == "allocations-change":
                argv = [compiler, "allocations", "lib.make", "--file", entry.as_posix(), "--json"]
                before = command("allocation-before", argv)
                allocation_locations(before, sources["lib.yv"], directory / "lib.yv")
                replacement = sources["lib.yv"].replace(b'"text"', b'"more"')
                if not runner.replay:
                    (directory / "lib.yv").write_bytes(replacement)
                after = command("allocation-after", argv)
                require(before["project_sha256"] != after["project_sha256"]
                        and before["source_sha256"] == after["source_sha256"] == support.sha(sources["main.yv"]),
                        "dependency-only mutation changes project but preserves entry identity")
                dependency = [item for item in after["sources"] if item["relative_path"] == "lib.yv"]
                require(len(dependency) == 1 and dependency[0]["sha256"] == support.sha(replacement), "actual changed dependency")
                sources["lib.yv"] = replacement
            else:
                raise ValueError("unknown original module contract " + kind)
            for name, data in sources.items():
                require(runner.artifact(label + "/" + name, directory / name) == data, "original source preservation " + label)
    return {"original_tests": 14, "original_program_groups": 27,
            "frontends": len(stages), "native_runs": 6 * 2 * len(stages),
            "separately_covered_tests": manifest["separate_existing_contracts"]}
