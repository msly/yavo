# Changelog

## Unreleased

These changes are proposed for **v0.7.0-rc.2**, not a published version.
See the [draft RC2 notes](docs/v0.7.0-rc.2-notes.md) and
[compatibility scope](docs/v0.7.0-compatibility.md).
The v0.7.0-rc.1 tag and unpublished draft remain unchanged; see the
[historical RC1 notes](docs/v0.7.0-rc.1-notes.md).

- Fix offline R6 preparation by mapping two historical guide paths to their
  existing frozen copies. The original manifest, digests and launch refusal
  are unchanged. See the [milestone guide](docs/m1-milestone.md) for migration,
the supported surface and the validation still required.

- Add a native project test command and a conservative, read-only
  formatter. Run `yavo check` separately for type checking.
- Add bounded streaming input, CSV reading and writing with opt-in
  header validation, and borrowed `strings.splitOnce`. The recoverable
  UTF-8 conversion transfers the original buffer only on success.
- Add JSON value and string tools, strict root-object field selection,
  URL component and ordered form-query tools, Base64 and RFC3339
  millisecond conversion.
- Provide typed, scoped loopback HTTP on top of TCP and bounded direct
  subprocess execution. Remove experimental duplicate high-level input
  and HTTP ownership APIs; see the migration notes.
- Add real CLI examples for CSV/NDJSON, search, process batches and
  binary pipelines. Add offline reference generation and persistent
  standard-library test fixtures.
- Improve selected ownership, comparison, import and inference
  diagnostics. Unpromoted inference, search scheduling, memory and URL
  experiments remain evidence, not supported interfaces. See the
  [experiment index](experiments/INDEX.md).

The [RC2 compatibility document](docs/v0.6.0-compatibility.md) remains
historical evidence and defines the proposed stable 0.6.x scope; a new
source feature or a passing Linux run does not widen that scope.
