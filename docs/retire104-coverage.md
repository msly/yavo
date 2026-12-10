# Rust integration 原断言覆盖台账

固定来源：`82ed3252026e240abb584697727308b5bb95c954`。完整目录共 **180 个测试声明：179 个 Linux x86_64 默认测试 +1 个始终忽略的历史报告器**。`conformance()` 的 `cfg_attr` 位于 `#[test]` 与 `fn` 之间，不能用只匹配相邻两行的正则漏计。另保存 common 辅助文件身份。

JSON 台账逐函数保存原路径、文件 SHA-256、Git blob、声明 SHA-256、属性、不可变链接、具体门禁、断言和真实缺口。它记录迁移范围，不构成新 Full 或三平台通过声明。

## 当前映射状态

| 状态 | 函数数 | 含义 |
| --- | ---: | --- |
| explicit-contract-disposition | 14 | Original assertion is retained and an accepted current contract difference is stated. |
| historical-manual | 39 | Retired Rust implementation/experimental mechanism remains available only in immutable historical manual suite. |
| original-contract-implemented | 96 | Original source/program and identified original predicates have a concrete independent gate; execution qualification is separate. |
| predicate-preserving-reimplementation | 10 | Historical harness implementation is replaced; the original behavioral predicate is explicit. |
| predicates-implemented | 21 | Named original assertions are individually mapped to product gates; source normalization/fixture consolidation is not asserted to be byte-identical original replay. |

## 实现与执行资格

当前 180 个声明均具有具体 consumer 或显式历史处置，未完成的原断言 consumer 缺口为 0。原生执行资格由各门 producer、归档纯读取器及同一 Full 回执的环境证明共同确认；最新本机与三平台执行状态见 [retire104 交付记录](rust-retirement104.md)。本台账只记录断言映射，中断的开发记录保留原状态。

## 逐文件映射

### alloc_check.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `no_leaks_or_double_drops_debug` | original-contract-implemented | `tools/ci/p0_native.py`, `tools/ci/p0_native_receipt.py`；All original 50 run inputs, exact stdout/stderr and successful exits. Actual ordinary build mode and -DYV_ALLOC_CHECK witnessed in the real Zig argv; no leak/double-drop diagnostics; 2 frontends, original Debug/Release. |
| `no_leaks_or_double_drops_release` | original-contract-implemented | `tools/ci/p0_native.py`, `tools/ci/p0_native_receipt.py`；All original 50 run inputs, exact stdout/stderr and successful exits. Actual ordinary build mode and -DYV_ALLOC_CHECK witnessed in the real Zig argv; no leak/double-drop diagnostics; 2 frontends, original Debug/Release. |

### arena.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `arena_views_keep_external_sources_and_mutable_receivers_keep_real_owners` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `arena_rejects_alias_escape_bad_payload_and_resource_operations` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `guard_default_parameters_cannot_gain_exclusive_arena_or_vec_access` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `foreign_ids_panic_for_all_queries_in_both_modes` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Five original foreign-ID methods, Debug/Release, exact P-ARENA-ID exit101 and original 5:13 location. |
| `arena_runtime_identity_generation_bounds_and_thread_uniqueness` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Original arena_runtime.c five modes, Debug/Release; concurrency/bounds success and identity/capacity/generation exact P-CAPACITY. |
| `arena_allocation_effects_include_element_destructors` | original-contract-implemented | `tools/ci/selfhost_allocations.py`；Original Arena resource source, six queries empty/add/read/remove/destroy/discarded, exact status and has_unknown=false. |

### borrow_provenance.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `local_or_temporary_views_cannot_escape_any_supported_control_flow_form` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `nested_borrow_carrying_values_and_wrong_parameters_retain_all_sources` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `supported_parameter_aliases_and_owned_results_execute_without_false_rejections` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `unreachable_or_diverging_arms_do_not_invent_result_origins` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `branch_cleanup_rejects_expired_views_even_for_immediate_consumers` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `mutating_builtins_keep_previous_value_sources` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `syntax_and_storage_boundaries_are_not_counted_as_borrow_escape_checks` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `by_value_parameter_slots_cannot_escape_through_names_carriers_or_calls` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `caller_places_heap_contents_and_statement_local_addresses_remain_valid` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |

