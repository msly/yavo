//! Late generic instances obey the same finite-layout rules as early types.
use serde_json::Value;
use std::fs;
use std::process::{Command, Stdio};

mod common;

fn checked(source: &str) -> (std::process::Output, Value) {
    let scratch = common::Scratch::new("generic-instance-check").unwrap();
    let path = scratch.0.join("program.yv");
    fs::write(&path, source).unwrap();
    let out = common::output(
        Command::new(env!("CARGO_BIN_EXE_yavo")).arg("check").arg(path)
            .arg("--json").stdin(Stdio::null()), common::RUN_TIMEOUT,
    ).unwrap();
    let report = serde_json::from_slice(&out.stdout).unwrap();
    (out, report)
}

#[test]
fn late_inline_cycles_are_rejected_in_signatures_and_bodies() {
    for (name, source) in [
        ("parameter", "struct Node[T] { next: Node[T] }\nfn unused(_x: Node[int]) {}\nfn main() {}"),
        ("optional", "struct Node[T] { next: ?Node[T] }\nfn unused(_x: Node[int]) {}\nfn main() {}"),
        ("tuple", "struct Node[T] { next: (int, Node[T]) }\nfn unused(_x: Node[int]) {}\nfn main() {}"),
        ("mutual", "struct Left[T] { right: Right[T] }\nstruct Right[T] { left: Left[T] }\nfn unused(_x: Left[int]) {}\nfn main() {}"),
        ("body", "struct Node[T] { next: Node[T] }\nfn main() { let _x: ?Node[int] = none }"),
    ] {
        // A later independent expansion must not report the same cycle again.
        let source = format!("{source}\nstruct Later[T] {{ value: T }}\nfn later(_x: Later[int]) {{}}\n");
        let (out, report) = checked(&source);
        assert_eq!(out.status.code(), Some(1), "{name}: {report}");
        let codes: Vec<&str> = report["diagnostics"].as_array().unwrap().iter()
            .filter(|d| d["severity"] == "ERROR")
            .map(|d| d["code"].as_str().unwrap()).collect();
        assert_eq!(codes, ["E0017"], "{name}: {report}");
    }
}

#[test]
fn early_layout_and_same_key_function_recursion_keep_their_contracts() {
    let (out, report) = checked("struct Node[T] { next: Node[T] }\nstruct Holder { node: Node[int] }\nfn main() {}");
    assert_eq!(out.status.code(), Some(1), "{report}");
    assert_eq!(report["diagnostics"].as_array().unwrap().iter().filter(|d| d["code"] == "E0017").count(), 1, "{report}");
    let (out, report) = checked("fn recurse[T](x: T) { recurse[T](x) }\nfn unused() { recurse[int](1) }\nfn main() {}");
    assert!(out.status.success(), "{report}");
    assert_eq!(report["error_count"], 0, "{report}");
}

#[test]
fn finite_nested_owned_instances_and_pointer_recursion_execute() {
    let source = r#"struct Cell[T] { value: T }
struct Pair[A, B] { first: A
    second: B }
struct Chain[T] { value: T
    next: ?Box[Chain[T]] }
fn showPair(x: Pair[Cell[int], Cell[String]]) {
    println(x.first.value)
    println(x.second.value)
}
fn showChain(x: Chain[String]) { println(x.value) }
fn recurse[T: Copy](x: T, n: int) -> T {
    if n == 0 { return x }
    return recurse[T](x, n - 1)
}
fn main() {
    let pair = Pair[Cell[int], Cell[String]]{first: Cell[int]{value: 7}, second: Cell[String]{value: "beta".toString()}}
    showPair(pair)
    let chain = Chain[String]{value: "head".toString(), next: none}
    showChain(chain)
    var cells: Vec[Cell[String]] = []
    cells.push(Cell[String]{value: "tail".toString()})
    println(cells[0].value)
    println(cells.clone().len())
    println(recurse(9, 3))
}
"#;
    let scratch = common::Scratch::new("generic-instance-run").unwrap();
    let input = scratch.0.join("program.yv");
    fs::write(&input, source).unwrap();
    for release in [false, true] {
        let exe = scratch.exe(if release { "release" } else { "debug" });
        let mut command = Command::new(env!("CARGO_BIN_EXE_yavo"));
        command.arg("build").arg(&input).arg("-o").arg(&exe)
            .env("YAVO_ALLOC_CHECK", "1").stdin(Stdio::null());
        if release { command.arg("--release"); }
        let built = common::output(&mut command, common::BUILD_TIMEOUT).unwrap();
        assert!(built.status.success(), "{}", String::from_utf8_lossy(&built.stderr));
        let out = common::output(Command::new(exe).stdin(Stdio::null()), common::RUN_TIMEOUT).unwrap();
        assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
        assert_eq!(out.stdout, b"7\nbeta\nhead\ntail\n1\n9\n");
        assert!(out.stderr.is_empty(), "{}", String::from_utf8_lossy(&out.stderr));
    }
}

