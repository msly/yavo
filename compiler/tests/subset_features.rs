//! Planning reports must inspect all bodies and modules without changing compilation.
use serde_json::Value;
use std::fs;
use std::process::{Command, Stdio};

mod common;

fn profile(files: &[(&str, &str)]) -> (i32, Value) {
    profile_at(files,"batch52")
}

fn profile_at(files: &[(&str, &str)], selected: &str) -> (i32, Value) {
    let scratch=common::Scratch::new("subset-features").unwrap();
    for (name,source) in files {
        let p=scratch.0.join(name);
        fs::create_dir_all(p.parent().unwrap()).unwrap();
        fs::write(p,source).unwrap();
    }
    let entry=scratch.0.join("main.yv");
    let before=fs::read(&entry).unwrap();
    let output=common::output(
        Command::new(env!("CARGO_BIN_EXE_yavo")).arg("subset-features").arg(&entry).args(["--profile", selected]).stdin(Stdio::null()),
        common::RUN_TIMEOUT).unwrap();
    assert_eq!(fs::read(entry).unwrap(),before,"analysis edited its source");
    let result=serde_json::from_slice(&output.stdout).unwrap_or_else(|e|panic!("{e}: {output:?}"));
    (output.status.code().unwrap(),result)
}

fn accepted(files:&[(&str,&str)]) -> Value {
    let (code,r)=profile(files);
    assert_eq!(code,0,"{r}");
    assert_eq!(r["ast_complete"],true);
    assert_eq!(r["typed_ir_complete"],true);
    assert_eq!(r["semantic_complete"],false,"planning must not certify future implementations");
    assert!(r["unknown"].as_array().unwrap().iter().any(|x|x=="flow_sensitive_selfhost_restrictions"));
    r
}