### build_cache.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `runtime_pch_header_is_immutable_across_concurrent_misses` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `runtime_pch_header_recreation_invalidates_old_pch_before_readers` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `runtime_pch_is_reused_across_code_edits_and_matches_direct_build` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `runtime_pch_separates_target_mode_and_instrumentation` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `corrupted_runtime_pch_is_rebuilt_before_use` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `runtime_pch_cache_has_bounded_lru_entries` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `second_build_hits_and_produces_identical_binary` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Miss→Hit on same output; binary and identity unchanged, backend invocation skipped. |
| `key_covers_code_mode_target_and_alloc_check` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Original one/two sources, Debug/Release/ALLOC/source keys distinct Miss; actual explicit aarch64 target artifact. |
| `moved_source_lines_rebuild_so_panic_locations_stay_true` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Original panic source and inserted comment invalidate; exact runtime position main.yv2→3. |
| `module_change_invalidates_entry_build` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Original main/maths bytes, Miss→Hit→Miss after dependency edit, exact2 output. |
| `corrupted_entry_is_rebuilt_and_healed` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；corrupt_output/corrupt_record rebuild; healed next Hit; deleted artifact is Miss. |
| `concurrent_builds_publish_one_consistent_entry` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `macho_cache_misses_and_pch_paths_produce_identical_signed_bytes` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `failed_backend_cleans_writer_storage_and_preserves_existing_output` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Real backend failure, writer temporary cleanup, retained C export and observed binary effect. |
| `eviction_bounds_the_number_of_entries` | historical-manual | `.github/workflows/rust-reference.yml`, `docs/execution104-reference-disposition.md`；Original assertions retained for manual historical execution. |
| `bypass_paths_leave_no_cache` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Bypass/no cache directory and unavailable cache path still build and run successfully. |
| `stack_overflow_is_a_panic_and_keeps_buffered_output` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Original source, exact before stdout, P-STACK/101/:0:0 stack overflow, native and ordinary run. |
| `run_reports_a_program_killed_by_a_signal` | explicit-contract-disposition | `tools/ci/execution_retirement.py`, `tools/ci/selfhost_cache.py`, `docs/execution104-reference-disposition.md`；Original spin with child-only CPU1s limit, real SIGXCPU; driver returns152. |

### collections.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `stored_comparator_and_capture_cleanup_remain_unknown` | original-contract-implemented | `tools/ci/selfhost_allocations.py`, `tools/ci/allocations104.json`；Exact original allocation helper schema/subject/sourceSHA/operations/source-preservation plus each frozen query/status/tree predicate. |

### conformance.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `conformance` | original-contract-implemented | `tools/ci/spec_retirement.py`, `tools/ci/spec_retirement_receipt.py`；All129 original MANIFEST cases:86check/7fix/32run/4report,124historical baseline cases plus2 explicitly superseded repair cases and3 profile-dependent unsupported cases. Both qualified frontends; ordinary Debug/Release runtime matrix, raw metadata/outcome validation and separate actual sanitizer capability evidence. |
| `timeout_metadata_accepts_numbers_and_strings_and_rejects_invalid_limits` | predicate-preserving-reimplementation | `tools/ci/spec_retirement_test.py`；Original metadata, outcome, lexical-string or baseline predicate has an independent Python negative control, identified by case_ids; sixteen focused spec controls passed in the integrated development check. |
| `fixed_source_comparison_uses_lexical_strings_and_interpolations` | predicate-preserving-reimplementation | `tools/ci/spec_retirement_test.py`；Original metadata, outcome, lexical-string or baseline predicate has an independent Python negative control, identified by case_ids; sixteen focused spec controls passed in the integrated development check. |
| `baseline_update_cannot_erase_a_regression` | predicate-preserving-reimplementation | `tools/ci/spec_retirement_test.py`；Original metadata, outcome, lexical-string or baseline predicate has an independent Python negative control, identified by case_ids; sixteen focused spec controls passed in the integrated development check. |
| `runtime_deadline_is_enforced_separately_from_the_build` | original-contract-implemented | `tools/ci/execution_retirement.py`, `tools/ci/execution_retirement_receipt.py`；Original infinite-loop source built independently then100ms execution deadline/cleanup<3s. |
| `allowed_outcomes_reject_wrong_exits_extra_output_and_sanitizer_diagnostics` | predicate-preserving-reimplementation | `tools/ci/spec_retirement_test.py`；Original metadata, outcome, lexical-string or baseline predicate has an independent Python negative control, identified by case_ids; sixteen focused spec controls passed in the integrated development check. |
| `raw_argument_and_fault_metadata_are_validated_without_lossy_decoding` | predicate-preserving-reimplementation | `tools/ci/spec_retirement_test.py`；Original metadata, outcome, lexical-string or baseline predicate has an independent Python negative control, identified by case_ids; sixteen focused spec controls passed in the integrated development check. |
| `fault_injection_starts_after_startup_and_can_select_a_later_allocation` | original-contract-implemented | `tools/ci/execution_retirement.py`, `tools/ci/execution_retirement_receipt.py`；Original source and fault_alloc.h, Debug/Release N1/N2 P-OOM at original output boundaries, N0/N3 normal; Unicode startup argv does not consume main allocation counter. |
| `invalid_native_argument_stops_before_user_main` | original-contract-implemented | `tools/ci/execution_retirement.py`, `tools/ci/execution_retirement_receipt.py`；Original source with native66ff argv: no user output, nonzero startup UTF8 single line; normal argv control. |

