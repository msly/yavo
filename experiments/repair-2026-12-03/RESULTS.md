# Live-participant repair rounds (2026-12-03)

Four fresh cold-start sub-agent sessions (`yavo-a` to `yavo-d`) each solved the fixed task set T01-T12
with the frozen compiler (seed compiler at commit 01614dc, `YAVO_ALLOC_CHECK=1`), the frozen cheatsheet
(`cheatsheet-used.md`) and the same specifications and public cases as round five. They worked only
through `tools/lab.pl` (read docs, write sources, build with at most 8 builds per task, run public
cases and self-tests, submit, seal). Hidden cases were run after all four were sealed, with
`experiments/coldstart-2026-11-22-r5/judge/evaluate.pl`; `check_evidence.py` found no errors
(4 runs, 96 source snapshots, 1232 case results).

| Measure | Result |
| --- | --- |
| Submissions | 48 (4 sessions x 12 tasks) |
| First build passed | 42/48 (42/44 without T06) |
| Final contract fully correct (public, hidden, structure) | 44/48; the 4 failures are all T06 |
| Builds in total | 59 (46 for the 44 non-T06 submissions, 13 for T06) |
| Repair rounds on non-T06 tasks | 2, each fixed in one round |

T06 needs `scope`/`spawn` (structured concurrency), which the self-hosted compiler does not accept yet; the
diagnostic names the construct but offers no equivalent form. Sessions `yavo-a`/`yavo-b` submitted a
sequential version (behavior correct, structure requirement not met, manual review: fail);
`yavo-c`/`yavo-d` submitted the threaded version as specified (does not compile).

Deviations: the launch prompt used an absolute `cwd`, which the tool refused, so `yavo-a`, `yavo-c` and
`yavo-d` stopped before any lab action until the `cwd` was corrected (their wall-clock times include the
wait and are not a metric); three sessions put two independent lab calls into one tool block once or twice.
Model identifiers and token usage are unavailable, so this round does not compare cost.

Committed here: tasks, participant brief, public cases, the lab driver and the small evidence files
(`evidence/summary.json`, `manual-review.json`, `evidence-check.json`, `compiler-config.json`, `frozen.json`).
The full result JSON, the per-case evaluation output and the session workspaces stay on the host and are
not committed. Write-up and the replay trend: `docs/agent-regression.md`.
