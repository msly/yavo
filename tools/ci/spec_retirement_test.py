#!/usr/bin/env python3
"""Original conformance oracle controls plus forged-receipt negative controls."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import spec_retirement as gate
import spec_retirement_receipt as reader


class OriginalContractTests(unittest.TestCase):
    def test_all_original_inputs_and_partition_are_frozen(self):
        manifest, baseline, superseded, bound = gate.frozen_inputs()
        self.assertEqual((len(manifest), len(baseline), len(superseded)), (129, 124, 2))
        self.assertEqual(len(gate.read_json(gate.FREEZE.read_bytes())["inputs"]), 140)
        self.assertEqual({r["id"] for r in manifest} - baseline - set(superseded), {"T-GR9", "T-P3", "T-R2"})
        for relative in ("tools/ci/filesystem_retirement.py", "tools/ci/spec_retirement_receipt.py",
                         "tools/ci/csv_support.py", "tools/ci/windows_support.py", "tools/ci/core_environment.py",
                         "tools/ci/full_fixture_receipt.py", "tools/ci/test_summary_receipt.py", "tools/seed/seed.py",
                         "selfhost/bootstrap.py", "tools/ci/spec104/lexical.py"):
            self.assertIn(str(gate.ROOT / relative), bound)

    def test_original_timeout_metadata(self):
        self.assertEqual(gate.runtime_limit({}), 10)
        for value in (3000, "3000"):
            self.assertEqual(gate.runtime_limit({"timeout_ms": value}), 3)
        for value in (0, "0", -1, 1.5, "bad", None, True):
            with self.subTest(value=value), self.assertRaises(gate.Outcome):
                gate.runtime_limit({"timeout_ms": value})

    def test_native_backend_budget_is_host_specific_and_preserves_larger_limits(self):
        for platform in ("linux", "darwin", "win32"):
            for seconds in (120, 180, 300, 600):
                with self.subTest(platform=platform, seconds=seconds):
                    expected = max(300, seconds) if platform == "win32" else seconds
                    self.assertEqual(gate.support.backend_build_timeout(platform, seconds), expected)
        for platform, seconds in (("unknown", 120), ("win32", 0), ("win32", -1),
                                  ("win32", True), ("win32", 120.0), ("win32", "120")):
            with self.subTest(platform=platform, seconds=seconds), self.assertRaises(ValueError):
                gate.support.backend_build_timeout(platform, seconds)

    def test_windows_build_and_program_deadlines_are_scheduled_independently(self):
        class StopBeforeExecution(Exception):
            pass
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for fault in (False, True):
                session = gate.Session(root, {}, platform="win32")
                entry = {"id": "budget", "file": "unused.yv", "kind": "run", "timeout_ms": 3000}
                if fault:
                    entry.update(fault_scope="after-main-entry", fault_alloc_at=1)
                calls = []
                def schedule(label, argv, **options):
                    calls.append((label, options["timeout"]))
                    if label.endswith("-run"):
                        raise StopBeforeExecution
                    # Scheduling fixtures only; never produce native acceptance evidence.
                    if label.endswith("-emit"):
                        Path(argv[-1]).write_bytes(b"scheduling fixture C")
                    else:
                        Path(argv[argv.index("-o") + 1]).write_bytes(b"scheduling fixture binary")
                        if "--emit-c" in argv:
                            Path(argv[argv.index("--emit-c") + 1]).write_bytes(b"scheduling fixture C")
                    return {"exit_code": 0}, b"", b""
                with mock.patch.object(session, "command", side_effect=schedule), self.assertRaises(StopBeforeExecution):
                    gate.run_native(session, Path("compiler"), Path("zig"), "stage1", entry)
                expected = [("stage1-budget-debug-build", 300), ("stage1-budget-debug-run", 3)]
                if fault:
                    expected.insert(0, ("stage1-budget-debug-emit", 120))
                self.assertEqual(calls, expected)

    def test_verify_outer_budget_leaves_original_cli_deadlines_unspecified(self):
        class StopBeforeExecution(Exception):
            pass
        with tempfile.TemporaryDirectory() as tmp:
            for platform, override, expected in (("win32", None, 300), ("linux", None, 120),
                                                 ("darwin", None, 120), ("linux", 600, 600)):
                session = gate.Session(Path(tmp).resolve(), {}, platform=platform)
                options = {} if override is None else {"timeout": override}
                with mock.patch.object(session, "command", side_effect=StopBeforeExecution) as command:
                    with self.assertRaises(StopBeforeExecution):
                        gate.verification(session, Path("compiler"), Path("zig"), Path("original.yv"), "budget", **options)
                    self.assertEqual(command.call_args.kwargs["timeout"], expected)
                    argv = command.call_args.args[1]
                    self.assertNotIn("--timeout-ms", argv)
                    self.assertNotIn("--build-timeout-ms", argv)

    def test_original_modes_raw_arguments_and_fault_metadata(self):
        self.assertEqual(gate.build_modes({}), ["debug"])
        self.assertEqual(gate.build_modes({"modes": ["debug", "release"]}), ["debug", "release"])
        for value in ([], [17], ["turbo"], ["debug", "debug"], None, "debug"):
            with self.subTest(value=value), self.assertRaises(gate.Outcome):
                gate.build_modes({"modes": value})
        for value in ("ff0", "zz", "00", "aabb00cc", "中文", "66 ff"):
            with self.subTest(value=value), self.assertRaises(gate.Outcome):
                gate.raw_args({"args_hex": [value]})
        if os.name == "posix":
            self.assertEqual(gate.raw_args({"args_hex": ["66ff", ""]}), [b"f\xff", b""])
        invalid = ({"fault_alloc_at": 1}, {"fault_scope": "after-main-entry"},
                   {"fault_scope": "startup", "fault_alloc_at": 1},
                   {"fault_scope": "after-main-entry", "fault_alloc_at": 0},
                   {"fault_scope": "after-main-entry", "fault_alloc_at": -1},
                   {"fault_scope": "after-main-entry", "fault_alloc_at": True})
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(gate.Outcome):
                gate.fault_allocation(value)

    def test_original_allowed_outcome_controls(self):
        entry = {"kind": "run-allowed", "allowed_outcomes": ["stdout:intact", "panic:P-COMPARATOR"]}
        panic = b"yavo panic [P-COMPARATOR] at test.yv:1:1: invalid comparison\n"
        rows = ((0, b"intact\n", b"", True), (0, b"intact\r\n", b"", True),
                (101, b"", panic, True), (0, b"intact", b"", False),
                (0, b"intact\nextra\n", b"", False), (17, b"intact\n", b"", False),
                (None, b"intact\n", b"", False), (0, b"intact\n", b"runtime error: signed integer overflow\n", False),
                (101, b"", panic + b"AddressSanitizer: heap-use-after-free\n", False),
                (101, b"", b"yavo panic [P-PANIC] at x:1:1: bad\n", False), (0, b"\xff", b"", False))
        for code, out, err, passed in rows:
            with self.subTest(code=code, out=out, err=err):
                if passed:
                    gate.judge_runtime(entry, code, out, err)
                else:
                    with self.assertRaises(gate.Outcome):
                        gate.judge_runtime(entry, code, out, err)
        for allowed in ([], ["stdout:intact", "arbitrary-success"], [1]):
            with self.assertRaises(gate.Outcome):
                gate.judge_runtime({"kind": "run-allowed", "allowed_outcomes": allowed}, 0, b"intact\n", b"")

    def test_original_panic_before_output_and_sanitizer_exclusion(self):
        entry = {"kind": "run-panic", "expect_panic": "P-CONVERT", "expect_stderr_contains": "before"}
        panic = b"yavo panic [P-CONVERT] at x:1:1: bad\n"
        gate.judge_runtime(entry, 101, b"", b"before\n" + panic)
        for err in (panic, b"before\n" + panic + b"runtime error: overflow\n"):
            with self.assertRaises(gate.Outcome):
                gate.judge_runtime(entry, 101, b"", err)

    def test_original_string_and_interpolation_lexical_comparison(self):
        a = 'fn main() {\n    let n = 1\n    println("https://a/${n + 1}")\n}\n'
        b = '// metadata\n\nfn main() { // retained\n    let n = 1 // value\n    println("https://a/${n + 1}") // output\n}\n'
        self.assertEqual(gate.signature(a), gate.signature(b))
        self.assertNotEqual(gate.signature(a), gate.signature(a.replace("https://a/", "https://b/")))
        self.assertNotEqual(gate.signature(a), gate.signature(a.replace("n + 1", "n + 2")))
        self.assertNotEqual(gate.signature("return\n1"), gate.signature("return 1"))
        self.assertEqual(gate.signature('println("${n + 1:04}")'), gate.signature('println ( "${ n+1:04}" )'))
        self.assertNotEqual(gate.signature('println("${n:04}")'), gate.signature('println("${n:4}")'))
        self.assertEqual(gate.signature('println("https://a/\\u{4e2d}")'), gate.signature('println("https://a/中")'))
        self.assertEqual(gate.signature('println("${parts.join("//"):s}")'), gate.signature('println ("${ parts . join ("//") :s}")'))
        self.assertNotEqual(gate.signature('println("\\${n}")'), gate.signature('println("${n}")'))
        with self.assertRaises(ValueError):
            gate.signature('println("${n")')

    def test_original_baseline_cannot_erase_a_regression(self):
        baseline = {"T-A", "T-B"}
        rows = [{"role": role, "id": name, "status": "pass"} for role in gate.STAGES for name in ("T-A", "T-C")]
        before = set(baseline)
        result = gate.baseline_partition(rows, baseline, "linux", "x86_64-linux")
        self.assertEqual(baseline, before)
        self.assertEqual(result["stage1"]["regressions"], ["T-B"])
        self.assertEqual(result["stage2"]["regressions"], ["T-B"])

    def test_raw_process_signal_is_not_a_manifest_nonzero_exit(self):
        entry = {"kind": "run-exit", "expect_exit": "nonzero", "expect_stderr_code": "YAVO-STARTUP-UTF8"}
        err = b"yavo: YAVO-STARTUP-UTF8: invalid argument\n"
        gate.judge_runtime(entry, 1, b"", err)
        for code in (-9, None, True):
            with self.assertRaises(gate.Outcome):
                gate.judge_runtime(entry, code, b"", err)

    def test_byte_edits_are_rechecked_nonoverlapping_and_utf8_bounded(self):
        source = "中abc".encode()
        edit = lambda a, b, s: {"start": a, "end": b, "replacement": s}
        proposal = lambda edits: {"recheck": "passed", "edits": edits}
        self.assertEqual(gate.apply_fix_edits(source, [proposal([edit(3, 4, "Z"), edit(5, 6, "!")])]), "中Zb!".encode())
        for edits in ([edit(1, 2, "x")], [edit(True, 3, "x")], [edit(3, 5, "x"), edit(4, 6, "y")],
                      [edit(3, 3, "x"), edit(3, 3, "y")], [edit(3, 4, "x"), edit(3, 4, "x")]):
            with self.subTest(edits=edits), self.assertRaises(gate.Outcome):
                gate.apply_fix_edits(source, [proposal(edits)])
        with self.assertRaises(gate.Outcome):
            gate.apply_fix_edits(source, [{"recheck": "not_run", "edits": [edit(3, 4, "x")]}])


class EvidenceTests(unittest.TestCase):
    @staticmethod
    def streams(code=0, stderr=""):
        row = {"exit_code": code, "signal": None, "timed_out": False, "success": code == 0, "ran_on": "x86_64-linux-gnu"}
        for stream, value in (("stdout", ""), ("stderr", stderr)):
            row.update({stream: value, stream + "_valid_utf8": True, stream + "_truncated": False,
                        stream + "_bytes": len(value.encode()), stream + "_sha256": "sha256:" + gate.support.sha(value.encode())})
        return row

    def test_embedded_verify_stream_forgery_is_rejected(self):
        original = self.streams()
        gate.inner_streams(original)
        for key, value in (("exit_code", False), ("timed_out", 0), ("stdout_bytes", False),
                           ("stdout_sha256", "sha256:" + "0" * 64), ("stderr_truncated", True),
                           ("stdout_valid_utf8", False), ("success", False)):
            row = copy.deepcopy(original); row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.inner_streams(row)

    def test_actual_windows_timeout_stays_failed_under_larger_build_budget(self):
        # Unmodified command.json from run 48619979362, artifact 16462467539:
        # https://nightly.link/msly/yavo/actions/artifacts/16462467539.zip
        # ZIP SHA256 526a88edbc9b96961695336d15de1b76e93be07a53a60521d6b2b63185e2ca2c.
        fixture = Path(__file__).with_name("spec-retirement-windows-timeout104.json")
        raw = fixture.read_bytes()
        self.assertEqual(gate.support.sha(raw), "e14cbc7eea09768664b5465dea85a12159919d14360928af54ab75872408ff65")
        original = json.loads(raw)
        self.assertEqual(original["exit_code"], 124)
        self.assertIs(original["timed_out"], True)
        self.assertEqual(original["timeout_seconds"], 120)
        self.assertEqual(original["process_tree"]["after_cleanup"]["active_processes"], 0)
        budget = gate.support.backend_build_timeout("win32", 120)
        variants = [(original, 120, "strict command completion"),
                    (original, budget, "raw command identity")]
        derived = copy.deepcopy(original); derived["timeout_seconds"] = budget
        variants.append((derived, budget, "strict command completion"))
        forged = copy.deepcopy(derived); forged["exit_code"] = 0
        variants.append((forged, budget, "strict command completion"))
        hidden_timeout = copy.deepcopy(forged); hidden_timeout["timed_out"] = False
        variants.append((hidden_timeout, budget, "complete process tree"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            for row, timeout, reason in variants:
                gate.support.save(root / "command.json", row)
                (root / "stdout.bin").write_bytes(b"")
                (root / "stderr.bin").write_bytes(b"")
                with self.subTest(timeout=timeout, reason=reason), self.assertRaisesRegex(ValueError, reason):
                    gate.evidence.command_evidence(row, root, root, row["argv"], row["cwd"], row["environment"],
                                                   row["exit_code"], "win32", timeout=timeout, root=root)
        self.assertEqual(fixture.read_bytes(), raw)

    def test_archive_retains_every_original_input_and_rejects_missing_changed_extra_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            live = gate.Session(root, {})
            gate.archive_inputs(live)
            self.assertEqual(len(live.artifacts), 143)
            saved = {"commands": [], "artifacts": copy.deepcopy(live.artifacts)}
            replay = lambda: gate.archive_inputs(gate.Session(root, {}, replay=saved))
            replay()
            manifest = root / "inputs/yavo-tests/MANIFEST.json"
            original = manifest.read_bytes(); manifest.write_bytes(original + b"\n")
            with self.assertRaises(ValueError):
                replay()
            manifest.write_bytes(original)
            source = root / "inputs/yavo-tests/check/T-A1.yv"
            original = source.read_bytes(); source.unlink()
            with self.assertRaises(ValueError):
                replay()
            source.write_bytes(original)
            extra = root / "inputs/extra.yv"; extra.write_bytes(b"fn main() {}\n")
            with self.assertRaisesRegex(ValueError, "inventory"):
                replay()
            extra.unlink()
            extra = root / "inputs/extra-directory"; extra.mkdir()
            with self.assertRaisesRegex(ValueError, "inventory"):
                replay()

    def test_actual_command_replays_without_any_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            session = gate.Session(root, {})
            argv = [sys.executable, "-c", 'print("actual output")']
            row, out, err = session.command("actual", argv, cwd=root)
            self.assertEqual((out, err), (b"actual output\n", b""))
            session.finish()
            saved = {"commands": copy.deepcopy(session.commands), "artifacts": copy.deepcopy(session.artifacts)}
            before = {str(p): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with mock.patch.object(gate.support, "execute", side_effect=AssertionError("replay executed a process")):
                replay = gate.Session(root, {}, replay=saved)
                self.assertEqual(replay.command("actual", argv, cwd=root), (row, out, err))
                replay.finish()
            self.assertEqual(before, {str(p): p.read_bytes() for p in root.rglob("*") if p.is_file()})

    def test_raw_command_metadata_and_inventory_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            live = gate.Session(root, {})
            argv = [sys.executable, "-c", "pass"]
            live.command("actual", argv, cwd=root)
            original = {"commands": copy.deepcopy(live.commands), "artifacts": {}}
            raw = root / "commands/actual/command.json"
            def active(row):
                tree = row["process_tree"]
                if gate.sys.platform == "win32":
                    tree["after_cleanup"]["active_processes"] = 1
                else:
                    tree["after_cleanup"] = [{"pid": os.getpid(), "state": "S"}]
            mutations = [lambda r: r.update(exit_code=False), lambda r: r.update(timed_out=0),
                         lambda r: r.update(launch_error="not started"),
                         lambda r: r["process_tree"].update(complete=False), active,
                         lambda r: r.update(stdin={"path": "/wrong", "bytes": 999, "sha256": "0" * 64}),
                         lambda r: r["stdout"].update(bytes=False), lambda r: r.update(timeout_seconds=120)]
            for mutation in mutations:
                saved = copy.deepcopy(original); row = saved["commands"][0]["record"]; mutation(row)
                gate.support.save(raw, row)
                with self.assertRaises(ValueError):
                    gate.Session(root, {}, replay=saved).command("actual", argv, cwd=root)
            gate.support.save(raw, original["commands"][0]["record"])
            saved = copy.deepcopy(original); saved["commands"].append(copy.deepcopy(saved["commands"][0]))
            replay = gate.Session(root, {}, replay=saved)
            replay.command("actual", argv, cwd=root)
            with self.assertRaises(ValueError):
                replay.finish()

    def test_products_cannot_change_after_their_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            session = gate.Session(root, {})
            session.command("actual", [sys.executable, "-c", "pass"], cwd=root)
            product = session.file(root / "product", b"before")
            session.finish()
            product.write_bytes(b"after!")
            with self.assertRaisesRegex(ValueError, "artifact changed"):
                session.finish()

    @unittest.skipIf(os.name != "posix", "raw non-UTF8 argv is an original POSIX-only contract")
    def test_raw_native_argument_identity_is_not_lossy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            session = gate.Session(root, {})
            argv = [sys.executable, "-c", "import os,sys;assert os.fsencode(sys.argv[1])==bytes.fromhex('66ff')", b"f\xff"]
            row, _, _ = session.command("argv", argv, cwd=root)
            self.assertEqual(row["argv_bytes"][-1], "66ff")
            saved = {"commands": copy.deepcopy(session.commands), "artifacts": {}}
            saved["commands"][0]["record"]["argv_bytes"][-1] = "66efbfbd"
            gate.support.save(root / "commands/argv/command.json", saved["commands"][0]["record"])
            with self.assertRaises(ValueError):
                gate.Session(root, {}, replay=saved).command("argv", argv, cwd=root)

    def test_unsupported_sanitizer_requires_actual_failed_original_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            session = gate.Session(root, {})
            parent = root / "verify"; directory = parent / "address-undefined"; directory.mkdir(parents=True)
            frozen = gate.read_json(gate.PROBES.read_bytes())["probes"]["clean"]["source"].encode()
            (directory / "probe.c").write_bytes(frozen)
            zig = root / "locked-zig"
            args = ["cc", "-std=c17", "-fno-strict-aliasing", "-target", "x86_64-linux-gnu", "-O1", "-g",
                    "-fno-omit-frame-pointer", "-fno-sanitize-recover=all", "-fsanitize=address", "-fsanitize=undefined",
                    "-I", str(directory), str(directory / "probe.c"), "-o", str(directory / "probe")]
            build = {**self.streams(1, "undefined symbol: __asan_init\n"), "status": "failed", "command": {"program": str(zig), "args": args}}
            item = {"id": "address-undefined", "name": "sanitizers", "required": True, "target": "x86_64-linux-gnu",
                    "tools": ["address", "undefined"], "status": "unsupported", "reason": "clean probe link failed",
                    "probe_build": build, "artifact": None, "artifact_path": None}
            self.assertEqual(gate.profile(session, item, zig, parent)["status"], "unsupported")
            forged = copy.deepcopy(item); forged["artifact"] = "sha256:" + "0" * 64
            with self.assertRaises(ValueError):
                gate.profile(session, forged, zig, parent)
            forged = copy.deepcopy(item); forged["probe_build"]["command"]["args"].remove("-fsanitize=address")
            with self.assertRaises(ValueError):
                gate.profile(session, forged, zig, parent)
            forged = copy.deepcopy(item); forged["probe_run"] = self.streams()
            with self.assertRaisesRegex(ValueError, "cannot claim subsequent executions"):
                gate.profile(session, forged, zig, parent)
            forged = copy.deepcopy(item); forged["demonstrated_tools"] = ["address"]
            with self.assertRaisesRegex(ValueError, "demonstrated tools differ"):
                gate.profile(session, forged, zig, parent)
            (directory / "probe.c").write_bytes(b'int main(void){return 0;}\n')
            with self.assertRaises(ValueError):
                gate.profile(session, item, zig, parent)

    def test_formal_reader_never_upgrades_development(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = {"schema": gate.SCHEMA, "freeze_sha256": gate.FREEZE_SHA256, "probes_sha256": gate.PROBES_SHA256,
                   "reference_mode": "frozen-fixtures", "platform": sys.platform, "host": gate.driver.host_key(),
                   "formal": False, "status": "development-passed"}
            gate.support.save(root / "receipt.json", row)
            with mock.patch.object(gate, "qualify", side_effect=AssertionError("must reject before qualification")):
                with self.assertRaisesRegex(ValueError, "cannot upgrade development"):
                    reader.verify(root, None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
