#include "yavo_rt.h"
#include <assert.h>

_Static_assert(sizeof(uint64_t) == 8 && sizeof(int32_t) == 4, "fixed ABI widths");
_Static_assert(sizeof(uint8_t) == 1 && sizeof(void *) == 8, "64-bit target");
#ifdef _WIN32
_Static_assert(sizeof(unsigned long) == 4, "Win64 LLP64 is not LP64");
#else
_Static_assert(sizeof(unsigned long) == 8, "tested LP64 target");
#endif

extern int32_t yavo_native_reverse(const uint8_t *, uint64_t, uint8_t *, uint64_t, uint64_t *);
extern int32_t yavo_native_partial(const uint8_t *, uint64_t, uint8_t *, uint64_t, uint64_t *);
extern int32_t yavo_native_zero(const uint8_t *, uint64_t, uint8_t *, uint64_t, uint64_t *);
extern int32_t yavo_native_long(const uint8_t *, uint64_t, uint8_t *, uint64_t, uint64_t *);

int main(void) {
    yv_rt_init("native-abi");
    uint8_t bytes[] = {0, 255, 128, 1};
    yv_vec input = {bytes, 4, 4}, output = {0};
    yv_vec_reserve(&output, 1, 32, 1, 1);
    void *identity = output.ptr;
    for (int i = 0; i < 128; ++i) {
        int64_t n = -1, code = 0;
        yv_native_transform_fn bound = yavo_native_reverse;
        assert(yv_native_transform(bound, input, &output, 4, &n, &code, 1, 1) == 0);
        assert(n == 4 && output.len == 4 && output.ptr == identity);
        assert(memcmp(output.ptr, (uint8_t[]){1,128,255,0}, 4) == 0);
        yv_vec overlap = {output.ptr, 2, 2};
        assert(yv_native_transform(bound, overlap, &output, 4, &n, &code, 1, 1) == 1);
        assert(output.len == 0 && output.ptr == identity);
        assert(yv_native_transform(yavo_native_partial, input, &output, 4, &n, &code, 1, 1) == 2);
        assert(code == -23 && output.len == 0 && output.ptr == identity);
        assert(yv_native_transform(yavo_native_long, input, &output, 4, &n, &code, 1, 1) == 3);
        assert(output.len == 0 && output.ptr == identity);
        assert(yv_native_transform(yavo_native_zero, input, &output, 4, &n, &code, 1, 1) == 0);
        assert(n == 4 && memcmp(output.ptr, (uint8_t[]){0,0,0,0}, 4) == 0);
        assert(output.ptr == identity);
        assert(yv_native_transform(bound, (yv_vec){0}, &output, 0, &n, &code, 1, 1) == 0);
        assert(n == 0 && output.len == 0 && output.ptr == identity);
    }
    assert(memcmp(bytes, (uint8_t[]){0,255,128,1}, 4) == 0);
    yv_vec_free(&output);
    puts("native ABI guard passed");
    return yv_rt_exit();
}