#[test]
fn inventories_later_functions_and_uninstantiated_generic_bodies() {
    let r=accepted(&[("main.yv",r#"
enum Shape { Circle(r: int), Empty }
fn generic[T](x: T) { var unused: Vec[(int, int)] = [] }
fn classify(s: Shape) -> int {
    return match s { .Circle(r) => r, .Empty => 0 }
}
fn main() { println(1) }
"#)]);
    let b=r["blockers"].as_object().unwrap();
    for feature in ["enum_payload","generics","match_user_enum","vec_copy_tuple"] {
        assert!(b.contains_key(feature),"missing {feature}: {r}");
    }
}

#[test]
fn loads_modules_and_distinguishes_equal_entry_bytes_with_different_dependencies() {
    let entry="use lib\nfn main() { lib.work() }\n";
    let a=accepted(&[("main.yv",entry),("lib.yv","pub fn work() { let xs: Vec[(int,int)] = []\n println(xs.len()) }\n")]);
    let b=accepted(&[("main.yv",entry),("lib.yv","pub fn work() { println(0) }\n")]);
    assert_eq!(a["sources"].as_array().unwrap().len(),2);
    assert_ne!(a["project_sha256"],b["project_sha256"]);
    assert!(a["blockers"]["vec_copy_tuple"].as_array().unwrap().iter().any(|x|x["file"].as_str().unwrap().ends_with("lib.yv")));
    assert!(b["blockers"].as_object().unwrap().is_empty(),"{b}");
}

#[test]
fn comments_and_strings_are_not_features() {
    let r=accepted(&[("main.yv",r#"
// Vec[(String,int)] enum Shape { Data(value: String) } scope spawn
fn main() { println("match generic float 0xAA sortBy") }
"#)]);
    assert!(r["blockers"].as_object().unwrap().is_empty(),"{r}");
}

#[test]
fn supported_numeric_helpers_and_set_construction_are_not_blockers() {
    let r=accepted(&[("main.yv",r#"
fn main() {
 var s = Set[String]{}
 s.add("one".toString())
 let x = int(byte(2))
 let y = 0xE2
 let optional: ?int = some(2)
 let empty = Vec[int]{}
 println(abs(min(x,max(1,2))))
}
"#)]);
    assert!(r["blockers"].as_object().unwrap().is_empty(),"{r}");
}

#[test]
fn detects_patterns_beyond_first_unsupported_declaration() {
    let r=accepted(&[("main.yv",r#"
enum Marker { First, Second }
fn choose(v: ?int) -> int {
 return match v { some(x) => x, none => 0 }
}
fn main() {
 var xs: Vec[(int,int)] = []
 println(choose(none))
}
"#)]);
    assert!(r["blockers"]["vec_copy_tuple"].is_array(),"{r}");
    assert!(r["blockers"]["patterns_optional_result"].is_array(),"{r}");
}

#[test]
fn standard_error_match_is_not_classified_as_user_enum_match() {
    let r=accepted(&[("main.yv",r#"
use std/fs
fn classify(e: fs.Error) -> int {
 return match e { .Io(n) => n, _ => 0 }
}
fn main() { println(classify(fs.Error.InvalidPath)) }
"#)]);
    assert!(!r["blockers"].as_object().unwrap().contains_key("match_user_enum"),"{r}");
    assert!(!r["blockers"].as_object().unwrap().contains_key("enum_payload"),"{r}");
}

#[test]
fn rejected_stage0_input_cannot_be_a_complete_profile() {
    let (code,r)=profile(&[("main.yv","fn main() { println(missing) }\n")]);
    assert_eq!(code,1);
    assert_eq!(r["stage0_accepted"],false);
    assert_eq!(r["ast_complete"],false);
    assert_eq!(r["unknown"],serde_json::json!(["stage0_rejected"]));
}


fn fixture(relative: &str) -> Value {
    fixture_at(relative,"batch52")
}

fn fixture_at(relative: &str, selected: &str) -> Value {
    let (code,report)=fixture_profile_at(relative,selected);
    assert_eq!(code,0,"{relative}: {report}");
    report
}

fn fixture_profile_at(relative: &str, selected: &str) -> (i32,Value) {
    let input=std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../selfhost/tests").join(relative);
    let before=fs::read(&input).unwrap();
    let output=common::output(Command::new(env!("CARGO_BIN_EXE_yavo"))
        .arg("subset-features").arg(&input).args(["--profile",selected]).stdin(Stdio::null()),common::RUN_TIMEOUT).unwrap();
    assert_eq!(fs::read(&input).unwrap(),before,"analysis edited {relative}");
    assert!(output.stderr.is_empty(),"{relative}: {}",String::from_utf8_lossy(&output.stderr));
    let report:Value=serde_json::from_slice(&output.stdout).unwrap();
    (output.status.code().unwrap(),report)
}

#[test]
fn supported_system_apis_are_not_missing_capabilities() {
    for path in ["run/system49_env.yv","run/system49_temp.yv","errors51/programs/success_file_roundtrip.yv"] {
        let r=fixture(path);
        assert!(r["blockers"].as_object().unwrap().is_empty(),"{path}: {r}");
    }
}

#[test]
fn standard_error_container_boundaries_are_detected() {
    for (suffix,feature) in [("vec","vec_standard_error"),("optional","optional_standard_error"),("tuple","tuple_general")] {
        for name in ["error","utf8"] {
            let path=format!("errors51/programs/unsupported_{name}_{suffix}.yv");
            let r=fixture(&path);
            assert!(r["blockers"][feature].is_array(),"{path}: missing {feature}: {r}");
        }
    }
}

#[test]
fn collection_method_boundaries_survive_typed_lowering() {
    for (path,feature) in [
        ("unsupported/sort45_byte.yv","sort_general"),
        ("unsupported/sort45_str.yv","sort_general"),
        ("unsupported/set47_iterate.yv","set_iteration"),
        ("unsupported/vec_str_result.yv","result_borrow"),
    ] {
        let r=fixture(path);
        assert!(r["blockers"][feature].is_array(),"{path}: missing {feature}: {r}");
    }
}

#[test]
fn heap_comparator_call_is_not_treated_as_supported_pure_expression() {
    let path="unsupported/batch48_heap_user_call_comparator.yv";
    let r=fixture(path);
    assert!(r["blockers"]["heap_comparator_expression"].is_array(),"{r}");
}

#[test]
fn batch53_patterns_remove_only_delivered_structural_flags() {
    for path in ["copy_fields","nested_product","nested_owned","optional_enum","optional_owned_string",
                 "optional_owned_enum","result_utf8","result_standard_nested","result_owned_error",
                 "vector_owned","scalar_bind","many_variants"] {
        let file=format!("patterns53/programs/{path}.yv");
        let before=fixture_at(&file,"batch52");
        let after=fixture_at(&file,"batch53");
        assert!(!before["blockers"].as_object().unwrap().is_empty(),"{path}: legacy baseline changed");
        assert!(after["blockers"].as_object().unwrap().is_empty(),"{path}: {after}");
        assert_eq!(after["semantic_complete"],false);
        assert_eq!(after["profile"],"selfhost-batch53-structural-v1");
    }
}

#[test]
fn batch53_keeps_unsupported_payload_layout_and_optional_composition() {
    let (code,r)=profile_at(&[("main.yv",r#"
enum E { Nested(n: ?int), End }
fn main() {
 let x=E.Nested(some(1))
 let y: ??int=some(some(1))
 match x { .Nested(_) => println(1), .End => println(0) }
}
"#)],"batch53");
    assert_eq!(code,0,"{r}");
    assert!(r["blockers"]["enum_payload_composition"].is_array(),"{r}");
    assert!(r["blockers"]["optional_general"].is_array(),"{r}");
    assert!(r["blockers"].get("enum_payload").is_none(),"{r}");
}

#[test]
fn batch53_does_not_certify_flow_sensitive_match_views() {
    let r=fixture_at("patterns53/programs/borrow_return.yv","batch53");
    assert_eq!(r["stage0_accepted"],true);
    assert_eq!(r["ast_complete"],true);
    assert_eq!(r["typed_ir_complete"],true);
    assert_eq!(r["semantic_complete"],false);
    assert!(r["unknown"].as_array().unwrap().iter().any(|x|x=="flow_sensitive_selfhost_restrictions"));
}

#[test]
fn batch54_reclassified_match_views_are_rejected_before_profiling() {
    for (name,diagnostic) in [("escaping_view","E0305"),("escape_local_view","E0303"),("borrow_wrong_source","E0303")] {
        let file=format!("patterns53/programs/{name}.yv");
        let (code,r)=fixture_profile_at(&file,"batch53");
        assert_eq!(code,1,"{file}: {r}");
        assert_eq!(r["stage0_accepted"],false,"{file}: {r}");
        assert_eq!(r["ast_complete"],false,"{file}: {r}");
        assert_eq!(r["semantic_complete"],false,"{file}: {r}");
        assert_eq!(r["unknown"],serde_json::json!(["stage0_rejected"]),"{file}: {r}");
        assert_eq!(r["diagnostics"]["error_count"],1,"{file}: {r}");
        let errors:Vec<&str>=r["diagnostics"]["diagnostics"].as_array().unwrap().iter()
            .filter(|d|d["severity"]=="ERROR").map(|d|d["code"].as_str().unwrap()).collect();
        assert_eq!(errors,vec![diagnostic],"{file}: {r}");
    }
}

#[test]
fn batch55_composite_layouts_keep_legacy_blockers_and_incomplete_semantics() {
    for path in ["nested_owned", "vector_copy", "vector_owned", "aggregate_enum",
                 "optional_result", "tuple_payloads", "borrowed_return", "destructure_cleanup"] {
        let file = format!("tuples55/{path}.yv");
        let before = fixture_at(&file, "batch53");
        let after = fixture_at(&file, "batch55");
        assert!(!before["blockers"].as_object().unwrap().is_empty(), "{path}: legacy profile changed");
        assert!(after["blockers"].as_object().unwrap().is_empty(), "{path}: {after}");
        assert_eq!(after["profile"], "selfhost-batch55-structural-v1");
        assert_eq!(after["semantic_complete"], false);
        assert!(after["unknown"].as_array().unwrap().iter().any(|v| v == "flow_sensitive_selfhost_restrictions"));
    }
}

#[test]
fn batch55_preserves_unimplemented_reference_and_collection_boundaries() {
    for (path, feature) in [
        ("unsupported/tuple43_pair_readonly_ref.yv", "references"),
        ("unsupported/batch48_heap_copy_tuple_element.yv", "heap_general"),
    ] {
        let report = fixture_at(path, "batch55");
        assert!(report["blockers"][feature].is_array(), "{path}: {report}");
        assert_eq!(report["semantic_complete"], false);
    }
}

#[test]
fn batch55_borrowed_result_layout_is_separate_from_flow_qualification() {
    for path in ["unsupported/borrowed_return_result.yv", "unsupported/vec_str_result.yv"] {
        let before = fixture_at(path, "batch53");
        let after = fixture_at(path, "batch55");
        assert!(before["blockers"]["result_borrow"].is_array(), "{path}: {before}");
        assert!(after["blockers"].as_object().unwrap().is_empty(), "{path}: {after}");
        assert_eq!(after["semantic_complete"], false);
        assert!(after["unknown"].as_array().unwrap().iter().any(|v| v == "flow_sensitive_selfhost_restrictions"));
    }
}

#[test]
fn standard_line_input_remains_a_blocker_after_composite_payloads_unlock() {
    let (code, report) = profile_at(&[("main.yv", r#"
use std/io
fn main() { while let line = tryRead() { println(line) } }
fn tryRead() -> ?String { return io.readLine() catch _ { return none } }
"#)], "batch55");
    assert_eq!(code, 0, "{report}");
    assert_eq!(report["blockers"].as_object().unwrap().keys().map(String::as_str).collect::<Vec<_>>(),
               vec!["io_read_line"], "{report}");
    assert_eq!(report["semantic_complete"], false);
}

#[test]
fn batch56_original_optional_result_programs_keep_historical_blockers() {
    for (file, before_features) in [
        ("run_optionals.yv", vec!["replace_swap", "take_general"]),
        ("run_results.yv", vec!["catch_expression"]),
        ("run_from_utf8.yv", vec!["catch_expression"]),
    ] {
        let relative = format!("../../compiler/tests/p0/{file}");
        let before = fixture_at(&relative, "batch55");
        let after = fixture_at(&relative, "batch56");
        assert_eq!(before["blockers"].as_object().unwrap().keys().map(String::as_str).collect::<Vec<_>>(),
                   before_features, "{file}: {before}");
        assert!(after["blockers"].as_object().unwrap().is_empty(), "{file}: {after}");
        assert_eq!(after["profile"], "selfhost-batch56-structural-v1");
        assert_eq!(after["semantic_complete"], false);
        assert_eq!(after["unknown"].as_array().unwrap().len(), 3);
    }
}

#[test]
fn batch56_place_updates_do_not_hide_map_borrow() {
    let report = fixture_at("../../compiler/tests/p0/run_fields.yv", "batch56");
    assert_eq!(report["blockers"].as_object().unwrap().keys().map(String::as_str).collect::<Vec<_>>(),
               vec!["map_borrow"], "{report}");
    assert_eq!(report["semantic_complete"], false);
}

#[test]
fn batch57_reference_and_map_profiles_preserve_the_batch56_snapshot() {
    for (path, feature) in [
        ("../../benchmarks/small-c-v1/mutref_scatter.yv", "references"),
        ("../../compiler/tests/p0/run_fields.yv", "map_borrow"),
        ("../../yavo-tests/check/T-G01.yv", "references"),
        ("../../yavo-tests/check/T-G03.yv", "references"),
    ] {
        let before = fixture_at(path, "batch56");
        let after = fixture_at(path, "batch57");
        assert!(before["blockers"][feature].is_array(), "{path}: {before}");
        assert!(after["blockers"].as_object().unwrap().is_empty(), "{path}: {after}");
        assert_eq!(after["profile"], "selfhost-batch57-structural-v1");
        assert_eq!(after["semantic_complete"], false);
        assert!(after["unknown"].as_array().unwrap().iter().any(|x| x == "flow_sensitive_selfhost_restrictions"));
    }
}

#[test]
fn batch57_readonly_reference_elements_use_the_recursive_container_model() {
    let source = [("main.yv", r#"
fn main() {
    let value = 7
    let r: &int = &value
    let values: Vec[&int] = [r]
    println(*values[0])
}
"#)];
    let (old_code, before) = profile_at(&source, "batch56");
    let (code, after) = profile_at(&source, "batch57");
    assert_eq!(old_code, 0, "{before}");
    assert_eq!(code, 0, "{after}");
    assert!(before["blockers"]["vec_general"].is_array(), "{before}");
    assert!(before["blockers"]["references"].is_array(), "{before}");
    assert!(after["blockers"].as_object().unwrap().is_empty(), "{after}");
    assert_eq!(after["semantic_complete"], false);
}

#[test]
fn batch57_references_do_not_hide_other_container_or_io_boundaries() {
    let report = fixture_at("unsupported/batch48_heap_copy_tuple_element.yv", "batch57");
    assert!(report["blockers"]["heap_general"].is_array(), "{report}");
    let (code, report) = profile_at(&[("main.yv", r#"
use std/io
fn main() { let line = io.readLine() catch _ { return } }
"#)], "batch57");
    assert_eq!(code, 0, "{report}");
    assert!(report["blockers"]["io_read_line"].is_array(), "{report}");
}

#[test]
fn batch58_generics_preserve_the_prior_profile_and_unknowns() {
    let sources = [("main.yv", r#"
struct Holder[T] { value: T }
fn identity[T: Copy](x: T) -> T { return x }
fn main() {
    let value = Holder[String]{value: "ok".toString()}
    println(value.value)
    println(identity[int](3))
}
"#)];
    let (before_code, before) = profile_at(&sources, "batch57");
    let (after_code, after) = profile_at(&sources, "batch58");
    assert_eq!((before_code, after_code), (0, 0));
    for name in ["generics", "generic_construction", "generic_expressions"] {
        assert!(before["blockers"].get(name).is_some(), "{before}");
        assert!(after["blockers"].get(name).is_none(), "{after}");
    }
    assert_eq!(after["profile"], "selfhost-batch58-structural-v1");
    assert_eq!(after["semantic_complete"], false);
    assert!(!after["unknown"].as_array().unwrap().is_empty());
}

#[test]
fn batch58_generics_keep_independent_container_boundaries() {
    let report = fixture_at("unsupported/batch48_heap_copy_tuple_element.yv", "batch58");
    assert!(report["blockers"]["heap_general"].is_array(), "{report}");
    assert_eq!(report["semantic_complete"], false);
}
