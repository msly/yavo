#include <stdint.h>
int32_t yavo_native_xor(const uint8_t *src, uint64_t len,
                        uint8_t *dst, uint64_t cap, uint64_t *written) {
    if (cap < len) return -12;
    for (uint64_t i = 0; i < len; ++i) dst[i] = (uint8_t)(src[i] ^ 0x5a);
    *written = len;
    return 0;
}
/* Malformed status/length fixtures: never violate the pointer bound. */
int32_t yavo_native_long(const uint8_t *s, uint64_t n, uint8_t *d,
                        uint64_t cap, uint64_t *written) {
    (void)s; (void)n;
    if (cap) d[0] = 17;
    *written = cap + 1;
    return 0;
}
int32_t yavo_native_unset(const uint8_t *s, uint64_t n, uint8_t *d,
                         uint64_t cap, uint64_t *written) {
    (void)s; (void)n; (void)d; (void)cap; (void)written;
    return 0;
}
int32_t yavo_native_partial(const uint8_t *s, uint64_t n, uint8_t *d,
                           uint64_t cap, uint64_t *written) {
    (void)s; (void)n;
    if (cap) d[0] = 119;
    *written = cap;
    return -23;
}
/* A shim that claims bytes it did not write must not expose old storage. */
int32_t yavo_native_zero(const uint8_t *s, uint64_t n, uint8_t *d,
                         uint64_t cap, uint64_t *written) {
    (void)s; (void)n; (void)d;
    *written = cap;
    return 0;
}
