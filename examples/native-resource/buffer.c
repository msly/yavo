/* Independent heap-owned fixture, not part of runtime. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef struct { uint8_t *bytes; uint64_t len; unsigned calls; } buffer;
int32_t yavo_native_buffer_open(const uint8_t *in, uint64_t n, void **out) {
    if (*out != NULL) abort();
    if (!n || in[0] == 255) return -11;  /* failure before acquiring */
    if (in[0] == 253) return 0;           /* invalid success without state */
    buffer *b = calloc(1, sizeof *b);
    if (!b) return -12;
    *out = b;
    b->bytes = malloc((size_t)n);
    if (!b->bytes) return -12;            /* runtime owns valid partial */
    memcpy(b->bytes,in,(size_t)n);
    b->len = n;
    fprintf(stderr,"B:opened:%u\n",b->bytes[0]);
    if (in[0] == 254) return -13;         /* failure after two allocations */
    return 0;
}
int32_t yavo_native_buffer_apply(void *state, const uint8_t *in, uint64_t n,
                                 uint8_t *out, uint64_t cap, uint64_t *written) {
    buffer *b = state; if (!b || !b->bytes || !b->len) abort();
    if (n && in[0] == 251) return -21;
    if (n && in[0] == 252) { *written = cap + 1; return 0; }
    if (n && in[0] == 250) return 0;      /* missing length */
    if (n && in[0] == 249) { *written = cap; return 0; } /* unwritten, initialized output */
    if (n > cap) return -22;
    for (uint64_t i=0;i<n;i++) out[i] = (uint8_t)(in[i] + b->bytes[i % b->len] + b->calls);
    *written = n; b->calls++;
    return 0;
}
void yavo_native_buffer_drop(void *state) {
    buffer *b = state; if (!b) abort();
    fprintf(stderr,"B:drop:%u\n", b->bytes ? b->bytes[0] : 0);
    free(b->bytes); free(b);
}
