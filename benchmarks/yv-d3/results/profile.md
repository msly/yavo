# Why four workers lost on the small-file corpus

**The biggest newly observed work is the per-file synchronization protocol.**
On the original host, the two clean 4096-file blocks were 8.4% and 7.7% slower
by wall-time median with 4 jobs. The paired median increases in aggregate
system CPU were 101.84 and 98.99 ms (higher in all 12 pairs), against increases
of 33.39 and 39.19 ms in user CPU. CPU time sums over threads; it is not wall time.

To distinguish extra operations from extra file traffic, we replayed the same
37,216-byte Release executable (SHA-256 0e5126806e07172a16c6f7259c2820bb056377015832ef0fa639af9c46e33074)
on an isolated second Linux x86-64 host with the frozen 4,096 × 8 KiB corpus.
No cloud timings were collected. We counted imported libc calls with an
LD_PRELOAD interposer; both uninstrumented controls and all six instrumented
runs matched the manifest for stdout length and SHA-256, empty stderr and exit 0.

| Dynamic libc calls per scan | 1 job | 4 jobs |
| --- | ---: | ---: |
| open / lstat / fstat | 8,321 / 12,802 / 8,192 | identical |
| lseek / read / write | 4,096 / 12,288 / 1,796 | identical |
| read returns EOF / bytes returned | 8,192 / 33,554,432 | identical |
| mutex lock / unlock, each | 1,797 | 29,970 |
| mutex init / condition init | 0 / 0 | 8,193 / 16,386 |
| condition wait | 0 | 6,145–6,383 |
| condition broadcast | 0 | 28,170 |
| thread create / join | 0 / 0 | 4 / 4 |

The coordinator creates two one-slot channels and clones the path per file,
even when there are no matches. It waits for ordered rows, closure and
completion. Workers have one shared input channel whose per-job enqueue
broadcast wakes waiting receivers. The extra 28,173 lock acquisitions are
exactly the channel operations counted from workers.yv (enqueue/dequeue,
rows, outcomes, close and terminal receive). 5,978–6,256 of the observed
condition waits were in worker threads, where the input receive can wait.
Each file has **at most one hit**, so in this corpus the one-slot output
buffers are not filled and then written again by their worker. This is tiny
job handoff overhead, not an observed excess of matched data in flight.

These are libc entry counts, not internal futex or syscall counts. Not every
condition operation implies a kernel wake, and an interposer can perturb the
schedule. Equal file-operation counts do not exclude VFS, fd-table or allocator
contention under concurrent execution. The data do not assign an exact share of
elapsed time to any one lock. They do rule out doing more file reads or writing
more rows as the explanation and make per-file scheduling the first hypothesis
to test. Both arms separately pay the avoidable re-open/check/read at EOF. Keep
the serial default and existing safety checks. On a later measured change,
compare reusable result slots or batches of small files first (keeping ordered,
bounded shutdown), and test a persistent file handle separately.

## Reproduce the count only (Linux x86-64/glibc)

In a scratch directory containing count.c, run.py and the exact original
search-release from the timed run:

~~~sh
echo '0e5126806e07172a16c6f7259c2820bb056377015832ef0fa639af9c46e33074  search-release' | sha256sum -c -
cc -Wall -Wextra -Werror -O2 -fPIC -shared count.c -o count.so -ldl -pthread
python3 -B run.py --source /path/to/D3-checkout linux-elf-counters.json
~~~

See [raw per-thread counts](linux-elf-counters.json) and the original
[paired block](paired.json) and [retry](paired-retry.json) for the host timings.