#[test]
fn late_recursive_owned_instances_match_early_move_and_copy_rules() {
    let declarations = "struct Outer[T] { children: Vec[Inner[T]] }\nstruct Inner[T] { parent: Outer[T] }\n";
    for early in [false, true] {
        let root = if early { "struct Root { value: Outer[int] }\n" } else { "" };
        for (name, body, expected) in [
            ("default parameter move", "fn bad(x: Inner[int]) -> Inner[int] { return x }", "E0401"),
            ("Copy bound", "fn needsCopy[T: Copy](_x: T) {}\nfn bad(x: Inner[int]) { needsCopy(x) }", "E0001"),
        ] {
            let source = format!("{declarations}{root}fn prime(_x: Outer[int]) {{}}\n{body}\nfn main() {{}}\n");
            let (out, report) = checked(&source);
            assert_eq!(out.status.code(), Some(1), "early={early}, {name}: {report}");
            let codes: Vec<&str> = report["diagnostics"].as_array().unwrap().iter()
                .filter(|d| d["severity"] == "ERROR")
                .map(|d| d["code"].as_str().unwrap()).collect();
            assert_eq!(codes, [expected], "early={early}, {name}: {report}");
        }
    }
}

#[test]
fn recursive_argument_bounds_wait_for_completed_properties_and_report_once() {
    for early in [false, true] {
        let root = if early { "struct Root { value: Outer[int] }\n" } else { "" };
        let source = format!("struct Outer[T] {{ children: Vec[Bound[Outer[T]]] }}\nstruct Bound[T: Copy] {{ value: T }}\n{root}fn prime(_x: Outer[int]) {{}}\nstruct Later[T] {{ value: T }}\nfn later(_x: Later[int]) {{}}\nfn main() {{}}\n");
        let (out, report) = checked(&source);
        assert_eq!(out.status.code(), Some(1), "early={early}: {report}");
        let codes: Vec<&str> = report["diagnostics"].as_array().unwrap().iter()
            .filter(|d| d["severity"] == "ERROR")
            .map(|d| d["code"].as_str().unwrap()).collect();
        assert_eq!(codes, ["E0001"], "early={early}: {report}");
    }
}

#[test]
fn recursive_owned_late_layouts_preserve_synthetic_enums_and_cleanup() {
    // The send first creates synthetic SendError[String]. The subsequent
    // mutually recursive generic instance requires Outer before Inner by value.
    let source = r#"use std/sync
struct Outer[T] {
    value: T
    children: Vec[Inner[T]]
}
struct Inner[T] { parent: Outer[T] }
fn finish[T](_value: sink T) {}
fn main() {
    let channel = Channel[String]{cap: 1}
    channel.send("queued".toString()) catch _e { return }
    let leaf = Outer[String]{value: "leaf".toString(), children: []}
    let child = Inner[String]{parent: leaf}
    let outer = Outer[String]{value: "root".toString(), children: [child]}
    let inner = Inner[String]{parent: outer}
    let items = [inner]
    let copied = items.clone()
    println(copied[0].parent.children[0].parent.value)
    println(channel.recv() ?? "".toString())
    let moved = Inner[String]{parent: Outer[String]{value: "move".toString(), children: []}}
    finish(moved)
}
"#;
    let scratch = common::Scratch::new("generic-recursive-owned-run").unwrap();
    let input = scratch.0.join("program.yv");
    fs::write(&input, source).unwrap();
    for release in [false, true] {
        let exe = scratch.exe(if release { "release" } else { "debug" });
        let mut command = Command::new(env!("CARGO_BIN_EXE_yavo"));
        command.arg("build").arg(&input).arg("-o").arg(&exe)
            .env("YAVO_ALLOC_CHECK", "1").stdin(Stdio::null());
        if release { command.arg("--release"); }
        let built = common::output(&mut command, common::BUILD_TIMEOUT).unwrap();
        assert!(built.status.success(), "{}", String::from_utf8_lossy(&built.stderr));
        let out = common::output(Command::new(exe).stdin(Stdio::null()), common::RUN_TIMEOUT).unwrap();
        assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
        assert_eq!(out.stdout, b"leaf\nqueued\n");
        assert!(out.stderr.is_empty(), "{}", String::from_utf8_lossy(&out.stderr));
    }
}
