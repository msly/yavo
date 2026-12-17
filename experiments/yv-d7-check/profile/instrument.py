"""Inject observation-only monotonic timers into the a146b90 C seed.

Never used to produce the shipping compiler; all anchors are guarded by the
whole seed hash and single match assertions. Normal check proceeds unchanged.
"""
import hashlib
import sys
from pathlib import Path

source = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(source).hexdigest() != '4835fb7bc229b43cf5092ae267deec2be11c7b20d47523299bdd427101c17438':
    raise SystemExit("requires exact a146b90 seed")
lines = source.decode().splitlines()
before, after = {}, {}


def mark(mapping, anchor, text):
    matches = [i for i, line in enumerate(lines) if line.startswith(anchor)]
    if len(matches) != 1:
        raise SystemExit(f"non-unique anchor: {anchor}")
    mapping.setdefault(matches[0], []).append(text)


def span(n, anchor):
    mark(before, anchor, f"prof_t[{n}] = prof_now();")
    mark(after, anchor, f"prof_ns[{n}] += prof_now() - prof_t[{n}]; prof_n[{n}]++;")


mark(after, '#include "yavo_rt.h"', r"""
#include <time.h>
static long long prof_ns[15], prof_t[15], prof_n[15];
static long long prof_now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec * 1000000000LL + t.tv_nsec;
}
static void prof_report(void) {
    for (int i=0; i<15; ++i) fprintf(stderr, "%lld %lld\n", prof_ns[i], prof_n[i]);
}
""")
# main → command → compile → loadProgram and generateWithGraph
span(0, 'sh_fn_9();')
span(1, 'int s_662 = yv_fs_read_text(')
span(2, 'sh_result_8 t_280 = sh_fn_4(')
span(3, 'sh_result_10 t_58 = sh_fn_54(')
span(3, 'sh_result_10 t_166 = sh_fn_54(')
span(4, 'sh_fn_119(&(v_586), v_380);')
span(5, 'sh_type_29 t_268 = sh_fn_120(')
span(6, 'yv_string t_135 = sh_fn_540(')
span(7, 'int s_150 = yv_fs_read_text(')
span(8, 'yv_string t_316 = sh_fn_406(')
span(9, 'sh_type_70 t_34726 = sh_fn_669(')
span(9, 'sh_fn_668(&(v_129080), v_129041, v_129045);')
span(10, 'sh_type_42 t_35225 = sh_fn_378(')
# Body type inference, borrowing and generation are interleaved.
mark(before, 'sh_type_70 t_34726 = sh_fn_669(', 'prof_t[11]=prof_now();')
mark(after, 'sh_fn_415(v_129041, v_129045, v_129080);', 'prof_ns[11]=prof_now()-prof_t[11]; prof_t[12]=prof_now();')
mark(before, 'sh_fn_668(&(v_129080), v_129041, v_129045);', 'prof_ns[12]=prof_now()-prof_t[12];')
mark(after, 'sh_fn_668(&(v_129080), v_129041, v_129045);', 'prof_t[13]=prof_now();')
mark(after, 'yv_string t_316 = sh_fn_406(', 'prof_ns[13]=prof_now()-prof_t[13];')
span(14, 'yv_vec t_318 = sh_fn_26(')
mark(before, 'return yv_rt_exit();', 'prof_report();')
with Path(sys.argv[2]).open('w') as stream:
    for i, line in enumerate(lines):
        print(*before.get(i, []), line, *after.get(i, []), sep='\n', file=stream)