### fix.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `dry_run_and_apply_preserve_utf8_crlf_comments_and_are_idempotent` | predicates-implemented | `tools/ci/selfhost_fix.py`；dry-run unchanged; exact UTF8/CRLF/comment edit; automatic==applied, second fix unchanged. |
| `fresh_names_avoid_later_bindings_and_function_calls_without_cross_function_pollution` | predicates-implemented | `tools/ci/selfhost_fix.py`；fresh identifiers avoid later lexical binding/function-call capture and remain function-local; successful recheck. |
| `unused_owned_values_and_catch_errors_keep_their_destruction_times` | predicates-implemented | `tools/ci/selfhost_fix.py`；before/after ordinary Debug/Release+ALLOC; exact fallback/drop error/7/body/drop local trace; exactly two renames. |
| `renaming_a_parameter_named_static_preserves_the_static_return_contract` | predicates-implemented | `tools/ci/selfhost_fix.py`；only parameter static→_static; return of static remains unchanged. |
| `a_shadowed_take_function_is_not_advertised_as_builtin_field_replacement` | predicates-implemented | `tools/ci/selfhost_fix.py`；only borrow/clone candidates, no take, no automatic write, source unchanged. |
| `distinct_source_contract_candidates_have_stable_patch_addresses` | predicates-implemented | `tools/ci/selfhost_fix.py`；multiple add-of candidates; distinct stable patch IDs and identical check/fix proposals; source unchanged. |
| `writes_and_interpolation_reads_are_not_renamed_as_unused` | predicates-implemented | `tools/ci/selfhost_fix.py`；compound write and interpolation use prohibit unused-variable rename; source unchanged. |
| `receiver_reads_in_arguments_compile_without_splitting` | predicates-implemented | `tools/ci/selfhost_fix.py`；original if-false/while receiver source; fix unchanged and actual native output4 in both modes withALLOC. |
| `side_effecting_conditional_and_unsupported_receivers_are_never_automatically_hoisted` | predicates-implemented | `tools/ci/selfhost_fix.py`；three original sources: no automatic/applied edits and unchanged bytes. |
| `an_unrelated_error_prevents_a_partial_automatic_write` | predicates-implemented | `tools/ci/selfhost_fix.py`；W0001 plus unrelated error must not trigger partial source write; automatic/applied empty. |
| `imports_used_only_by_uninstantiated_generics_survive_fix_and_later_instantiation` | explicit-contract-disposition | `tools/ci/selfhost_fix.py`；three original generic programs keep imports/source/no edits; later actual instantiation must check successfully. |
| `import_repairs_preserve_used_modules_comments_and_reject_name_guessing` | predicates-implemented | `tools/ci/selfhost_fix.py`；exact module edits and comments/strings, second pass idempotent; unknown name cannot be guessed. |
| `check_json_exposes_actionable_fixes_without_writing_the_source` | predicates-implemented | `tools/ci/selfhost_fix.py`；original nested pop source: E0403 line3 primary object, exactly one hoist-argument candidate/recheckpassed, source unchanged. |

### fs_create_new.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `creates_utf8_and_nul_text_and_cleans_up_error_paths` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；exclusive-create/replace/repeat/empty/directory/missing/nul; exact file bytes and failure cleanup |
| `existing_source_and_aliases_are_preserved` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；source/dot/dotdot/hard/symbolic/dangling/parent aliases preserve original source and link identities |
| `concurrent_creators_have_exactly_one_winner` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；eight actual concurrent creators, exactly one ok, exact winner content |

