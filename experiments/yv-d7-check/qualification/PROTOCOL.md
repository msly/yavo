# D7 no-cache check: frozen comparison, Linux x86-64

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

* Both candidate and baseline check the same **unmodified a146b90** inputs.
  Keep that tree separate from an optimized compiler's own source checkout.
  No staged std copies: public std/args is loaded from the normal compiler
  image, just like std/http → std/httpframe. Record C and JSON identities.
* Per CLI (yv-search and process-batch), 24 interleaved rounds, 7 fresh
  checks per arm per round. Arms: anchor = D6 compiler with D5 sources at
  75bac54, base = D6 compiler with D6 sources, new = optimized compiler with
  D6 sources. All six permutations in a balanced cycle, repeated four times.
  The anchor tests whether the D6 increase repeats **here**, not an
  acceptance criterion for the optimization.
* Additional unchanged targets: loopback-json with nested std imports
  (12 alternating AB/BA pairs, 5 fresh checks/arm), and the compiler's own
  selfhost/main.yv including shared transitive imports and embedded source
  (12 alternating AB/BA pairs, 1 fresh check/arm). These two are non-regression
  guards. Never pool across workloads or count individual launches within
  a block as independent rounds.
* Pin the launcher and its children to one allowed logical CPU (2 on this host).
  Warm each arm first, then include every round. No compiler builds or other
  scheduled tests during measurement. Same seed build flags on both arms:
  pinned Zig 0.17.1 cc, -std=c17 -fno-strict-aliasing -DYV_ALLOC_CHECK -O2
  -s -mcpu=baseline. Time complete command wall duration incl. process
  creation/wait and all frontend checks. Direct stdout/stderr to /dev/null,
  enforce status, disable cache. Report median and median absolute deviation
  (MAD) of block means, paired median **new/base ratios**, and win counts.
* Before looking at a candidate: BOTH CLIs must each achieve a median paired
  ratio <= 0.97 **and** at least 17/24 strictly faster blocks; each larger
  workload must have median paired ratio <= 1.03. No weighted score, outlier
  removal or selecting the best repetition. Same diagnostic, emitted C and
  application behavior or no merge. At most two candidate rounds. Compare
  new/anchor separately; improvement over D6 need not imply D5 parity.
* An isolated sweep is not a claim of cross-machine or cold-storage speed.
