#!/usr/bin/env python3
"""Controls for rejecting incomplete or substituted frozen application evidence."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/ci"))
import full_application_receipt as reader
import full_applications as gate

identity = reader.csv_support.identity


class ApplicationReceiptTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.compiler = self.directory / "stage2"
        self.compiler.write_bytes(b"stage2")
        self.zig = self.directory / "zig"
        self.zig.write_bytes(b"zig")
        self.slug = "unit-conversion"
        self.app = self.directory / self.slug
        self.app.mkdir()
        self.case = {"id": "convert", "stdin": "km 1\n", "stdout": "1000\n", "stderr": "", "exit_code": 0}
        self.module = SimpleNamespace(APP=self.app, load_scenarios=lambda: [self.case])
        output = self.app / (self.slug + ".c")
        output.write_bytes(b"int main(void) {return 0;}\n")
        emit = self.log("emit", [self.compiler, "emit-c", self.app / "main.yv", "-o", output],
                        ROOT, environment={**reader.ENVIRONMENT, "PATH": ""})
        modes = {}
        self.record = {"application": str(self.app), "passed": True, "compiler": identity(self.compiler), "emit": emit,
                       "generated_c": identity(output), "builds": {}, "binaries": {}, "applicable": 1,
                       "executions": 2, "scenarios": [{"id": "convert", "applicable": True, "modes": modes}]}
        for mode in reader.MODES:
            binary = self.app / mode / "selfhost" / ("yavo-unit-conversion" + reader.bootstrap.EXE)
            binary.parent.mkdir(parents=True)
            binary.write_bytes(mode.encode())
            build = self.log("build-" + mode, [self.zig, "cc", *reader.bootstrap.CC_FLAGS[mode], "-I",
                                               ROOT / "compiler/runtime", output, "-o", binary], ROOT)
            self.record["builds"][mode] = {"selfhost": build}
            self.record["binaries"][mode] = identity(binary)
            ran = self.log("run-convert-" + mode, [binary], self.app / "cases/convert" / mode,
                           stdin=b"km 1\n", out=b"1000\n")
            modes[mode] = {"selfhost": ran, "matches_expectation": True, "inputs_before": {}, "inputs_after": {}}

    def log(self, label, argv, cwd, environment=None, stdin=None, out=b""):
        directory = self.app / "commands" / label
        directory.mkdir(parents=True)
        row = {"argv": list(map(str, argv)), "cwd": str(cwd), "environment": environment or reader.ENVIRONMENT,
               "exit_code": 0, "timed_out": False, "launch_error": None, "stdin": {"kind": "devnull"}}
        for stream, data in (("stdin", stdin), ("stdout", out), ("stderr", b"")):
            if data is not None:
                path = directory / (stream + ".bin")
                path.write_bytes(data)
                row[stream] = identity(path)
        reader.driver.save(directory / "command.json", row)
        return row

    def replay(self):
        return reader.replay_program(self.slug, self.module, self.record, self.compiler, self.zig, self.app)

    def test_missing_repeated_and_reordered_scenarios_and_omitted_modes(self):
        self.assertEqual(self.replay()["executions"], 2)
        rows = self.record["scenarios"]
        for changed in ([], rows * 2, [{**rows[0], "id": "other"}]):
            with patch.dict(self.record, scenarios=changed), self.assertRaisesRegex(ValueError, "inventory"):
                self.replay()
        rows[0]["modes"].pop("release")
        with self.assertRaisesRegex(ValueError, "scenario modes"):
            self.replay()

    def test_correctly_rehashed_wrong_program_output_still_fails(self):
        base = self.app / "commands/run-convert-debug"
        cmd = self.record["scenarios"][0]["modes"]["debug"]["selfhost"]
        (base / "stdout.bin").write_bytes(b"10\n")
        with self.assertRaisesRegex(ValueError, "stdout"):
            self.replay()
        cmd["stdout"] = identity(base / "stdout.bin")
        reader.driver.save(base / "command.json", cmd)
        with self.assertRaisesRegex(ValueError, "frozen stdout/stderr"):
            self.replay()

    def test_substituted_producer_and_binary_cannot_pass(self):
        emit = self.record["emit"]
        emit["argv"][0] = str(self.directory / "stage1")
        reader.driver.save(self.app / "commands/emit/command.json", emit)
        with self.assertRaisesRegex(ValueError, "invocation"):
            self.replay()
        emit["argv"][0] = str(self.compiler)
        reader.driver.save(self.app / "commands/emit/command.json", emit)
        Path(self.record["binaries"]["release"]["path"]).write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "binary"):
            self.replay()

    def test_stdin_and_working_directory_changes_are_observable(self):
        mode = self.record["scenarios"][0]["modes"]["debug"]
        mode["inputs_after"]["side-effect"] = {"kind": "directory"}
        with self.assertRaisesRegex(ValueError, "working directory contents"):
            self.replay()
        mode["inputs_after"].clear()
        log = self.app / "commands/run-convert-debug"
        (log / "stdin.bin").write_bytes(b"km 0\n")
        mode["selfhost"]["stdin"] = identity(log / "stdin.bin")
        reader.driver.save(log / "command.json", mode["selfhost"])
        with self.assertRaisesRegex(ValueError, "input bytes"):
            self.replay()

    def test_complete_semantics_and_exact_seven_producers_are_required(self):
        stages = [("stage1", self.compiler), ("stage2", self.compiler)]
        producers = {name: {"path": str(path), "sha256": reader.driver.digest(path)} for name, path in stages}
        upstream = {"reference_mode": "frozen-fixtures", "full_fixtures": {"cases": 2241}, "receipt_sha256": "bootstrap",
                    "zig": {"path": str(self.zig), "sha256": reader.driver.digest(self.zig)}}
        work = self.directory / "run-probe"
        work.mkdir()
        record = {"schema": "yavo-frozen-applications/1", "reference_mode": "frozen-fixtures",
                  "status": "passed", "work": str(work), "inputs": {}, "applications": {},
                  "producers": producers, "zig": upstream["zig"], "bootstrap_receipt_sha256": "bootstrap"}

        def qualified(_, bound):
            bound[str(self.compiler)] = producers["stage1"]["sha256"]
            return stages, upstream

        with patch.object(reader.driver, "bootstrap_drivers", side_effect=qualified), patch.object(gate, "application_inputs", return_value={}):
            for changes, message in (({}, "seven application identities"), ({"status": "running"}, "completion"),
                                     ({"reference_mode": "live-stage0"}, "completion"),
                                     ({"bootstrap_receipt_sha256": "another run"}, "producer identities")):
                reader.driver.save(self.directory / "receipt.json", {**record, **changes})
                with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, message):
                    reader.verify(self.directory, self.directory)
            # Even a matching but accidentally empty producer configuration must fail.
            reader.driver.save(self.directory / "receipt.json", record)
            with patch.dict(gate.APPLICATIONS, clear=True), self.assertRaisesRegex(ValueError, "seven application"):
                reader.verify(self.directory, self.directory)
            del upstream["full_fixtures"]
            with self.assertRaisesRegex(ValueError, "complete frozen semantic"):
                reader.verify(self.directory, self.directory)


if __name__ == "__main__":
    unittest.main()