### generic_instances.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `late_inline_cycles_are_rejected_in_signatures_and_bodies` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `early_layout_and_same_key_function_recursion_keep_their_contracts` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `finite_nested_owned_instances_and_pointer_recursion_execute` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `late_recursive_owned_instances_match_early_move_and_copy_rules` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `recursive_argument_bounds_wait_for_completed_properties_and_report_once` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `recursive_owned_late_layouts_preserve_synthetic_enums_and_cleanup` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |

### harness.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `subprocess_fixture` | predicate-preserving-reimplementation | `tools/ci/execution_retirement.py`, `tools/ci/csv_support.py`, `tools/ci/windows_support.py`；Independent fixed harness_probe.py replaces Rust test-executable child modes; exact large/sleep/exit/input behavior. |
| `capture_drains_both_pipes_while_the_program_runs` | predicate-preserving-reimplementation | `tools/ci/execution_retirement.py`, `tools/ci/csv_support.py`, `tools/ci/windows_support.py`；Exact O×2MiB/E×2MiB streams; replacement executor captures into regular files. |
| `capture_has_a_deadline_and_preserves_unsuccessful_exit_status` | predicate-preserving-reimplementation | `tools/ci/execution_retirement.py`, `tools/ci/csv_support.py`, `tools/ci/windows_support.py`；100ms deadline against5s sleeper, cleanup<3s, unsuccessful exit17 preserved. |
| `capture_stdio_preserves_redirected_output_and_file_input` | predicate-preserving-reimplementation | `tools/ci/execution_retirement.py`, `tools/ci/csv_support.py`, `tools/ci/windows_support.py`；Real file stdin and explicit exclusive stdout redirect; output/stderr exact. |
| `timeout_kills_descendants_even_after_the_parent_has_exited` | predicate-preserving-reimplementation | `tools/ci/execution_retirement.py`, `tools/ci/csv_support.py`, `tools/ci/windows_support.py`；Original POSIX shell200ms control plus real two-level descendants and output quiescence; Windows Job lifetime control. |
| `verifier_rebuilds_checkout_sources_and_checks_success_for_both_arms` | historical-manual | `.github/workflows/rust-reference.yml`；Original coldstart-2026-11-20 experimental verify.sh dual Rust/Yavo-arm protocol and its negative controls. |
| `verifier_rejects_wrong_exit_streams_and_build_failures` | historical-manual | `.github/workflows/rust-reference.yml`；Original coldstart-2026-11-20 experimental verify.sh dual Rust/Yavo-arm protocol and its negative controls. |
| `verifier_timeout_is_a_failure_and_kills_the_program_tree` | historical-manual | `.github/workflows/rust-reference.yml`；Original coldstart-2026-11-20 experimental verify.sh dual Rust/Yavo-arm protocol and its negative controls. |

### index_assignment.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `moving_the_assignment_value_precedes_all_target_uses` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `assignment_views_survive_target_evaluation` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `coercions_and_borrowed_descriptors_are_kept_without_extra_moves` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `target_signatures_and_indices_run_once_after_the_value` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `generic_target_preparation_preserves_definition_diagnostics` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `match_bound_reference_targets_keep_their_contextual_type` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |

