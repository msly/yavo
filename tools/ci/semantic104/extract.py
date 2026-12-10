#!/usr/bin/env python3
"""Reproduce original Rust-test literals/loop expansions; never inspect a compiler output."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess

REVISION = "82ed3252026e240abb584697727308b5bb95c954"
DIRECTORY = Path(__file__).resolve().parent
SUITES = ("selfhost_blockers", "borrow_provenance", "generic_instances", "index_assignment", "mutref_returns", "arena")
EXTERNAL = {"frozen_complex_receiver": "yavo-tests/fix/T-V3.yv",
            "arena_sync": "compiler/tests/p0/run_arena_sync.yv"}


def selected_tests(suite, source):
    names = list(tests(source))
    if suite == "mutref_returns":
        names.remove("complex_receiver_fix_remains_candidate_only_and_changes_order_explicitly")
    if suite == "arena":
        names = names[:3]
    return names


def strings(text):
    result, position = [], 0
    while position < len(text):
        if text.startswith("//", position):
            end = text.find("\n", position)
            position = len(text) if end < 0 else end + 1
            continue
        if text.startswith("/*", position):
            end = text.find("*/", position + 2)
            if end < 0:
                raise ValueError("unclosed original comment")
            position = end + 2
            continue
        raw = re.match(r'r(#+)?"', text[position:])
        if raw:
            marker = '"' + (raw[1] or "")
            start = position + len(raw[0])
            end = text.index(marker, start)
            result.append((position, end + len(marker), text[start:end], "raw"))
            position = end + len(marker)
            continue
        if text[position] != '"':
            position += 1
            continue
        start, value = position, ""
        position += 1
        while text[position] != '"':
            if text[position] != "\\":
                value += text[position]
                position += 1
                continue
            position += 1
            escape = text[position]
            if escape in {'n', 'r', 't', '0', '\\', '"', "'"}:
                value += {'n': '\n', 'r': '\r', 't': '\t', '0': '\0', '\\': '\\', '"': '"', "'": "'"}[escape]
                position += 1
            elif escape == 'x':
                value += chr(int(text[position + 1:position + 3], 16))
                position += 3
            elif escape == 'u' and text[position + 1] == '{':
                end = text.index('}', position + 2)
                value += chr(int(text[position + 2:end].replace('_', ''), 16))
                position = end + 1
            elif escape == '\n':
                position += 1
                while text[position].isspace():
                    position += 1
            else:
                raise ValueError("unknown original Rust string escape: " + escape)
        result.append((start, position + 1, value, "quoted"))
        position += 1
    return result


def mask(text):
    chars = list(text)
    for start, end, _, _ in strings(text):
        chars[start:end] = " " * (end - start)
    value = "".join(chars)
    return re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: " " * len(m[0]), value, flags=re.S)


def balanced(text, start):
    view = mask(text)
    closing = {'(': ')', '[': ']', '{': '}'}[view[start]]
    opening, depth = view[start], 1
    for pos in range(start + 1, len(view)):
        if view[pos] == opening:
            depth += 1
        elif view[pos] == closing:
            depth -= 1
            if depth == 0:
                return pos
    raise ValueError("unbalanced original Rust expression")


def tests(text):
    result = {}
    for match in re.finditer(r"#\[test\]\s*fn\s+(\w+)\s*\(\)\s*\{", mask(text)):
        start = match.end() - 1
        result[match[1]] = text[start + 1:balanced(text, start)]
    return result


def calls(text, name):
    result = []
    for match in re.finditer(r"\b" + re.escape(name) + r"\s*\(", mask(text)):
        start = match.end() - 1
        result.append(text[start + 1:balanced(text, start)])
    return result


def values(text):
    return [item[2] for item in strings(text)]


def literal(text):
    items = values(text)
    if len(items) != 1:
        raise ValueError("expected one original literal")
    return items[0]


def array(text, occurrence=0):
    matches = list(re.finditer(r"\bin\s*\[", mask(text)))
    start = matches[occurrence].end() - 1
    return values(text[start + 1:balanced(text, start)])


def named_array(text, name):
    match = re.search(r"\blet\s+" + re.escape(name) + r"\s*=\s*\[", mask(text))
    if match is None:
        raise ValueError("missing original array " + name)
    start = match.end() - 1
    return values(text[start + 1:balanced(text, start)])


def formatted(text, **bindings):
    return values(calls(text, "format!")[0])[0].format(**bindings)


def derive(originals, external):
    cases = []
    counters = dict.fromkeys(SUITES, 0)
    suite, test = None, None
    def add(source, expected, kind="check", label="literal"):
        counters[suite] += 1
        prefix = {"selfhost_blockers": "blockers", "borrow_provenance": "borrow",
                  "generic_instances": "generic", "index_assignment": "index",
                  "mutref_returns": "mutref", "arena": "arena"}[suite]
        identifier = prefix + "-" + str(counters[suite]).zfill(2)
        data = source.encode("utf-8")
        cases.append({"id": identifier, "suite": suite, "test": test, "derivation": label,
                      "file": "sources/" + identifier + ".yv", "kind": kind,
                      "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                      "expected": expected, "_source": data})
        if identifier in ("blockers-03", "blockers-04"):
            assert expected == {"exit": 1, "errors_contains": ["E0001", "E0013"]}
            cases[-1]["disposition"] = {
                "kind": "first-error-diagnostic-contract",
                "scope": "Only the original local/parameter panic-shadowing programs; preserve both original error assertions above.",
                "expected": {"exit": 1, "error_count": 1, "errors_exact": ["E0001"], "first_diagnostic_code": "E0001"}}
    def accept(source, **extra):
        add(source, {"exit": 0, **extra})
    def reject(source, code, **extra):
        add(source, {"exit": 1, "diagnostics_contains": [code], "diagnostics_forbid": ["U0001"], **extra})
    def run_source(body, build_stderr_empty=False):
        source = next(item[2] for item in strings(body) if item[3] == "raw")
        stdout = values(re.search(r"assert_eq!\([^;]*\.stdout,\s*(b\"(?:[^\"\\]|\\.)*\")", body, re.S)[1])[0]
        add(source, {"exit": 0, "stdout": stdout, "stderr": "", "modes": ["debug", "release"],
                     "alloc_check": True, "build_stderr_empty": build_stderr_empty}, "run")
    def run_call(call):
        entries = values(call)
        if "include_str!" in mask(call):
            assert entries[0] == "p0/run_arena_sync.yv"
            source, stdout = external["arena_sync"], entries[1]
        else:
            source, stdout = entries
        add(source, {"exit": 0, "stdout": stdout, "stderr": "", "modes": ["debug", "release"],
                     "alloc_check": True, "build_stderr_empty": True}, "run")

    suite = "selfhost_blockers"
    for test, body in tests(originals[suite]).items():
        if test == "a_returning_panic_keeps_moved_values_in_branch_merges":
            template = values(calls(body, "check")[0])[0]
            for branch in array(body):
                add(template.format(branch=branch), {"exit": 1, "errors_contains": ["E0402"]}, label="original branch loop: " + branch)
        else:
            for call in calls(body, "check"):
                args = values(call)
                source, expected = args[0], args[1:]
                add(source, {"exit": 1, "errors_contains": expected} if expected else {"exit": 0, "errors_exact": []})

    suite = "index_assignment"
    for test, body in tests(originals[suite]).items():
        for call in calls(body, "reject"):
            source, code = values(call)
            reject(source, code, diagnostics_forbid=["E0020", "U0001"])
        for call in calls(body, "run"):
            source, stdout = values(call)
            add(source, {"exit": 0, "stdout": stdout, "stderr": "", "modes": ["debug", "release"],
                         "alloc_check": True, "build_stderr_empty": False}, "run")

    suite = "generic_instances"
    for test, body in tests(originals[suite]).items():
        if test == "late_inline_cycles_are_rejected_in_signatures_and_bodies":
            entries = array(body)
            template = values(calls(body, "format!")[0])[0]
            for name, source in zip(entries[::2], entries[1::2]):
                add(template.format(source=source), {"exit": 1, "errors_exact": ["E0017"]}, label="original cycle loop: " + name)
        elif test == "early_layout_and_same_key_function_recursion_keep_their_contracts":
            first, second = [values(call)[0] for call in calls(body, "checked")]
            add(first, {"exit": 1, "diagnostic_counts": {"E0017": 1}})
            accept(second, error_count=0)
        elif test in ("finite_nested_owned_instances_and_pointer_recursion_execute", "recursive_owned_late_layouts_preserve_synthetic_enums_and_cleanup"):
            run_source(body)
        elif test == "late_recursive_owned_instances_match_early_move_and_copy_rules":
            declarations = values(body)[0]
            root = values(body)[1]
            entries = array(body, 1)
            template = values(calls(body, "format!")[0])[0]
            for early in (False, True):
                for index in range(0, len(entries), 3):
                    name, content, code = entries[index:index + 3]
                    add(template.format(declarations=declarations, root=root if early else "", body=content),
                        {"exit": 1, "errors_exact": [code]}, label=f"original early={early} / {name}")
        elif test == "recursive_argument_bounds_wait_for_completed_properties_and_report_once":
            root = values(body)[0]
            template = values(calls(body, "format!")[0])[0]
            for early in (False, True):
                add(template.format(root=root if early else ""), {"exit": 1, "errors_exact": ["E0001"]}, label=f"original early={early}")
        else:
            raise ValueError("unmapped generic test " + test)

    suite = "borrow_provenance"
    for test, body in tests(originals[suite]).items():
        if test == "local_or_temporary_views_cannot_escape_any_supported_control_flow_form":
            entries = array(body)
            for name, source in zip(entries[::2], entries[1::2]):
                reject(source, "E0305" if name in ("match-owned-arm", "catch-owned-error", "catch-match") else "E0303")
        elif test == "nested_borrow_carrying_values_and_wrong_parameters_retain_all_sources":
            entries = array(body)
            template = values(calls(body, "format!")[0])[0]
            for index in range(0, len(entries), 3):
                name, ret, expression = entries[index:index + 3]
                reject(template.format(ret=ret, expression=expression), "E0303")
            for call in calls(body, "rejects")[1:]:
                _, source, code = values(call)
                reject(source, code)
        elif test in ("supported_parameter_aliases_and_owned_results_execute_without_false_rejections", "caller_places_heap_contents_and_statement_local_addresses_remain_valid"):
            run_source(body, True)
        elif test == "unreachable_or_diverging_arms_do_not_invent_result_origins":
            for source in array(body):
                accept(source)
            _, source, code = values(calls(body, "rejects")[0])
            reject(source, code)
        elif test == "branch_cleanup_rejects_expired_views_even_for_immediate_consumers":
            entries = array(body)
            for name, source in zip(entries[::2], entries[1::2]):
                reject(source, "E0305")
            _, source, code = values(calls(body, "rejects")[-1])
            reject(source, code)
        elif test == "mutating_builtins_keep_previous_value_sources":
            entries = array(body)
            templates = [values(call)[0] for call in calls(body, "format!")]
            for index in range(0, len(entries), 3):
                name, setup, expression = entries[index:index + 3]
                bindings = {"import": "use std/collections\n" if name == "deque-pop" else "",
                            "ret": "str" if name == "replace" else "?str", "setup": setup, "expression": expression}
                reject(templates[0].format(**bindings), "E0303")
                bindings["setup"] = setup.replace("owner.trim()", "source")
                accept(templates[1].format(**bindings))
            _, source, code = values(calls(body, "rejects")[-1])
            reject(source, code)
            accept(values(calls(body, "check")[-1])[0])
        elif test == "syntax_and_storage_boundaries_are_not_counted_as_borrow_escape_checks":
            for call in calls(body, "rejects"):
                _, source, code = values(call)
                reject(source, code)
        elif test == "by_value_parameter_slots_cannot_escape_through_names_carriers_or_calls":
            entries = array(body)
            for name, source in zip(entries[::2], entries[1::2]):
                reject(source, "E0303")
            _, source, code = values(calls(body, "rejects")[-1])
            reject(source, code)
            entries = array(body, 1)
            for source, code in zip(entries[::2], entries[1::2]):
                add(source, {"exit": 1, "error_count": 1, "errors_exact": [code]})
        else:
            raise ValueError("unmapped borrow test " + test)
    suite = "mutref_returns"
    for test, body in tests(originals[suite]).items():
        if test not in selected_tests(suite, originals[suite]):
            continue
        if test == "return_and_alias_violations_are_rejected_semantically":
            entries = named_array(body, "cases")
            for index in range(0, len(entries), 3):
                name, source, code = entries[index:index + 3]
                add(source, {"exit": 1, "errors_contains": [code], "errors_forbid": ["U0001", "E0020"]},
                    label="original rejection case: " + name)
        elif test == "frozen_complex_receiver_case_reports_one_conflict":
            add(external["frozen_complex_receiver"], {"exit": 1, "error_count": 1,
                "first_diagnostic_code": "E0403", "first_diagnostic_fix": "hoist-argument"},
                label="original external input: " + EXTERNAL["frozen_complex_receiver"])
        elif test in ("returned_references_support_index_fields_forwarding_moves_and_rebinding",
                      "complex_receiver_runs_once_before_argument_and_owned_results_drop",
                      "returned_map_receiver_borrows_the_map_instead_of_the_hidden_descriptor"):
            run_call(calls(body, "run_source")[0])
        else:
            raise ValueError("unmapped mutable-reference test " + test)

    suite = "arena"
    for test, body in tests(originals[suite]).items():
        if test not in selected_tests(suite, originals[suite]):
            continue
        # Preserve the original order: the Id-Ord program precedes the rejection array.
        native_calls = calls(body, "run_source")
        if test != "guard_default_parameters_cannot_gain_exclusive_arena_or_vec_access":
            for call in native_calls:
                run_call(call)
        if test in ("arena_rejects_alias_escape_bad_payload_and_resource_operations",
                    "guard_default_parameters_cannot_gain_exclusive_arena_or_vec_access"):
            entries = named_array(body, "cases")
            for index in range(0, len(entries), 3):
                name, source, code = entries[index:index + 3]
                add(source, {"exit": 1, "diagnostics_contains": [code], "diagnostics_forbid": ["E0020", "U0001"]},
                    label="original rejection case: " + name)
        if test == "guard_default_parameters_cannot_gain_exclusive_arena_or_vec_access":
            for call in native_calls:
                run_call(call)
    assert counters == {"selfhost_blockers": 18, "borrow_provenance": 72, "generic_instances": 15,
                        "index_assignment": 11, "mutref_returns": 16, "arena": 35}, counters
    return cases


def materialize():
    original_dir = DIRECTORY / "originals"
    original_dir.mkdir(exist_ok=True)
    originals, metadata, external, external_metadata = {}, {}, {}, {}
    for suite in SUITES:
        origin = "compiler/tests/" + suite + ".rs"
        data = subprocess.check_output(["git", "show", REVISION + ":" + origin])
        (original_dir / (suite + ".txt")).write_bytes(data)
        originals[suite] = data.decode("utf-8")
        metadata[suite] = {"origin": origin, "file": "originals/" + suite + ".txt", "bytes": len(data),
                           "sha256": hashlib.sha256(data).hexdigest(), "tests": list(tests(originals[suite])),
                           "selected_tests": selected_tests(suite, originals[suite])}
    (DIRECTORY / "external").mkdir(exist_ok=True)
    for key, origin in EXTERNAL.items():
        data = subprocess.check_output(["git", "show", REVISION + ":" + origin])
        file = "external/" + key + ".yv"
        (DIRECTORY / file).write_bytes(data)
        external[key] = data.decode("utf-8")
        external_metadata[key] = {"origin": origin, "file": file, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    cases = derive(originals, external)
    (DIRECTORY / "sources").mkdir(exist_ok=True)
    for case in cases:
        (DIRECTORY / case["file"]).write_bytes(case.pop("_source"))
    manifest = {"schema": "yavo-semantic-retirement-inputs/1", "source_commit": REVISION,
                "candidate_output_used": False, "originals": metadata, "external": external_metadata, "cases": cases,
                "inventory": {suite: {"tests": len(selected_tests(suite, originals[suite])),
                                      "checks": sum(c["suite"] == suite and c["kind"] == "check" for c in cases),
                                      "run_programs": sum(c["suite"] == suite and c["kind"] == "run" for c in cases)} for suite in SUITES}}
    path = DIRECTORY / "manifest.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "inventory": manifest["inventory"]}))


if __name__ == "__main__":
    materialize()
