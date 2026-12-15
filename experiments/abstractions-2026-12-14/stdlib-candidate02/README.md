# Experimental standard library: convert + sync candidate

One external Yavo program imports convert, fmt, math, random, sync, and time.
It formats deterministic signed integers, sends owned strings through a
bounded Channel, reads a partial batch followed by close/drain and EOF,
parses the strings without allocation, then checks the timestamp/remainder
and gcd results. It also verifies positive hex overflow is not accepted.
Fake same-named files cannot redirect any public standard import.

From the repository root, with the locked seed (add `.exe` on Windows):

    python3 -B tools/seed/seed.py build --require-current --output build/seed
    python3 -B experiments/abstractions-2026-12-14/convert01/check.py build/seed/yavo
    python3 -B experiments/abstractions-2026-12-14/sync01/check.py build/seed/yavo
    python3 -B experiments/abstractions-2026-12-14/stdlib-candidate02/check.py build/seed/yavo

Linux additionally passes `--sanitize-cc gcc` to each check to instrument and
run the actual generated C under ASan and UBSan. The joint probe complements,
rather than replaces, each module's independent negative and runtime cases.