### modules.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `public_types_generics_interfaces_and_borrowed_returns_work_across_files` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `arena_graphs_and_thread_transfers_preserve_identity_across_modules` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `private_missing_and_transitively_unimported_symbols_are_not_visible` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `imported_modules_cannot_implicitly_reach_entry_functions_or_types` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `standard_imports_are_local_to_each_file_and_duplicates_across_files_are_valid` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `cycles_preserve_file_local_helpers_and_duplicate_declarations_are_rejected` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `qualified_types_disambiguate_equal_exported_names` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `module_aliases_can_be_shadowed_by_locals_and_closure_parameters` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `files_cannot_complete_each_others_comments_or_strings` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `reserved_builtin_declarations_are_rejected_before_module_name_mangling` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `diagnostics_keep_utf8_byte_offsets_and_local_file_coordinates` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `runtime_panics_report_the_imported_file_and_its_local_line` | original-contract-implemented | `tools/ci/selfhost_modulelinks.py`；Exact original imported assertion source, Debug/Release,101/empty stdout/exact module path:2:5 P-ASSERT. |
| `allocation_reports_bind_dependencies_and_use_local_byte_ranges` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `verify_records_and_replays_the_complete_immutable_project_snapshot` | original-contract-implemented | `tools/ci/selfhost_verify.py`；Original lib answer7 snapshot; mutate original to8, old snapshot still runs7 in both modes; project/dependency hashes change, entry hash and old report/snapshots remain unchanged. |
| `multifile_fix_reports_unsupported_and_does_not_write_any_source` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `allocation_queries_require_full_paths_when_module_leaf_names_are_ambiguous` | original-contract-implemented | `tools/ci/module_originals.py`, `tools/ci/selfhost_modulelinks.py`；Exact original module bytes in modules104; predicates follow the original test including code, UTF8 offsets, source counts, project hashes or output as applicable. Run programs retain Debug/Release and allocation checks; pure replay checks the raw commands and retained sources. |
| `symlink_module_aliases_are_rejected_before_snapshotting` | original-contract-implemented | `tools/ci/selfhost_modulelinks.py`；Original alias fixture rejected U0001 before source snapshot; POSIX mandatory, Windows privilege1314 explicitly recorded. |

### mutref_returns.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `returned_references_support_index_fields_forwarding_moves_and_rebinding` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `complex_receiver_runs_once_before_argument_and_owned_results_drop` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `returned_map_receiver_borrows_the_map_instead_of_the_hidden_descriptor` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `return_and_alias_violations_are_rejected_semantically` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `complex_receiver_fix_remains_candidate_only_and_changes_order_explicitly` | original-contract-implemented | `tools/ci/selfhost_fix.py`；Original fix leaves source unchanged/automatic empty; hoist-argument candidate only/recheckpassed; apply byte edits, ordinary Debug/Release+ALLOC, exact argument then receiver then2. Concrete consumer function: complex_receiver_evidence. |
| `frozen_complex_receiver_case_reports_one_conflict` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |

### p0.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `p0_programs_debug` | explicit-contract-disposition | `tools/ci/p0_native.py`, `tools/ci/p0_native_receipt.py`, `tools/ci/p0_native_diagnostics.py`, `tools/ci/p0_native_contract.json`, `tools/ci/p0_native_reference/manifest.json`, `docs/P0_NATIVE_104.md`；All113 original source bytes and complete original ERROR/WARNING code+line:column multisets retained and independently rederived from original headers; exact accepted vectors checked through both qualified frontends. 50 normal and15 panic original programs built by ordinary driver in this original mode with actual lockedZig/ALLOC witness; original stdout, panic101/category/position, C consistency and native artifacts verified. 40 multi-error sources have explicit first-error projections.22 source-specific established diagnostic/position/warning differences derive from independently executed qualified Full103 raw output; errors_box restores original Rust E0102@22:23 and separately retains its previously accepted empty warning vector. No candidate output defines expectations. |
| `p0_programs_release` | explicit-contract-disposition | `tools/ci/p0_native.py`, `tools/ci/p0_native_receipt.py`, `tools/ci/p0_native_diagnostics.py`, `tools/ci/p0_native_contract.json`, `tools/ci/p0_native_reference/manifest.json`, `docs/P0_NATIVE_104.md`；All113 original source bytes and complete original ERROR/WARNING code+line:column multisets retained and independently rederived from original headers; exact accepted vectors checked through both qualified frontends. 50 normal and15 panic original programs built by ordinary driver in this original mode with actual lockedZig/ALLOC witness; original stdout, panic101/category/position, C consistency and native artifacts verified. 40 multi-error sources have explicit first-error projections.22 source-specific established diagnostic/position/warning differences derive from independently executed qualified Full103 raw output; errors_box restores original Rust E0102@22:23 and separately retains its previously accepted empty warning vector. No candidate output defines expectations. |
| `conformance_report` | historical-manual | `.github/workflows/rust-reference.yml`；Always-ignored historical P0 progress reporter; accepted run cases must execute correctly, other language cases are reported outside P0. |

