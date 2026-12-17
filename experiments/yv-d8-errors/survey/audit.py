"""Recount the frozen D1-D6 workload and check near-misses with a supplied yavo."""
from collections import Counter
from pathlib import Path
import argparse
import json
import re
import subprocess
import tempfile

BASE = "258ca3fdc0f1bfa85c6516d5d349c0cae7653f92"
BEFORE = "985e28dcf6b1dc53277de95e7d7e3cdd9abdba2d"
ROOT = Path(__file__).resolve().parents[3]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True)


def workload(folder):
    paths = git("diff", "--name-only", BEFORE, BASE, "--", folder + "/*.yv")
    return {p: git("show", BASE + ":" + p) for p in paths.splitlines()}


def inventory(files):
    # A reviewed, pinned set of single-line operators, not a general parser.
    total = Counter()
    for path, source in files.items():
        counts = Counter(re.findall(r"\b(try|catch)\s", source))
        print(f"{path}: try={counts['try']} catch={counts['catch']}")
        total.update(counts)
    return len(files), total["try"], total["catch"]


def replace(source, old, new, n=1):
    if source.count(old) != n:
        raise ValueError("unexpected number of sites: " + old)
    return source.replace(old, new)


def probe(compiler, path, src, expected=None):
    path.write_text(src, encoding="utf-8")
    r = subprocess.run([compiler, "check", path, "--json"],
                       text=True, capture_output=True, timeout=30)
    data = json.loads(r.stdout or r.stderr)
    errors = [(d["code"], d["message"], d["line"], d["column"])
              for d in data["diagnostics"] if d["severity"] == "ERROR"]
    if (r.returncode, errors) != ((1, [expected]) if expected else (0, [])):
        raise RuntimeError((path.name, r.returncode, errors))
    print(path.name, errors or "accepted")


def wrong_e_sources():
    """Return the two real-world wrong-E sources; callers choose temp paths."""
    project = git("show", BASE + ":examples/ndjson-to-csv/main.yv")
    http = git("show", BASE + ":std/http.yv") + "\nfn main() {}\n"
    return {
        "project_wrong_e.yv": replace(project,
            "json.selectObject(line, fields, 64) catch e {\n        return err(e.offset)\n    }",
            "try json.selectObject(line, fields, 64)"),
        "http_wrong_e.yv": replace(http,
            "tcp.listen() catch e { return err(transport(e)) }", "try tcp.listen()"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yavo", type=Path)
    compiler = parser.parse_args().yavo.resolve(strict=True)
    apps, modules = workload("examples"), workload("std")
    if inventory(apps) != (7, 10, 23) or inventory(modules) != (8, 33, 20):
        raise ValueError("unexpected D7 inventory")

    project = apps["examples/ndjson-to-csv/main.yv"]
    first = "json.selectObject(line, fields, 64)"
    mapping = first + " catch e {\n        return err(e.offset)\n    }"
    arrow = replace(project, mapping, first + " catch e => return err(e.offset)")
    arrow = replace(arrow, "catch e {\n                return err(span.start + e.offset)\n            }",
                    "catch e => return err(span.start + e.offset)")

    # One stand-alone source with the real tcp import, no TCP operations run.
    http = modules["std/http.yv"] + "\nfn main() {}\n"
    transport = "catch e { return err(transport(e)) }"
    wrong_e = wrong_e_sources()
    with tempfile.TemporaryDirectory(prefix="yv-d8-survey-") as tmp:
        d = Path(tmp)
        probe(compiler, d / "project.yv", project)
        probe(compiler, d / "project_arrow.yv", arrow)
        probe(compiler, d / "project_wrong_e.yv", wrong_e["project_wrong_e.yv"],
              ("E0001", "expected int, found JsonStringError", 7, 17))
        probe(compiler, d / "project_unhandled.yv", replace(project, mapping, first),
              ("E0001", "iteration requires a vector or an integer range", 9, 5))
        probe(compiler, d / "http.yv", http)
        probe(compiler, d / "http_arrow.yv",
              replace(http, transport, "catch e => return err(transport(e))", 7))
        probe(compiler, d / "http_wrong_e.yv",
              wrong_e["http_wrong_e.yv"],
              ("E0001", "expected HttpError, found tcp.Error", 55, 18))
        probe(compiler, d / "http_dropped.yv",
              replace(http, 'try send(socket, head, "", end)', 'send(socket, head, "", end)'),
              ("E0001", "the result of this call must be handled or explicitly discarded", 180, 5))


if __name__ == "__main__":
    main()
