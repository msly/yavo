"""Attach monotonic clocks to a disposable copy of selfhost's generated C.

Discover generated function ids by their own diagnostics. Fail closed if the
expected lowering changes, rather than timing a different function silently.
"""
from pathlib import Path
import re
import sys

CLOCK = r'''
#include <time.h>
#include <stdio.h>
static int64_t yvd_clock[8];
static void yvd_stamp(int slot) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t) != 0 || yvd_clock[slot]) abort();
    yvd_clock[slot] = (int64_t)t.tv_sec * INT64_C(1000000000) + t.tv_nsec;
}
static void yvd_report(void) {
    fprintf(stderr, "YVD1_CLOCK");
    for (int i=0; i<8; i++) fprintf(stderr, " %lld", (long long)yvd_clock[i]);
    fputc('\n', stderr);
}
'''


def one(matches, label):
    found = list(matches)
    if len(found) != 1:
        raise ValueError(f"{label}: expected one anchor, got {len(found)}")
    return found[0]


def instrument(source):
    lines = source.splitlines(keepends=True)
    header = one((i for i, s in enumerate(lines) if s == '#include "yavo_rt.h"\n'), "runtime")
    # No numeric function id, source line or generated variable number is frozen.
    starts = {}
    for i, line in enumerate(lines):
        m = re.fullmatch(r"static \w+ (sh_fn_[0-9]+)\([^\n]*\)\n", line)
        if m and lines[i+1] == "{\n":
            starts[i] = m[1]

    def diagnostic(marker):
        return one((i for i, s in enumerate(lines) if marker in s), marker)

    def owner(marker):
        pos = diagnostic(marker)
        return max(i for i in starts if i < pos)

    graph = owner('{"no fn main() entry point",')
    iface = owner('{" but has no method ",')
    load = owner('{"symbolic-link module aliases are not supported",')
    # compile() is the first function after loadProgram() in selfhost/main.yv.
    compile_fn = min(i for i in starts if i > load)
    next_fn = min(i for i in starts if i > compile_fn)
    load_call = one((i for i in range(compile_fn, next_fn)
                     if " = " + starts[load] + "(" in lines[i]), "loadProgram call")
    last_body = diagnostic('{"not every path returns a value",')
    registration_end = one((i for i in range(graph, last_body)
                            if lines[i].startswith(starts[iface] + "(")), "checked interfaces")
    # finishConcreteTypes(&reg, p, ts) directly follows the instance loop.
    tail = diagnostic('{"static const yv_source_entry yv_source_files[] = {",')
    checked = one((i for i in range(last_body, tail)
                   if lines[i+1].startswith("bool t_") and re.fullmatch(r"sh_fn_\d+\(&\(v_\d+\), v_\d+, v_\d+\);\n", lines[i])),
                  "finishConcreteTypes")
    graph_end = min(i for i in starts if i > graph)
    ret = one((i for i in range(tail, graph_end)
               if lines[i].startswith("return return_")), "generator return")
    zig_error = diagnostic('"cannot start pinned C toolchain: ",')
    zig = one((i for i in range(owner('"cannot start pinned C toolchain: ",'), zig_error)
               if re.match(r"int s_\d+ = yv_process_run\(", lines[i])), "zig child")
    report = diagnostic("return yv_rt_exit();\n")
    points = (load_call, load_call+1, graph+2, registration_end+1, checked+1, ret, zig, zig+1)
    if not (lines[graph+2] == "{\n" and list(points) == sorted(set(points))
            and header < load_call < graph < tail < ret < zig < report):
        raise ValueError("unexpected phase order")
    lines[header] += CLOCK
    for n, i in enumerate(points):
        lines[i] = f"yvd_stamp({n});\n" + lines[i]
    lines[report] = "yvd_report();\n" + lines[report]
    return "".join(lines)


def decode(stderr, zig_expected):
    line = one((s for s in stderr.splitlines() if s.startswith(b"YVD1_CLOCK ")), "phase trace")
    times = [int(v) for v in line.split()[1:]]
    if len(times) != 8 or ((times[6:] == [0, 0]) == zig_expected):
        raise ValueError("unexpected Zig invocation count")
    used = times if zig_expected else times[:6]
    if not all(used) or used != sorted(used):
        raise ValueError("invalid phase trace: " + repr(times))
    return {"load_parse": times[1]-times[0], "registration": times[3]-times[2],
            "check_and_emit_bodies": times[4]-times[3], "c_finish": times[5]-times[4],
            "zig_cc_link": times[7]-times[6]}


if __name__ == "__main__":
    with Path(sys.argv[2]).open("x") as f:
        f.write(instrument(Path(sys.argv[1]).read_text()))
