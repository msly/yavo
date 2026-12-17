#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

static unsigned long calls[3];
static int measuring;
void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void *__real_realloc(void *, size_t);

void *__wrap_malloc(size_t n) {
    if (measuring) ++calls[0];
    return __real_malloc(n);
}

void *__wrap_calloc(size_t n, size_t w) {
    if (measuring) ++calls[1];
    return __real_calloc(n, w);
}

void *__wrap_realloc(void *p, size_t n) {
    if (measuring) ++calls[2];
    return __real_realloc(p, n);
}

void d29_alloc_start(void) {
    if (measuring) abort();
    measuring = 1;
}

void d29_alloc_stop(void) {
    if (!measuring) abort();
    measuring = 0;
    fprintf(stderr, "malloc=%lu calloc=%lu realloc=%lu\n", calls[0], calls[1], calls[2]);
}

void d29_alloc_control(void) {
    void *p = malloc(23);
    if (!p) abort();
    ((volatile unsigned char *)p)[0] = 7;
    free(p);
}
