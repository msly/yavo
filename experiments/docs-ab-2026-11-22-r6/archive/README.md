# Original prepared documentation checker

`agent_docs-073003d.py` is the byte-for-byte copy of `tools/ci/agent_docs.py`
from commit `073003dff72de36dfb9fd7b33afb774dea24eebc`.
Its SHA-256 is `52487f76ceebecb7daea47102ad5ff064555eaa844bf001d78a66c71023d2bc4`,
the unchanged digest in the original `prepared-manifest.json`.

The production checker was migrated to the selfhost compiler in `b4b37c3`.
The prepared experiment still binds the old checker as evidence of its original
documentation validation. `tools/ci/agent_eval_prepared.py` reconstructs all 94
original prepared inputs in an isolated directory and runs the original offline
verification there. It copies this archive to the checker's original relative
path only inside that directory. It does not replace the production checker,
update the original manifest, create a runtime freeze, or launch participants.
The source-free CI continues to validate the current guide with the current
checker separately.
