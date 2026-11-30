# Optional/Result contracts for batch56

The 13 focused sources are exact copies of the isolated preparation inputs: 6 accepted, 6 rejected and 1 shared U0001 boundary. The 2 original-source records preserve their original paths, bytes and accepted stage0 outputs; run_fields retains the separate Map.getMut boundary planned for batch57. The batch56 original execution manifest is maintained separately by the coordinating agent.

Stage0 reference receipt: stage0-contract.json, copied byte-for-byte; SHA256 b2150f2b991e3110186cf2c9513886330c2f01c2559d534436c35100c9565087. It records 15 checks, 8 accepted, 6 rejected, 1 reference boundary, 16 normal Debug/Release products and 2 drop-observer products. No reference compilation or execution was repeated while importing these files.

The candidate_verified fields remain false until a current candidate is measured. Reference rejection codes come from the saved diagnostics, including both E0102 errors in reject_overlap_and_replace_alias. The owning while-let drop observer requires all 3 markers: beforediscard=2, discardbody=1, afterdiscard=1. Normal products keep the unchanged runtime and allocation counter.

reference-contracts.json retains the original preparation manifest without rewriting any path or expectation. reference-sources/ retains byte-identical snapshots of the 2 originals; original execution uses the repository paths.