### p0_regressions.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `c_compiler_diagnostics_are_visible_on_success_and_failure` | explicit-contract-disposition | `tools/ci/selfhost_driver.py`；driverjson81 preserves valid frontend JSON while forwarding both backend streams once to stderr on real controlled backend execution. Backend failure code4 and success code0 are preserved. |
| `buffered_stdout_failure_is_not_success` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Original buffered stdout source; read-only output descriptor causes101/P-SYSTEM. |
| `direct_stdout_failure_is_not_success` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Original 9000-byte direct output source; read-only stdout causes101/P-SYSTEM. |
| `stdout_flush_before_stderr_detects_failure` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Original buffered print followed by stderr; stdout failure detected before later output. |
| `stderr_failure_terminates_without_recursive_reporting` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Read-only stderr preserves before stdout and101; simultaneous stdout/stderr failures terminate101. |
| `full_device_failure_is_not_success` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Linux original /dev/full ENOSPC failure,101/P-SYSTEM; raw device precondition recorded. |
| `runtime_retries_eintr_and_partial_writes_but_rejects_zero_writes` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；POSIX original controlled_write C, exact successful ok output after EINTR/partial writes; zero write101/P-SYSTEM. |

### runtime_io_concurrency.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `flushes_and_fatal_paths_respect_output_lock_and_are_reentrant` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；Original C probe eight modes in Debug/Release, original fatal/lock/reentrancy assertions. |
| `concurrent_stdin_consumers_and_writers_preserve_every_record` | original-contract-implemented | `tools/ci/runtime_retirement.py`, `tools/ci/runtime_retirement_receipt.py`；2048 UTF8/CRLF records, empty record and 70k long record plus800 output records; exact complete output multiset, both frontends and modes. |

### selfhost_blockers.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `user_panic_function_does_not_supply_a_missing_return` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `local_and_parameter_shadowing_do_not_create_exits` | explicit-contract-disposition | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `shadowed_panic_cannot_end_a_catch_or_match_value_block` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `a_returning_panic_keeps_moved_values_in_branch_merges` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `builtin_panic_and_os_exit_still_terminate_all_supported_contexts` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `later_local_declarations_do_not_change_an_earlier_builtin_call` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |
| `typed_empty_vectors_follow_the_builtin_constructor_contract` | original-contract-implemented | `tools/ci/semantic_retirement.py`, `tools/ci/semantic_retirement_receipt.py`；Frozen original source/literal-loop expansions; exact per-case original predicates in semantic104/manifest.json. Both qualified frontends; original native Debug/Release and actual allocation backend witness wherever the original test runs a program. |

### stdlib_io.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `read_all_and_utf8_errors` | original-contract-implemented | `tools/ci/execution_retirement.py`, `tools/ci/execution_retirement_receipt.py`；Exact READ_ALL, original word counts and invalidUTF8 offset3/exit1. |
| `read_line_strips_newlines_and_reports_bad_lines` | original-contract-implemented | `tools/ci/execution_retirement.py`, `tools/ci/execution_retirement_receipt.py`；Exact READ_LINE, CRLF/spaces/empty/no-final-newline plus invalid second line offset0, remaining input not emitted. |
| `files_round_trip_and_errors` | original-contract-implemented | `tools/ci/execution_retirement.py`, `tools/ci/execution_retirement_receipt.py`；Exact FILES, actual roundtrip bytes, missing fileIo and truncatedUTF8 offset3. |
| `args_are_utf8_or_the_program_does_not_start` | original-contract-implemented | `tools/ci/execution_retirement.py`, `tools/ci/execution_retirement_receipt.py`；Exact ARGS, one/two words/é; POSIX raw fe with ok rejected beforemain exit2. |

### subset_features.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `inventories_later_functions_and_uninstantiated_generic_bodies` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `loads_modules_and_distinguishes_equal_entry_bytes_with_different_dependencies` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `comments_and_strings_are_not_features` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `supported_numeric_helpers_and_set_construction_are_not_blockers` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `detects_patterns_beyond_first_unsupported_declaration` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `standard_error_match_is_not_classified_as_user_enum_match` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `rejected_stage0_input_cannot_be_a_complete_profile` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `supported_system_apis_are_not_missing_capabilities` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `standard_error_container_boundaries_are_detected` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `collection_method_boundaries_survive_typed_lowering` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `heap_comparator_call_is_not_treated_as_supported_pure_expression` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch53_patterns_remove_only_delivered_structural_flags` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch53_keeps_unsupported_payload_layout_and_optional_composition` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch53_does_not_certify_flow_sensitive_match_views` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch54_reclassified_match_views_are_rejected_before_profiling` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch55_composite_layouts_keep_legacy_blockers_and_incomplete_semantics` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch55_preserves_unimplemented_reference_and_collection_boundaries` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch55_borrowed_result_layout_is_separate_from_flow_qualification` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `standard_line_input_remains_a_blocker_after_composite_payloads_unlock` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch56_original_optional_result_programs_keep_historical_blockers` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch56_place_updates_do_not_hide_map_borrow` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch57_reference_and_map_profiles_preserve_the_batch56_snapshot` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch57_readonly_reference_elements_use_the_recursive_container_model` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch57_references_do_not_hide_other_container_or_io_boundaries` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch58_generics_preserve_the_prior_profile_and_unknowns` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |
| `batch58_generics_keep_independent_container_boundaries` | historical-manual | `.github/workflows/rust-reference.yml`；Original Rust subset-profile inventory/classification and historical batch capability snapshot. |

