#!/usr/bin/env python3
"""Source-free same-output cache qualification: two real applications and an invocation witness."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
import core_environment
import csv_check
import csv_support as support
import dep_support
import selfhost_digest
import selfhost_driver as driver

ROOT = driver.ROOT
EXE = driver.EXE
TRACE = re.compile(rb"^yavo: build cache (hit|miss) ([0-9a-f]{64})$", re.MULTILINE)
CACHE_ENV = ("YAVO_NO_CACHE", "YAVO_NO_PCH", "YAVO_CACHE_TRACE", "YAVO_CACHE_DIR",
             "YAVO_CC", "YAVO_CACHE_CONTEXT", "YAVO_DRIVER_PROBE_MODE")


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def clean_env():
    return {k: v for k, v in os.environ.items() if k not in CACHE_ENV}


def proxy_probe(compiler, zig, place, environment):
    """The existing native probe copies itself to -o and records each invocation.
    This witnesses driver launch decisions only, not native application correctness.
    """
    place.mkdir(parents=True)
    overrides = support.cache_environment(place, True)
    home = place / "probe-home"
    fake = home / "toolchains" / zig.parent.name / zig.name
    fake.parent.mkdir(parents=True)
    argv = [zig, "cc", "-std=c17", "-O2", ROOT / "selfhost/tests/driver49/native_probe.c", "-o", fake]
    if os.name == "nt":
        argv.append("-municode")
    built, _, err = support.execute(argv, place / "probe-build", place, environment, overrides, 240)
    require(driver.completed(built) and fake.is_file(), "backend witness build: " + repr(err))
    overrides.update(YAVO_HOME=str(home), YAVO_DRIVER_PROBE_MODE="run-signal")
    source = place / "main.yv"
    source.write_bytes(b'fn main() { println("memo") }\n')
    output = place / ("app" + EXE)
    invoked = place / "backend-argv.bin"
    cache = place / "caches/yavo"
    rows = []

    def command(name, classification, *, code=0, call=True, extra=None, c_name=None, target=None):
        invoked.unlink(missing_ok=True)
        c_name = c_name or (name + ".c")
        target = target or output.name
        previous = support.digest(place / c_name) if (place / c_name).is_file() else None
        stat_before = csv_check.output_identity(output) if output.is_file() else None
        record, out, err = support.execute(
            [compiler, "build", "main.yv", "-o", target, "--release", "--emit-c", c_name],
            place / name / "command", place, environment, {**overrides, **(extra or {})}, 60)
        traces = TRACE.findall(err)
        expected_trace = [] if classification is None else [classification.encode()]
        require(driver.completed(record, code) and not out
                and [x[0] for x in traces] == expected_trace, name + ": exit/trace " + repr(err))
        require(invoked.is_file() == call, name + ": wrong backend invocation")
        if previous is not None:
            require(support.digest(place / c_name) == previous, name + ": existing C changed")
        if classification == "hit":
            require(stat_before == csv_check.output_identity(output), name + ": hit replaced binary")
        if code == 0:
            require((place / target).is_file() and (place / c_name).is_file(), name + ": missing output")
            require(support.digest(place / target) == support.digest(fake), name + ": probe output changed")
        row = {"id": name, "command": record, "cache": classification, "backend_invoked": call,
               "key": traces[0][1].decode() if traces else None, "passed": True}
        if invoked.is_file():
            data = invoked.read_bytes()
            dest = place / name / "backend-argv.bin"
            dest.write_bytes(data)
            row["backend_arguments"] = support.identity(dest)
        rows.append(row)
        driver.save(place / "receipt.json", {"status": "running", "controls": rows})
        return row

    cold = command("cold", "miss")
    hit = command("hit", "hit", call=False)
    require(hit["key"] == cold["key"], "unchanged input changed key")
    command("existing_export", None, code=3, call=False, c_name="cold.c")
    command("source_alias", None, code=2, call=False, target="main.yv")
    # Binary stamp/bytes and marker hash are checked independently of input key.
    output.write_bytes(b"corrupt binary")
    command("corrupt_output", "miss")
    command("recovered_hit", "hit", call=False)
    for marker in cache.glob("selfhost-output-v1-*.memo"):
        marker.write_text("0" * 64, encoding="ascii")
    command("corrupt_record", "miss")
    command("record_recovered", "hit", call=False)
    output.unlink()
    command("missing_output", "miss")
    changed = command("context_change", "miss", extra={"YAVO_CACHE_CONTEXT": "changed"})
    require(changed["key"] != cold["key"], "context change reused input key")
    source.write_bytes(b'// comment\nfn main() { println("memo") }\n')
    edited = command("source_edit", "miss")
    require(edited["key"] != cold["key"], "source edit reused key")
    command("edited_hit", "hit", call=False)
    command("disabled", None, extra={"YAVO_NO_CACHE": "1"})
    command("disabled_did_not_publish", "miss")
    command("new_output", "miss", target="other" + EXE)
    # Replacing the pinned backend with a new file identity invalidates even
    # when its bytes are identical. No application code is executed here.
    replacement = fake.with_name("replacement" + EXE)
    shutil.copyfile(fake, replacement)
    replacement.chmod(0o700)
    os.replace(replacement, fake)
    command("backend_replaced", "miss")
    require(not any((place / "caches/temporary").iterdir()), "temporary residue")
    driver.save(place / "receipt.json", {"status": "passed", "controls": rows})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choices = parser.add_mutually_exclusive_group(required=True)
    choices.add_argument("--candidate", type=Path)
    choices.add_argument("--bootstrap-output", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "compiler/target/ci/cache100")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"schema": "yavo-selfhost-cache/1", "status": "running",
              "formal": args.bootstrap_output is not None, "applications": [], "controls": []}
    bound = {}
    environment = clean_env()
    try:
        if args.bootstrap_output:
            report["source_free_before"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
            stages, zig, report["bootstrap"] = selfhost_digest.complete_producer(args.bootstrap_output, bound, frozen=True)
        else:
            stages = [("candidate", args.candidate.resolve())]
            zig = driver.installed_zig(driver.lock_version())
        for path in (Path(__file__), ROOT / "tools/ci/csv_check.py", ROOT / "tools/ci/csv_support.py",
                     ROOT / "tools/ci/dep_support.py", ROOT / "selfhost/tests/driver49/native_probe.c"):
            driver.bind(bound, path)
        report["compilers"] = [{"role": name, **driver.bind(bound, path)} for name, path in stages]
        report["zig"] = driver.bind(bound, zig)
        environment["YAVO_HOME"] = str(zig.parent.parent.parent)
        for name, compiler in stages:
            prefix = output / name
            prefix.mkdir()
            for module, slug in ((csv_check, "csv"), (dep_support.create_native(), "dep")):
                contents = {module_name: (module.APP / module_name).read_bytes() for module_name in module.MODULES}
                for module_name in module.MODULES:
                    driver.bind(bound, module.APP / module_name)
                for mode in ("debug", "release"):
                    place = prefix / (slug + "-" + mode[0])
                    measurement = module.build_timings(compiler, place, mode, contents, environment, bound, 600,
                                                       same_output_memo=True)
                    report["applications"].append({"stage": name, "application": module.APP_SLUG, **measurement})
                    driver.save(output / "receipt.json", report)
            controls = proxy_probe(compiler, zig, prefix / "probe", environment)
            report["controls"].append({"stage": name, "cases": controls})
            driver.save(output / "receipt.json", report)
        require(all(driver.digest(path) == wanted for path, wanted in bound.items()), "bound inputs changed")
        report["builds"] = sum(len(row["measurements"]) for row in report["applications"])
        report["control_count"] = sum(len(row["cases"]) for row in report["controls"])
        require(report["builds"] == 12 * len(stages) and report["control_count"] == 16 * len(stages),
                "incomplete cache matrix")
        if args.bootstrap_output:
            report["source_free_after"] = core_environment.inspect(ROOT, os.environ, require_source_free=True)
        report["status"] = "passed" if report["formal"] else "preliminary_passed"
    except Exception as error:
        report.update(status="failed", error=type(error).__name__ + ": " + str(error))
    finally:
        # Keep output memos, products and command logs, not private Zig caches.
        for name in ("zig-global", "zig-local"):
            for path in sorted(output.glob("*/*/caches/" + name)):
                shutil.rmtree(path, ignore_errors=False)
        driver.save(output / "receipt.json", report)
    print(json.dumps({k: report.get(k) for k in ("status", "builds", "control_count", "error")}))
    return int(report["status"] not in ("passed", "preliminary_passed"))


if __name__ == "__main__":
    sys.exit(main())
