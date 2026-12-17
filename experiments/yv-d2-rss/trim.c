/* Linux probe. The allocator shim counts reallocations and can fail just
 * one shrink without changing ownership; allocations outside the header
 * (including the fixture) are not measured. */
#define _DEFAULT_SOURCE 1
#define _XOPEN_SOURCE 700
#include <stdlib.h>
#include <assert.h>
static int calls;
static int fail_next;
static void *try_resize(void *p, size_t bytes) {
    ++calls;
    if (fail_next) {
        fail_next = 0;
        assert(p && bytes == 65536);
        return NULL;
    }
    return realloc(p, bytes);
}
#define realloc try_resize
#include "yavo_rt.h"
#undef realloc
#if defined(NDEBUG) || !defined(YV_ALLOC_CHECK)
#error "requires allocation accounting and assertions"
#endif

static void row(yv_string *s, int64_t bytes, char first) {
    bool has = false;
    int64_t code = -1;
    assert(yv_io_read_line_into(s, &has, &code, 1, 1) == 0);
    assert(has && s->len == bytes && s->cap >= bytes);
    if (bytes) assert(s->ptr[0] == first && s->ptr[bytes - 1] == first);
    assert(yv_live_blocks == 1);
}

int main(void) {
    enum { LONG = 4 * 1024 * 1024 + 17, N = 5 };
    FILE *f = tmpfile();
    assert(f);
    char *data = malloc(LONG);
    assert(data);
    memset(data, 'X', LONG);
    for (int i = 0; i < N; ++i) {
        assert(fwrite(data, 1, LONG, f) == LONG);
        assert(fputs("\r\ns\n", f) >= 0);
    }
    assert(fputs("abcda\n\n", f) >= 0);
    /* Exact 1/16 boundary for the new capacity: 8 MiB / 16 = 512 KiB. */
    assert(fwrite(data, 1, LONG, f) == LONG);
    assert(fputc('\n', f) == '\n');
    for (int i = 0; i < 3; ++i) {
        size_t n = 512 * 1024 + (i == 0);
        assert(fwrite(data, 1, n, f) == n);
        assert(fputc('\n', f) == '\n');
    }
    /* Invalid UTF-8 after an outlier should clear and release the buffer. */
    assert(fwrite(data, 1, LONG, f) == LONG);
    assert(fputs("\xFF\n", f) >= 0);
    /* Regression on the terminal case: a bare CR remains part of the row. */
    assert(fwrite(data, 1, LONG, f) == LONG);
    assert(fputc('\r', f) == '\r');
    free(data);
    assert(fseek(f, 0, SEEK_SET) == 0);
    assert(dup2(fileno(f), STDIN_FILENO) == STDIN_FILENO);

    yv_string line = {0};
    row(&line, LONG, 'X');
    int64_t peak = line.cap;
    assert(peak >= LONG);
    calls = 0;
    row(&line, 1, 's');
    for (int i = 1; i < N; ++i) {
        row(&line, LONG, 'X');
        row(&line, 1, 's');
    }
    assert(calls == 0 && line.cap == peak);
    fail_next = 1;
    row(&line, 5, 'a');
    assert(!fail_next && calls == 1 && line.cap == peak);
    assert(memcmp(line.ptr, "abcda", 5) == 0);
    row(&line, 0, 0);
    assert(calls == 2 && line.cap == 65536);
    printf("alternating growth after first row: 0; failed shrink kept data; "
           "retry capacity: %lld -> %lld\n", (long long)peak, (long long)line.cap);

    row(&line, LONG, 'X');
    row(&line, 512 * 1024 + 1, 'X');
    row(&line, 512 * 1024, 'X');
    assert(line.cap == peak);
    row(&line, 512 * 1024, 'X');
    assert(line.cap == 1024 * 1024);

    int64_t code = -1;
    bool has = true;
    assert(yv_io_read_line_into(&line, &has, &code, 1, 1) == 1);
    assert(!has && code == LONG && !line.ptr && !line.len && !line.cap && !yv_live_blocks);
    assert(yv_io_read_line_into(&line, &has, &code, 1, 1) == 0);
    assert(has && line.len == LONG + 1 && line.ptr[LONG] == '\r' && line.cap == peak);
    assert(yv_io_read_line_into(&line, &has, &code, 1, 1) == 0);
    assert(!has && !line.ptr && !line.len && !line.cap && !yv_live_blocks);
    assert(fclose(f) == 0);
    yv_string_drop(&line);
    puts("oversized error, recovery, unterminated CR and EOF: no live allocations");
    return yv_rt_exit();
}
