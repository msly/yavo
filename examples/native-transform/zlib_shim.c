#include <stdint.h>
#include <limits.h>
#include <zlib.h>
/* zlib uses native unsigned long, not the fixed wire ABI. Never cast a
 * uint64_t* to uLongf*: Win64 has 64-bit pointers and 32-bit unsigned long. */
#define LIMIT UINT64_C(1048576)
static int fits(uint64_t n, uint64_t cap) {
    return n <= LIMIT && cap <= LIMIT && n <= ULONG_MAX && cap <= ULONG_MAX;
}
int32_t yavo_native_compress(const uint8_t *src, uint64_t len,
                             uint8_t *dst, uint64_t cap, uint64_t *written) {
    if (!fits(len, cap)) return Z_BUF_ERROR;
    uLongf actual = (uLongf)cap;
    int s = compress2(dst, &actual, src, (uLong)len, Z_BEST_SPEED);
    if (s == Z_OK) *written = (uint64_t)actual;
    return (int32_t)s;
}
int32_t yavo_native_uncompress(const uint8_t *src, uint64_t len,
                               uint8_t *dst, uint64_t cap, uint64_t *written) {
    if (!fits(len, cap)) return Z_BUF_ERROR;
    uLong src_used = (uLong)len;
    uLongf actual = (uLongf)cap;
    int s = uncompress2(dst, &actual, src, &src_used);
    if (s == Z_OK && src_used != (uLong)len) return Z_DATA_ERROR;
    if (s == Z_OK) *written = (uint64_t)actual;
    return (int32_t)s;
}
