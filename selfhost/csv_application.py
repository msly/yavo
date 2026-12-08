"""CSV bootstrap acceptance on frozen expectations or with a live Rust reference."""
from __future__ import annotations
import importlib.util
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
APP_SLUG = "csv-check"
APP_LABEL = "CSV"
MIN_MODULES = 4


def _module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _support():
    return _module("csv_support", ROOT / "tools/ci/csv_support.py")


def _frozen():
    return _module("frozen_data_application", ROOT / "selfhost/csv_frozen_application.py")


def inputs():
    support = _support()
    files = support.input_identities()
    for extra in (ROOT / "selfhost/csv_frozen_application.py", _frozen().STDERR_FREEZE):
        files[str(extra)] = support.digest(extra)
    return files


def verify_frozen(record, compiler, zig, directory, cc_flags, exe):
    return _frozen().verify(_support(), APP_SLUG, record, compiler, zig, directory, cc_flags, exe)


def live_builds(support, record, selfhost, stage0, zig, directory, environment, frontend_environment,
                cc_flags, exe, bound):
    generated = directory / "selfhost.c"
    emitted, _, err = support.execute([selfhost, "emit-c", support.APP / "main.yv", "-o", generated],
                                      directory / "selfhost-emit", ROOT, frontend_environment,
                                      {"PATH": "", "YAVO_ALLOC_CHECK": "1"}, 60)
    record["emit"] = emitted
    if emitted["exit_code"] != 0 or emitted["timed_out"] or not generated.is_file():
        raise ValueError("selfhost could not emit " + APP_LABEL + " application: " + err.decode("utf-8", "replace"))
    record["generated_c"] = support.identity(generated)
    bound[str(generated)] = support.digest(generated)
    binaries, stage0_generated = {}, {}
    for mode in ("debug", "release"):
        build_dir = directory / "builds" / mode
        build_dir.mkdir(parents=True)
        candidate = build_dir / ("selfhost-" + APP_SLUG + exe)
        reference = build_dir / ("stage0-" + APP_SLUG + exe)
        reference_c = build_dir / "stage0.c"
        built, _, _ = support.execute([zig, "cc", *cc_flags[mode], "-I", ROOT / "compiler/runtime",
                                       generated, "-o", candidate], build_dir / "selfhost-command",
                                      ROOT, environment, {"YAVO_ALLOC_CHECK": "1"}, 600)
        release = ["--release"] if mode == "release" else []
        rebuilt, _, _ = support.execute([stage0, "build", support.APP / "main.yv", *release,
                                         "-o", reference, "--emit-c", reference_c],
                                        build_dir / "stage0-command", ROOT, environment,
                                        {"YAVO_ALLOC_CHECK": "1", "YAVO_NO_CACHE": "1"}, 600)
        record["builds"][mode] = {"selfhost": built, "stage0": rebuilt}
        if any(command["exit_code"] != 0 or command["timed_out"] for command in (built, rebuilt)):
            raise ValueError(APP_LABEL + " application build failed in " + mode)
        for label, binary in (("selfhost", candidate), ("stage0", reference)):
            if not binary.is_file():
                raise ValueError(APP_LABEL + " build did not produce its executable")
            binaries[label + "-" + mode] = binary
            bound[str(binary)] = support.digest(binary)
        bound[str(reference_c)] = support.digest(reference_c)
        stage0_generated[mode] = reference_c
    record["stage0_generated_c"] = {mode: support.identity(path) for mode, path in stage0_generated.items()}
    return binaries, {"selfhost": generated, "stage0": stage0_generated["release"]}


