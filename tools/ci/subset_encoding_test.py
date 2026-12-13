#!/usr/bin/env python3
"""Exercise subset receipt/diagnostic I/O with a simulated Windows ANSI default.

The small receipts contain UTF-8 0x8f, undefined in cp1252. Actual checker/analyzer
subprocesses write UTF-8 bytes; only their implicit parent-side text encoding is
changed. No compiler build or retained Full receipt is needed.
"""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


core = load("subset_core_encoding_control", "tools/ci/subset_core.py")
sweep = load("subset_sweep_encoding_control", "selfhost/subset_sweep.py")
calibrate = load("subset_calibrate_encoding_control", "selfhost/calibrate_subset.py")


@contextlib.contextmanager
def ansi_default():
    """Force ANSI defaults even when the outer interpreter uses PYTHONUTF8=1.

    Patching these default-selection boundaries intentionally bypasses UTF-8 mode;
    explicit UTF-8 and byte I/O retain their production behavior.
    """
    read_text, write_text = Path.read_text, Path.write_text

    def ansi_read(path, encoding=None, errors=None, **kwargs):
        return read_text(path, encoding="cp1252" if encoding is None else encoding,
                         errors=errors, **kwargs)

    def ansi_write(path, data, encoding=None, errors=None, **kwargs):
        return write_text(path, data, encoding="cp1252" if encoding is None else encoding,
                          errors=errors, **kwargs)

    with patch.object(Path, "read_text", ansi_read), patch.object(Path, "write_text", ansi_write), \
            patch.object(subprocess, "_text_encoding", return_value="cp1252"):
        yield


def utf8_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, ensure_ascii=False) + "\n").encode("utf-8"))


class BackendGapDiagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(sys, "path", [str(ROOT / "selfhost"), *sys.path]):
            cls.gaps = load("reference_gap_control", "selfhost/reference_backend_gaps.py")

    def simulate(self, platform, build_seconds, *, stop=None, exit_code=0, forced_timeout=False, bad_stdout=False):
        case = self.gaps.validate_manifest(self.gaps.TESTS / "reference-backend-gaps.json")[0]
        calls, result = [], {}
        budget = 300 if platform == "win32" else 120

        def fake(argv, directory, environment, timeout):
            name = directory.name
            calls.append((name, timeout))
            if name == "selfhost-emit":
                argv[-1].write_bytes(b"C placeholder")
            build = name.endswith("-build")
            self.assertEqual(timeout, budget if build else 30)
            elapsed = build_seconds if build else 0.01
            timed_out = build and (forced_timeout or elapsed > timeout)
            code = (124 if elapsed > timeout else exit_code) if build else 0
            if build:
                # Even an existing artifact must not mask failure or timeout.
                argv[argv.index("-o") + 1].write_bytes(b"exe placeholder")
            out = b""
            if name.endswith("-run"):
                out = b"unexpected" if bad_stdout else case["stdout"].encode()
            return {"record": {"exit_code": code, "timed_out": timed_out, "elapsed_seconds": elapsed},
                    "stderr": b"", "stdout": out}

        with tempfile.TemporaryDirectory() as folder, patch.object(sys, "platform", platform), \
                patch.object(self.gaps.bootstrap, "run", side_effect=fake), \
                patch.dict(core.os.environ, {"GITHUB_ACTIONS": "false"}):
            outcome = self.assertRaisesRegex(ValueError, stop) if stop else contextlib.nullcontext()
            with outcome:
                self.gaps.check_case(case, 1, None, Path("stage2"), Path(folder), {"YAVO_ALLOC_CHECK": "1"}, result)
        self.assertEqual(result["selfhost_build_timeout_seconds"], budget)
        self.assertEqual([step for step, _ in calls].count("selfhost-debug-build"), 1)
        if not stop:
            self.assertEqual([step for step, _ in calls],
                             ["selfhost-check", "selfhost-emit", "selfhost-debug-build", "selfhost-debug-run",
                              "selfhost-release-build", "selfhost-release-run"])
            self.assertTrue(all(result["selfhost_runs"][mode]["passed"] for mode in ("debug", "release")))
        else:
            self.assertNotIn("selfhost-release-build", result["commands"])
        return result

    def test_windows_only_build_deadline_and_boundaries(self):
        for platform in ("linux", "darwin", "win32"):
            with self.subTest(platform=platform):
                self.simulate(platform, 119.999)
                limit = 300 if platform == "win32" else 120
                rejected = self.simulate(platform, limit + 0.001, stop="debug build failed")
                self.assertEqual(rejected["build_failure"]["reason"], "timed-out")
        for elapsed in (120.110, 299.999):
            self.simulate("win32", elapsed)

    def test_longer_budget_does_not_convert_failures_to_success(self):
        for code, timed_out, reason in ((4, False, "nonzero-exit"), (124, False, "nonzero-exit"),
                                        (124, True, "timed-out"), (0, True, "timed-out")):
            with self.subTest(code=code, timed_out=timed_out):
                result = self.simulate("win32", 120.110, exit_code=code, forced_timeout=timed_out,
                                       stop="debug build failed")
                self.assertEqual(result["build_failure"]["reason"], reason)
        self.simulate("win32", 150, bad_stdout=True, stop="debug execution did not match")

    def test_historical_reference_deadline_remains_120_even_on_windows(self):
        case = self.gaps.validate_manifest(self.gaps.TESTS / "reference-backend-gaps.json")[0]
        seen = []

        def execute(name, argv, timeout=30):
            seen.append((name, timeout))
            if name == "stage0-emit":
                argv[-1].write_bytes(b"C placeholder")
            if name == "stage0-build":
                raise RuntimeError("stop before historical build")
            return {"record": {"exit_code": 0, "timed_out": False}}

        with tempfile.TemporaryDirectory() as folder, patch.object(sys, "platform", "win32"), \
                self.assertRaisesRegex(RuntimeError, "stop before historical build"):
            self.gaps.check_reference(Path("stage0"), Path("source"), Path(folder), case, execute, {})
        self.assertEqual(seen, [("stage0-check", 30), ("stage0-emit", 30), ("stage0-build", 120)])

    def test_timeout_flag_not_exit_124_controls_classification(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "stale.exe"
            binary.write_bytes(b"does not qualify a failed command")
            for timed_out, expected in ((False, "nonzero-exit"), (True, "timed-out")):
                built = {"record": {"exit_code": 124, "timed_out": timed_out, "elapsed_seconds": 120.2},
                         "stderr": b""}
                with patch.dict(core.os.environ, {"GITHUB_ACTIONS": "false"}), \
                        contextlib.redirect_stdout(io.StringIO()) as log:
                    info = self.gaps.build_failure(built, 1, "debug", Path("a\U0001f680"), binary)
                self.assertEqual(log.getvalue(), "")
                self.assertEqual(info["reason"], expected)
                self.assertTrue(info["output_file"])
                self.assertEqual(info["source_utf16"], 3)

    def test_launch_error_retains_127_but_never_prints_private_stderr(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(core.os.environ, {"GITHUB_ACTIONS": "true"}), \
                patch.object(subprocess, "Popen", side_effect=OSError("private\n::error::forged")), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            binary = Path(folder) / "private-output.exe"
            built = self.gaps.bootstrap.run(["fake"], Path(folder) / "command", {})
            info = self.gaps.build_failure(built, 1, "debug", Path("private-source"), binary)
            self.assertEqual((info["exit_code"], info["reason"], info["timed_out"]), (127, "nonzero-exit", False))
            self.assertEqual(info["stderr_bytes"], len(built["stderr"]))
            self.assertIn(b"private", built["stderr"])
            self.assertEqual(len(log.getvalue().splitlines()), 1)
            self.assertNotIn("private", log.getvalue())
            self.assertNotIn("forged", log.getvalue())

    def test_driver_markers_are_labels_not_raw_diagnostics(self):
        built = {"record": {"exit_code": 4, "timed_out": False, "elapsed_seconds": 2.5},
                 "stderr": b"C toolchain failed (status 1)\ncannot remove temporary directory: private"}
        with contextlib.redirect_stdout(io.StringIO()) as log:
            info = self.gaps.build_failure(built, 2, "release", Path("a"), Path("b"))
        self.assertEqual(info["driver_markers"], "backend-status,cleanup")
        self.assertNotIn("private", log.getvalue())

    def test_zero_exit_without_file_fails_only_first_debug_and_preserves_report(self):
        # Exercise the actual report and both frozen inputs, without building or running a program.
        def fake(argv, directory, env, timeout):
            name = directory.name
            if name == "selfhost-emit":
                argv[-1].write_bytes(b"C placeholder")
            if name.endswith("-build"):
                self.assertEqual(timeout, 300 if sys.platform == "win32" else 120)
                if directory.parent.name != "case-01":
                    argv[argv.index("-o") + 1].write_bytes(b"exe placeholder")
            out = b"2 3 4\n" if name.endswith("-run") else b""
            return {"record": {"exit_code": 0, "timed_out": False, "elapsed_seconds": 0.25},
                    "stderr": b"", "stdout": out}

        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "reference-backend-gaps.json"
            args = ["gaps", "--selfhost-only", "--selfhost", __file__, "--json", str(output)]
            with patch.object(sys, "argv", args), patch.object(self.gaps.bootstrap, "run", side_effect=fake), \
                    patch.dict(core.os.environ, {"GITHUB_ACTIONS": "true"}), \
                    contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(self.gaps.main(), 1)
            report = json.loads(output.read_bytes())
            self.assertEqual(report["inputs"]["build_timeout_policy"],
                             self.gaps.identity(ROOT / "tools/ci/csv_support.py"))
            self.assertTrue(report["inputs_unchanged"])
            self.assertEqual(report["summary"], {"total": 2, "passed": 1, "failed": 1, "selfhost_runs": 2})
            self.assertEqual(report["failures"], ["dyncaps80_reference_optional_cap_collision: selfhost debug build failed"])
            first, second = report["cases"]
            self.assertEqual(first["build_failure"]["reason"], "output-not-file")
            self.assertFalse(first["build_failure"]["output_file"])
            self.assertNotIn("selfhost-release-build", first["commands"])
            self.assertNotIn("build_failure", second)
            self.assertEqual(set(second["selfhost_runs"]), {"debug", "release"})
            self.assertEqual(log.getvalue().count("::error title=Yavo backend gap::"), 1)
            self.assertIn("stage=selfhost-debug-build reason=output-not-file", log.getvalue())


class SubsetEncodingTests(unittest.TestCase):
    def test_frozen_sweep_annotation_preserves_exit_and_stops_after_failure(self):
        for codes, expected in (([17], "frozen-corpus"), ([0, 23], "backend-gaps"), ([0, 0], None)):
            with self.subTest(codes=codes), patch.dict(core.os.environ, {"GITHUB_ACTIONS": "true"}), \
                    patch.object(sys, "argv", ["subset_core", "--bootstrap-output", "private-input"]), \
                    patch.object(core, "prepare", return_value=({}, Path("private-compiler"), True)), \
                    patch.object(core.subprocess, "call", side_effect=codes) as call, \
                    contextlib.redirect_stdout(io.StringIO()) as log:
                self.assertEqual(core.main(), codes[-1])
                self.assertEqual(call.call_count, len(codes))
                message = f"::error title=Yavo Core sweep::stage={expected} exit={codes[-1]}\n" if expected else ""
                self.assertEqual(log.getvalue(), message)

    def test_precondition_annotation_is_bounded_and_never_calls_children(self):
        for github in ("true", "false"):
            with self.subTest(github=github), patch.dict(core.os.environ, {"GITHUB_ACTIONS": github}), \
                    patch.object(sys, "argv", ["subset_core", "--bootstrap-output", "private-input"]), \
                    patch.object(core, "prepare", side_effect=ValueError("private-path\n::error::forged")), \
                    patch.object(core.subprocess, "call") as call, contextlib.redirect_stdout(io.StringIO()) as log:
                with self.assertRaises(ValueError):
                    core.main()
                call.assert_not_called()
                expected = "::error title=Yavo Core sweep::stage=precondition exit=1\n" if github == "true" else ""
                self.assertEqual(log.getvalue(), expected)

    def test_child_launch_failure_is_not_a_success(self):
        with patch.dict(core.os.environ, {"GITHUB_ACTIONS": "true"}), \
                patch.object(core.subprocess, "call", side_effect=OSError("private child path")), \
                contextlib.redirect_stdout(io.StringIO()) as log:
            with self.assertRaises(OSError):
                core.sweep("backend-gaps", ["private"])
            self.assertEqual(log.getvalue(), "::error title=Yavo Core sweep::stage=backend-gaps exit=1\n")

    def test_core_reads_utf8_receipt_and_preserves_unicode_argv(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "回执 with space"
            work = output / "目录 with space" / "叶.dep"
            stage0 = output / "参考 编译器" / "叶-stage0"
            receipt = output / "receipt.json"
            utf8_json(receipt, {
                "status": "passed", "work": str(work),
                "inputs": {"stage0": {"path": str(stage0)}},
                "checks": [{"kind": "编码诊断", "status": "通过：叶"}],
            })
            with ansi_default(), patch.object(sys, "argv", ["subset_core", "--bootstrap-output", str(output)]), \
                    patch.object(core.subprocess, "call", return_value=0) as call:
                # Deliberate default decoding proves ansi_default overrides UTF-8 mode.
                with self.assertRaises(UnicodeDecodeError):
                    receipt.read_text()
                self.assertEqual(core.main(), 0)
            self.assertEqual(call.call_count, 3)
            first, second, third = [item.args[0] for item in call.call_args_list]
            suffix = ".exe" if sys.platform == "win32" else ""
            compiler = str(work / "stages/stage2" / ("yavo-selfhost" + suffix))
            self.assertEqual(first[first.index("--stage0") + 1], str(stage0))
            self.assertEqual(second[second.index("--analyzer") + 1], str(stage0))
            self.assertEqual(third[1], str(ROOT / "selfhost/reference_backend_gaps.py"))
            self.assertEqual(third[third.index("--stage0") + 1], str(stage0))
            self.assertEqual(third[third.index("--json") + 1], str(output / "reference-backend-gaps.json"))
            for argv in (first, second, third):
                self.assertEqual(argv[argv.index("--selfhost") + 1], compiler)

    def test_frozen_receipt_selects_only_fixture_checks(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            stage2 = output / "stages/stage2" / ("yavo-selfhost.exe" if sys.platform == "win32" else "yavo-selfhost")
            stage2.parent.mkdir(parents=True)
            stage2.write_bytes(b"stage2 identity")
            receipt = {"status": "passed", "work": str(output), "validation_tier": "core",
                       "reference_mode": "frozen-fixtures", "inputs": {},
                       "stages": {"stage2_sha256": core.producer.digest(stage2)}}
            utf8_json(output / "receipt.json", receipt)
            with patch.object(sys, "argv", ["subset_core", "--bootstrap-output", str(output)]), \
                    patch.object(core.subprocess, "call", return_value=0) as call:
                self.assertEqual(core.main(), 0)
                cmds = [c.args[0] for c in call.call_args_list]
                self.assertEqual([Path(c[1]).name for c in cmds], ["frozen_core.py", "reference_backend_gaps.py"])
                self.assertIn("--selfhost-only", cmds[-1])
                self.assertTrue(all("--stage0" not in c and "--analyzer" not in c for c in cmds))
                stage2.write_bytes(b"swapped")
                with self.assertRaisesRegex(ValueError, "actual stage2"):
                    core.main()
            for bad in ({**receipt, "inputs": {"stage0": {}}}, {**receipt, "validation_tier": "full"},
                        {**receipt, "reference_mode": "live-stage0"}, {**receipt, "reference_mode": "other"}):
                with self.assertRaises(ValueError):
                    core.producer.reference_mode(bad)

    def test_frozen_corpus_detects_loss_of_acceptance_and_wrong_rejections(self):
        with patch.object(sys, "path", [str(ROOT / "selfhost"), *sys.path]):
            frozen = load("frozen_core_controls", "selfhost/frozen_core.py")
        for code, diagnostic, expected, matches in (
                (0, None, True, True), (1, "E0010", False, True),
                (0, None, False, False), (1, "U0001", True, False),
                (1, None, False, False), (2, "E0010", False, False),
                (None, None, False, False), (-9, None, False, False)):
            with self.subTest(exit=code, diagnostic=diagnostic, expected=expected):
                self.assertEqual(frozen.matches({"exit": code, "code": diagnostic}, expected), matches)
        with tempfile.TemporaryDirectory() as tmp:
            changed = Path(tmp) / "originals.json"
            changed.write_text('{"files":[]}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                frozen.check_originals(Path("no-compiler-needed"), changed)

    def test_actual_subprocess_utf8_diagnostics_and_json_survive_ansi_default(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory) / "目录 with space"
            work.mkdir()
            source = work / "叶.yv"
            source.write_bytes(b"fn main() {}\n")
            diagnostic = "叶.yv:1:1: U0001: 组合载荷尚未实现\n"
            model = {"schema": "yavo-subset-features/1", "stage0_accepted": True,
                     "ast_complete": True, "semantic_complete": False,
                     "blockers": {"组合载荷": [{"file": "目录/叶.yv", "detail": "拥有字段"}]},
                     "unknown": ["来源待追踪"]}
            # Python executes these files as scripts, so the production argv shape
            # works without a compiler, executable bit, shebang or platform wrapper.
            (work / "check").write_bytes(("import os, sys\nos.write(2, " +
                repr(diagnostic.encode("utf-8")) + ")\nsys.exit(1)\n").encode("ascii"))
            (work / "subset-features").write_bytes(("import os\nos.write(1, " +
                repr(json.dumps(model, ensure_ascii=False).encode("utf-8")) + ")\n").encode("ascii"))
            with ansi_default():
                control = subprocess.run([sys.executable, "check", source.name], cwd=work,
                                         capture_output=True, text=True, errors="replace", timeout=10)
                self.assertNotEqual(control.stderr, diagnostic, "ANSI simulation must detect implicit decoding")
                checked = sweep.check(Path(sys.executable), source, timeout=10)
                analyzed = sweep.analyze(Path(sys.executable), source, timeout=10)
            self.assertEqual(checked["exit"], 1)
            self.assertEqual(checked["code"], "U0001")
            self.assertEqual(checked["first"], diagnostic.rstrip("\n"))
            self.assertEqual(analyzed, model)

    def test_batch58_rhs_calibration_accepts_only_the_frozen_occurrences(self):
        manifest = json.loads((ROOT / "selfhost/tests/cases.json").read_bytes())
        case = next(c for c in manifest["cases"] if c["id"] == "rhs93_run_slice_value")
        source = ROOT / "selfhost/tests" / case["file"]
        first = {"file": source.name, "detail": "Vec[int]", "line": 3, "column": 23, "start": 64, "end": 76}
        second = {**first, "line": 4, "column": 30, "start": 106, "end": 118}
        expected = {"sequence_slices": [first, second]}
        model = {"ast_complete": True, "blockers": expected}

        def matches(case=case, path=source, profile="batch58", actual=0, model=model):
            return calibrate.calibration_matches(case, path, profile, {"exit": actual}, model)

        self.assertTrue(matches())
        self.assertFalse(matches(case={**case, "batch": "generics58"}))
        self.assertFalse(matches(case={**case, "batch": "slices65"}))
        self.assertFalse(matches(case={**case, "id": "different"}))
        self.assertFalse(matches(case={**case, "source_sha256": "0" * 64}))
        self.assertFalse(matches(profile="batch57"))
        for exit_code in (1, None):
            self.assertFalse(matches(actual=exit_code))
        self.assertFalse(matches(model={"ast_complete": False, "blockers": expected}))
        self.assertFalse(matches(model={"unknown": ["analyzer_timeout"]}))
        wrong_blockers = [{}, {**expected, "extra_methods": []}, {"sequence_slices": [first]},
                          {"sequence_slices": [first, second, second]}]
        for key, value in (("file", "other.yv"), ("detail", "Vec[str]"), ("line", 5),
                           ("column", 29), ("start", 105), ("end", 119)):
            wrong_blockers.append({"sequence_slices": [first, {**second, key: value}]})
        for wrong in wrong_blockers:
            with self.subTest(blockers=wrong):
                self.assertFalse(matches(model={**model, "blockers": wrong}))
        with tempfile.TemporaryDirectory() as tmp:
            changed = Path(tmp) / source.name
            changed.write_bytes(source.read_bytes() + b"\n")
            self.assertFalse(matches(path=changed))
        ordinary = next(c for c in manifest["cases"] if c["id"] == "rhs93_run_copy_before_index")
        self.assertFalse(matches(case=ordinary, path=ROOT / "selfhost/tests" / ordinary["file"]))

    def test_calibration_reads_and_saves_unicode_under_ansi_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "校准 with space"
            tests = root / "selfhost/tests"
            manifest = tests / "cases.json"
            relative = "run/叶.yv"
            utf8_json(manifest, {"cases": [{"id": "unicode_case", "kind": "run", "file": relative}]})
            (tests / "run").mkdir()
            source = tests / relative
            source.write_bytes(b"fn main() {}\n")
            compiler, analyzer = root / "候选 编译器", root / "参考 编译器"
            compiler.write_bytes(b"candidate identity")
            analyzer.write_bytes(b"analyzer identity")
            output = root / "输出" / "校准.json"
            checked = {"exit": 0, "first": "", "code": None, "seconds": 0}
            modeled = {"ast_complete": True, "blockers": {}, "unknown": ["来源仍待追踪"]}
            argv = ["calibrate_subset", "--analyzer", str(analyzer), "--selfhost", str(compiler),
                    "--json", str(output)]
            with ansi_default(), patch.object(calibrate, "ROOT", root), patch.object(sys, "argv", argv), \
                    patch.object(calibrate.sweep, "check", return_value=checked) as check, \
                    patch.object(calibrate.sweep, "analyze", return_value=modeled), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(calibrate.main(), 0)
            check.assert_called_once_with(compiler.resolve(), source)
            saved = json.loads(output.read_bytes().decode("utf-8"))
            self.assertTrue(saved["passed"])
            self.assertEqual(saved["summary"], {"passed": 1, "failed": 0, "skipped": 0})
            self.assertEqual(saved["rows"][0]["file"], relative)
            self.assertEqual(saved["rows"][0]["unknown"], modeled["unknown"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
