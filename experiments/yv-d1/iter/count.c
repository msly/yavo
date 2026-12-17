// Linux test-only linker instrumentation. No compiler or runtime changes.
// Count direct allocation requests, including growth, not libc internals.
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>

extern void *__real_malloc(size_t);
extern void *__real_calloc(size_t, size_t);
extern void *__real_realloc(void *, size_t);
static atomic_size_t calls;

void *__wrap_malloc(size_t size) {
    atomic_fetch_add_explicit(&calls, 1, memory_order_relaxed);
    return __real_malloc(size);
}

void *__wrap_calloc(size_t n, size_t size) {
    atomic_fetch_add_explicit(&calls, 1, memory_order_relaxed);
    return __real_calloc(n, size);
}

void *__wrap_realloc(void *old, size_t size) {
    atomic_fetch_add_explicit(&calls, 1, memory_order_relaxed);
    return __real_realloc(old, size);
}

__attribute__((destructor)) static void report(void) {
    fprintf(stderr, "alloc_calls=%zu\n", atomic_load_explicit(&calls, memory_order_relaxed));
}