def check(selfhost, stage0, zig, directory, environment, frontend_environment, cc_flags, exe):
    support = _support()
    record = {"application": str(support.APP), "passed": False, "builds": {}, "scenarios": [],
              "scope": "ordinary stage0/selfhost Debug+Release and supplementary Release exit-check artifacts"}
    directory = Path(directory).resolve()
    try:
        cases, bound, review = support.frozen_oracle()
        bound.update(inputs())
        directory.mkdir(parents=True, exist_ok=False)
        compilers = {"selfhost": selfhost}
        if stage0 is not None:
            compilers["stage0"] = stage0
        for path in (*compilers.values(), zig):
            bound[str(Path(path).resolve())] = support.digest(Path(path))
        record.update(oracle=review, compilers={k: support.identity(v) for k, v in compilers.items()},
                      toolchain=support.identity(zig))
        if len(list(support.APP.glob("*.yv"))) < MIN_MODULES:
            raise ValueError(APP_LABEL + " application must retain at least " + str(MIN_MODULES) + " source modules")
        frozen = _frozen() if stage0 is None else None
        if frozen is None:
            binaries, cleanup_sources = live_builds(support, record, selfhost, stage0, zig, directory, environment,
                                                   frontend_environment, cc_flags, exe, bound)
        else:
            stderr_sha = frozen.stderr_digests(APP_SLUG, cases)
            record["scope"] = "stage2 frozen scenarios, independent Release rebuild and checked exit cleanup"
            binaries, release_c = frozen.build(support, APP_SLUG, record, selfhost, zig, directory, environment,
                                                frontend_environment, cc_flags, exe, bound)
            cleanup_sources = {"selfhost": release_c}
        # Reuse byte-bound controls; production generated C and runtime stay unchanged.
        cleanup_driver = _module("csv_cleanup_controls", ROOT / "tools/ci/test_summary.py")
        record["cleanup"] = {}
        for label, source in cleanup_sources.items():
            place = directory / "cleanup" / label
            place.mkdir(parents=True)
            cleanup_record = {}
            binary, _, _ = cleanup_driver.cleanup_artifact(
                zig, source, place, environment, {"YAVO_ALLOC_CHECK": "1"}, cleanup_record, bound, 600)
            record["cleanup"][label] = cleanup_record["cleanup_validation"]
            binaries[label + "-cleanup-release"] = binary
        record["artifacts"] = {label: support.identity(path) for label, path in binaries.items()}
        passed = True
        for case in cases:
            if os.name not in case.get("platforms", [os.name]):
                record["scenarios"].append({"id": case["id"], "applicable": False,
                                            "reason": "fixture filename or stdin-error capability is host-specific"})
                continue
            row = {"id": case["id"], "applicable": True, "artifacts": {}}
            case_root = directory / "cases" / case["id"]
            absolute_root = case_root / "absolute inputs 資料"
            reference_signature, agrees = None, True
            for label, binary in binaries.items():
                place = case_root / label
                result, out, err = support.run_case(binary, case, place, environment,
                                                    {"PATH": "", "YAVO_ALLOC_CHECK": "1"},
                                                    absolute_root=absolute_root)
                signature = (result["command"]["exit_code"], out, err)
                if reference_signature is None:
                    reference_signature = signature
                agrees = agrees and signature == reference_signature
                row["artifacts"][label] = result
                passed = passed and result["passed"]
                if frozen is not None:
                    frozen.require(result["command"]["stderr"]["sha256"] == stderr_sha[case["id"]],
                                   case["id"] + " historical stderr")
                    result["fixture_tree"] = frozen.capture_fixture(support, case, place / "inputs", absolute_root,
                                                                  directory / "blobs")
                    if absolute_root.exists():
                        shutil.rmtree(absolute_root)
                # Preserve safe command/stream files; remove actual special filenames.
                shutil.rmtree(place / "inputs")
            if absolute_root.exists():
                shutil.rmtree(absolute_root)
            row["same_stdout_stderr_exit"] = agrees
            row["passed"] = agrees and all(value["passed"] for value in row["artifacts"].values())
            passed = passed and row["passed"]
            record["scenarios"].append(row)
        applicable = sum(row["applicable"] for row in record["scenarios"])
        changed = [path for path, wanted in bound.items()
                   if not Path(path).is_file() or support.digest(path) != wanted]
        record.update(applicable=applicable, ordinary_executions=applicable * (len(binaries) - len(cleanup_sources)),
                      cleanup_executions=applicable * len(cleanup_sources), executions=applicable * len(binaries),
                      inputs_unchanged=not changed, changed_inputs=changed,
                      bound_inputs=bound, passed=passed and applicable > 0 and not changed)
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        record["error"] = str(error)
    if directory.is_dir():
        support.save(directory / "result.json", record)
    return record
