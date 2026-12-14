/* Linux/GCC only: measure the complete no-heap call path on prebuilt inputs.
 * The generated translation unit and its static probe() are included directly.
 * Wrap allocation calls instead of checking live blocks: a freed allocation
 * must still be counted. The formatting callback is a positive control. */
#define main yavo_fixture_main
#include "fixture.c"
#undef main

static volatile unsigned calls;
void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void *__real_realloc(void *, size_t);
void *__wrap_malloc(size_t bytes) { ++calls; return __real_malloc(bytes); }
void *__wrap_calloc(size_t n, size_t bytes) { ++calls; return __real_calloc(n, bytes); }
void *__wrap_realloc(void *ptr, size_t bytes) { ++calls; return __real_realloc(ptr, bytes); }

int main(void) {
    int64_t data[] = {2, 5, 9};
    yv_vec items = {data, 3, 3};
#ifdef A2_BORROWED
    int64_t threshold[] = {4};
    yv_vec limits = {threshold, 1, 1};
#define RUN(flag) PROBE(items, limits, flag)
#else
#define RUN(flag) PROBE(items, flag)
#endif
    yv_rt_init("A2 allocation probe");
    calls = 0;
    if (RUN(false) != 5 || calls != 0) return 91;
#ifdef A2_BORROWED
    threshold[0] = 8;
    if (RUN(false) != 9 || calls != 0) return 92;
    threshold[0] = 4;
    if (RUN(false) != 5 || calls != 0) return 93;
#endif
    if (RUN(true) != 5 || calls == 0) return 94;
    return yv_rt_exit();
}
