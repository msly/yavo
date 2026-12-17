# YV-D8: loopback error ordering

> Historical evidence. The public snapshot does not contain private Git objects or old bundles. Exact before/after replay requires separately supplied original inputs; standalone fixtures and current checks do not. See the public experiment index.

Run from the repository root on Linux, with a self-hosted compiler that
includes the D7 imports, Python 3, Git, and GCC with ASan/UBSan:

```sh
python3 -B experiments/yv-d8-errors/loop-order/loopback_result.py /path/to/yavo
```

No downloads, external hosts, or fixed ports. The script reads the D7
source from local Git (`258ca3f`) and the D8 source from the checkout.
It checks their SHA256 values and verifies that the original golden
driver has not changed. Both versions use the same compiler and runtime.
Temporary files live under Python's temp directory (`TMPDIR` can override);
the build checks for 128 MiB of room above a 3 GiB free-space floor.
GCC runs generated C with ASan/UBSan and allocator accounting enabled.
LeakSanitizer is disabled; this is not a LeakSanitizer pass.

Each version runs the original 12 Linux CLI cases unchanged. A separate
instrumented copy then performs seven checks against **fixed** exit codes,
stdout and stderr, not just against the other version:

| Fixture | Expected result |
| --- | --- |
| normal | 0 and the decoded greeting |
| different target | 1, HTTP 404 |
| invalid target | 1, InvalidTarget despite the worker's accept timeout |
| injected close failure | 1, CloseFailed with offset 4 and OS code 7 |
| invalid target + close failure | 1, InvalidTarget, never CloseFailed |
| invalid JSON value after a multibyte UTF-8 key | 1, value at byte 19 in the body |
| injected invalid escape in a selected string | 1, escape at body byte 28 |

Every fixture requires exactly one server-return marker **before** exactly
one successful listener-close marker. The worker wrapper marks completion
of the real server routine. The close wrapper really closes the listener,
then optionally returns a synthetic error. The invalid target causes the
client to return early without connecting; the scoped server still has
to finish. The token fault is injected after selection because the normal
selector validates the whole document. Neither artificial error is claimed
as a failure naturally observed on the happy path.
