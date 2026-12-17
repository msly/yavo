#include <stddef.h>
#include <stdio.h>
#include <stdint.h>
static uint64_t reallocs, mallocs, callocs, grown, freed;
void *__real_realloc(void *, size_t);
void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void __real_free(void *);
void *__wrap_realloc(void *p, size_t n) { ++reallocs; grown += n; return __real_realloc(p,n); }
void *__wrap_malloc(size_t n) { ++mallocs; grown += n; return __real_malloc(n); }
void *__wrap_calloc(size_t n, size_t m) { ++callocs; grown += n*m; return __real_calloc(n,m); }
void __wrap_free(void *p) { if (p) ++freed; __real_free(p); }
__attribute__((destructor)) static void report(void) {
 fprintf(stderr, "malloc=%llu calloc=%llu realloc=%llu requests_total_bytes=%llu nonnull_free=%llu\n",
 (unsigned long long)mallocs,(unsigned long long)callocs,(unsigned long long)reallocs,
 (unsigned long long)grown,(unsigned long long)freed);
}