### system.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `environment_preserves_missing_empty_unicode_and_native_errors` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；env missing/empty/Unicode/equals, malformed names/NUL, POSIX invalidUTF8 and exact host |
| `temporary_directories_are_atomic_unique_and_only_explicitly_removed` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；eight actual creators, distinct prefixes/parents, private mode, nonrecursive remove/error preservation |
| `identity_follows_aliases_and_distinguishes_missing_from_failures` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；same/self/hard/ordinary-distinct/missing/not-directory/symbolic/cycle, exact false versus Io |
| `process_argv_stdio_status_and_launch_errors_are_distinct` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；raw UTF8 argv edge cases, stdout/stderr routing, exit37/127/native signal or wide Windows code, NUL/missing/noPATH/stdin |
| `concurrent_process_launch_does_not_hold_a_global_wait_lock` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；original concurrent source and C helper, fast-child before slow-child then joined |
| `system_signatures_keep_borrows_until_all_arguments_are_evaluated` | original-contract-implemented | `tools/ci/filesystem_retirement.py`, `tools/ci/filesystem_retirement_receipt.py`；five original rejected snippets: E0010/E0012/E0001 and two E0102, both frontends |

### targets.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `every_target_produces_the_right_binary_format` | original-contract-implemented | `tools/ci/target_retirement.py`, `tools/ci/selfhost_buildtarget.py`, `tools/ci/selfhost_runtarget.py`；arith original input ×six Release targets; executable format/architecture and no Linux dynamic loader |
| `host_runnable_target_runs_correctly` | original-contract-implemented | `tools/ci/target_retirement.py`, `tools/ci/selfhost_buildtarget.py`, `tools/ci/selfhost_runtarget.py`；original arithmetic explicit host-target run in Debug; exact header stdout and zero exit |
| `collections_and_mutable_returns_compile_for_all_targets` | original-contract-implemented | `tools/ci/target_retirement.py`, `tools/ci/selfhost_buildtarget.py`, `tools/ci/selfhost_runtarget.py`；original run_collection_returns ×six Release targets; host output preserved |
| `modules_compile_for_all_targets` | original-contract-implemented | `tools/ci/target_retirement.py`, `tools/ci/selfhost_buildtarget.py`, `tools/ci/selfhost_runtarget.py`；original basic and arena module trees ×six Release targets; host outputs preserved |
| `arena_identity_and_graphs_compile_for_all_targets` | original-contract-implemented | `tools/ci/target_retirement.py`, `tools/ci/selfhost_buildtarget.py`, `tools/ci/selfhost_runtarget.py`；original run_arena ×six Release targets; host output, static Linux format and empty stderr |
| `target_errors_and_default_output_name` | original-contract-implemented | `tools/ci/target_retirement.py`, `tools/ci/selfhost_buildtarget.py`, `tools/ci/selfhost_runtarget.py`；buildtarget84/runtarget85 unknown/foreign-target usage; exact original target override exit3 and default run_arith.exe proven by target_retirement |

### verify.rs

