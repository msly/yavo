#include <stdint.h>
/* Fixed-width ABI. No allocator or Yavo layout crosses this boundary. */
int32_t yavo_native_reverse(const uint8_t *src, uint64_t len,
                            uint8_t *dst, uint64_t cap, uint64_t *written) {
    if (cap < len) return -11;
    for (uint64_t i = 0; i < len; ++i) dst[i] = src[len - 1 - i];
    *written = len;
    return 0;
}