| 原函数 | 状态 | 具体门禁 / 判据 |
| --- | --- | --- |
| `allocation_queries_distinguish_scalars_known_allocation_and_dynamic_unknown` | original-contract-implemented | `tools/ci/selfhost_allocations.py`, `tools/ci/allocations104.json`；Exact original allocation helper schema/subject/sourceSHA/operations/source-preservation plus each frozen query/status/tree predicate. |
| `known_allocation_dominates_unknown_without_erasing_the_unknown_operation` | original-contract-implemented | `tools/ci/selfhost_allocations.py`, `tools/ci/allocations104.json`；Exact original allocation helper schema/subject/sourceSHA/operations/source-preservation plus each frozen query/status/tree predicate. |
| `argument_allocations_are_separate_from_the_called_functions_effect` | original-contract-implemented | `tools/ci/selfhost_allocations.py`, `tools/ci/allocations104.json`；Exact original allocation helper schema/subject/sourceSHA/operations/source-preservation plus each frozen query/status/tree predicate. |
| `allocation_analysis_follows_user_methods_and_implicit_destructors` | original-contract-implemented | `tools/ci/selfhost_allocations.py`, `tools/ci/allocations104.json`；Exact original allocation helper schema/subject/sourceSHA/operations/source-preservation plus each frozen query/status/tree predicate. |
| `allocation_analysis_includes_cleanup_of_a_partially_constructed_aggregate` | original-contract-implemented | `tools/ci/selfhost_allocations.py`, `tools/ci/allocations104.json`；Exact original allocation helper schema/subject/sourceSHA/operations/source-preservation plus each frozen query/status/tree predicate. |
| `uninstantiated_generic_body_is_unknown_instead_of_empty_no_alloc` | original-contract-implemented | `tools/ci/selfhost_allocations.py`, `tools/ci/allocations104.json`；Exact original allocation helper schema/subject/sourceSHA/operations/source-preservation plus each frozen query/status/tree predicate. |
| `native_verification_runs_the_built_artifact_and_preserves_exact_evidence` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Original hello中文CRLF program/data and ordinary native report; source/dependencies/toolchain identities, exact streams/exit/artifact/target/runner, audit trust scope, three optional unrequested null products. |
| `panic_timeout_and_output_mismatch_cannot_be_reported_as_passed_tests` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Panic101, timeoutnull and output-mismatch0; build passed; mutually exact status/timed_out/exit; overall failed. |
| `truncated_stdout_cannot_equal_an_expected_prefix` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；4MiB retained prefix,4MiB+1024 full size/hash, truncated=true, matches=null, exit0 and failed status. |
| `compiler_errors_leave_build_and_execution_unperformed` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Frontend failed; build/tests not_run with null artifact and runner. |
| `verify_rejects_claimed_runners_and_unbounded_timeouts` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Claimed runner and invalid numeric/zero/overflow bounds reject usage2. |
| `no_run_restricts_execution_without_claiming_a_test_pass` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Actual successful build/hash; tests not_run/runnernull; filesystem marker absent. |
| `cross_builds_do_not_claim_execution_on_an_unavailable_platform` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Actual foreign magic/buildtarget; host identity differs; tests not_run/runnernull/artifact bound to build. |
| `verify_rejects_the_development_compiler_override_without_running_it` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Real executable positive marker followed by refused YAVO_CC without marker; toolchain/build unsupported and not_verified. |
| `sanitizer_profiles_are_separate_and_never_supply_windows_execution_evidence` | predicates-implemented | `tools/ci/selfhost_verify.py`, `tools/ci/selfhost_verify_sanitizers.py`；Distinct ASan/UBSan andTSan profiles/native targets, exact per-tool defect probe inventory; unsupported cannot fabricate build; Windows cross binary cannot supply native execution. |

## 口径与历史处置

- Full 2241 份语义夹具与原129项规范MANIFEST是两个独立集合，不能互相替代。
- `p0_programs_debug/release` 的113份原稿保留完整Rust诊断向量，并明确执行逐源 accepted 合同：40份首错投影、22份既有诊断处分及1份Box警告处分存在重叠，不能相加；15个panic通过普通驱动双模式运行。详见`docs/P0_NATIVE_104.md`。
- 旧PCH、共享缓存、LRU、同输出并发写和已删产物恢复由cache100明确替代。缓存原断言和各项处置见`docs/execution104-reference-disposition.md`。
- blockers03/04仅投影为恰好首个E0001，保留原E0001+E0013；未给其他程序放宽多诊断。
- 原三份generic-import W0003前提按既定fix89规则历史化；保留源/import不变及后续真实实例化。
- 26个subset_features和3个coldstart verifier辅助协议为旧Rust/实验工具，在手动历史checkout运行；不计当前产品默认覆盖。
- 原P0 ignored conformance_report只是历史进度报告器，不是主conformance()完整规范消费。
- 所有正式完成判断必须绑定最后一次完整无Rust Full和各门禁原始证据；本账的 implemented 状态不表示CI全绿。
