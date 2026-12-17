/* Linux-only, run from repo root. See README.md for the sanitizer command.
 * Interpose on the header's realloc calls, not libc's own allocations. */
#define _DEFAULT_SOURCE 1
#define _XOPEN_SOURCE 700
#include <stdlib.h>
static size_t growth;
static void *count_realloc(void *p, size_t n) {
    growth++;
    return realloc(p, n);
}
#define realloc count_realloc
#include "yavo_rt.h"
#undef realloc
#include <assert.h>
#if defined(NDEBUG) || !defined(YV_ALLOC_CHECK)
#error "requires assertions and YV_ALLOC_CHECK"
#endif

#define STR(literal) ((yv_str){literal, sizeof(literal) - 1})
static FILE *fixture;

static void input(int fd) {
    assert(fd >= 0 && dup2(fd, STDIN_FILENO) == STDIN_FILENO);
    yv_in_pos = yv_in_len = 0;
    yv_in_eof = false;
}

static void restart(void) {
    assert(fflush(fixture) == 0);
    assert(lseek(fileno(fixture), 0, SEEK_SET) == 0);
    input(fileno(fixture));
}

static void seed(const char *ptr, size_t n) {
    assert(ftruncate(fileno(fixture), 0) == 0);
    rewind(fixture);
    assert(fwrite(ptr, 1, n, fixture) == n);
    restart();
}

static void expect(yv_string *out, bool has_line, yv_str wanted) {
    bool has = !has_line;
    int64_t code = 0;
    assert(yv_io_read_line_into(out, &has, &code, 1, 1) == 0);
    assert(has == has_line);
    assert(yv_str_eq(yv_string_view(out), wanted));
}

static void lines(void) {
    yv_string line = yv_string_from(STR("prior content"), 1, 1);
    seed("", 0);
    expect(&line, false, STR(""));
    static const char raw[] = "\r\n\nabc\r\r\nX\0Y\nlast\r";
    seed(raw, sizeof raw - 1);
    expect(&line, true, STR(""));
    expect(&line, true, STR(""));
    expect(&line, true, STR("abc\r"));
    expect(&line, true, STR("X\0Y"));
    expect(&line, true, STR("last\r"));
    expect(&line, false, STR(""));
    expect(&line, false, STR(""));

    /* CR at the scratch boundary, then LF on the next refill. */
    static char data[1048576 + 32];
    memset(data, 'A', sizeof data);
    memcpy(data + 65535, "\r\nrest\n", 7);
    seed(data, 65535 + 7);
    expect(&line, true, ((yv_str){data, 65535}));
    expect(&line, true, STR("rest"));
    expect(&line, false, STR(""));

    /* A UTF-8 character crossing a refill inside an unterminated MiB line. */
    memset(data, 'x', sizeof data);
    memcpy(data + 65535, "\xf0\x9f\x98\x80", 4);
    seed(data, sizeof data);
    expect(&line, true, ((yv_str){data, sizeof data}));
    expect(&line, false, STR(""));
    char *kept = line.ptr;
    int64_t cap = line.cap;
    int64_t code = 0;
    bool has = true;
    data[65537] = (char)0xff;
    memcpy(data + 65538, "\r\nok\n", 5);
    seed(data, 65538 + 5);
    assert(yv_io_read_line_into(&line, &has, &code, 1, 1) == 1);
    assert(!has && line.len == 0 && code == 65535);
    expect(&line, true, STR("ok"));
    expect(&line, false, STR(""));
    assert(line.ptr == kept && line.cap == cap);

    /* The three read APIs see one stream and preserve already buffered input. */
    seed("a\nbc\nd\r\nz", 9);
    expect(&line, true, STR("a"));
    yv_string other = {0};
    assert(yv_io_read_all_limited(1, &other, &code, 1, 1) == 3);
    assert(yv_io_read_line(&other, &has, &code, 1, 1) == 0 && has);
    assert(yv_str_eq(yv_string_view(&other), STR("c")));
    yv_string_drop(&other);
    expect(&line, true, STR("d"));
    assert(yv_io_read_all(&other, &code, 1, 1) == 0);
    assert(yv_str_eq(yv_string_view(&other), STR("z")));
    yv_string_drop(&other);
    expect(&line, false, STR(""));

    /* Partial read followed by EAGAIN: the caller must never observe a
     * partial line or an invalid String even when catching the error. */
    int fd[2];
    assert(pipe(fd) == 0);
    input(fd[0]);
    assert(close(fd[0]) == 0);
    assert(fcntl(0, F_SETFL, O_NONBLOCK) == 0);
    assert(write(fd[1], "prefix\npartial", 14) == 14);
    expect(&line, true, STR("prefix"));
    assert(yv_io_read_line_into(&line, &has, &code, 1, 1) == 2);
    assert(!has && line.len == 0 && code == EAGAIN);
    assert(write(fd[1], "next\n", 5) == 5);
    expect(&line, true, STR("next"));
    assert(close(fd[1]) == 0);
    expect(&line, false, STR(""));
    yv_string_drop(&line);
    assert(yv_live_blocks == 0);
    puts("line boundaries, mixed reads, UTF-8, EAGAIN and recovery passed");
}

static void growth_counts(void) {
    enum { ROWS = 100000 };
    static const char row[] = "INFO 01234567890123456789012345\n";
    _Static_assert(sizeof row - 1 == 32, "fixture must align with the 64 KiB buffer");
    seed("", 0);
    for (size_t i = 0; i < ROWS; ++i)
        assert(fwrite(row, 1, sizeof row - 1, fixture) == sizeof row - 1);
    size_t calls[2];
    for (int reuse = 0; reuse <= 1; ++reuse) {
        restart();
        yv_string out = {0};
        int64_t code = 0;
        bool has;
        growth = 0;
        for (int i = 0; i <= ROWS; ++i) {
            int status = reuse ? yv_io_read_line_into(&out, &has, &code, 1, 1)
                               : yv_io_read_line(&out, &has, &code, 1, 1);
            assert(status == 0 && has == (i < ROWS));
            if (has) assert(out.len == 31 && memcmp(out.ptr, row, 31) == 0);
            else assert(out.len == 0);
            if (!reuse) yv_string_drop(&out);
        }
        calls[reuse] = growth;
        yv_string_drop(&out);
        assert(yv_live_blocks == 0);
    }
    assert(calls[0] == ROWS && calls[1] == 1);
    printf("%d x 32 B: runtime line-buffer realloc calls %zu -> %zu; no leaks\n",
           ROWS, calls[0], calls[1]);
}

/* Independent scalar oracle, including empty separators, overlap, embedded
 * NUL, and exact source addresses (no copied pieces). */
static int64_t first(yv_str s, yv_str sep, size_t start) {
    if (!sep.len) return 0;
    for (size_t i = start; i + sep.len <= s.len; ++i)
        if (memcmp(s.ptr + i, sep.ptr, sep.len) == 0) return (int64_t)i;
    return -1;
}

static void pieces(yv_str s, yv_str sep) {
    assert(yv_str_find(s, sep) == first(s, sep, 0));
    yv_vec v = yv_str_split(s, sep, 1, 1);
    size_t start = 0;
    int64_t i = 0;
    for (;;) {
        int64_t pos = sep.len ? first(s, sep, start) : -1;
        size_t end = pos < 0 ? s.len : (size_t)pos;
        assert(i < v.len);
        yv_str item = ((yv_str *)v.ptr)[i++];
        assert(item.ptr == s.ptr + start && item.len == end - start);
        if (pos < 0) break;
        start = end + sep.len;
    }
    assert(i == v.len);
    yv_vec_free(&v);
    assert(yv_live_blocks == 0);
}

static yv_str ternary(char *p, unsigned i) {
    size_t n = 0;
    while (i > 0) {
        i--;
        p[n++] = "ab\0"[i % 3];
        i /= 3;
    }
    return (yv_str){p, n};
}

int main(void) {
    fixture = tmpfile();
    assert(fixture && fileno(fixture) != STDIN_FILENO);
    lines();
    growth_counts();
    assert(fclose(fixture) == 0);
    char s[6], t[4];
    for (unsigned a = 0; a < 1093; a++)
        for (unsigned b = 0; b < 121; b++)
            pieces(ternary(s, a), ternary(t, b));
    pieces(STR("中🙂中🙂"), STR("🙂"));
    pieces(STR("中🙂中🙂"), STR("🙂中"));
    puts("132255 find/split reference and borrowed-view cases passed");
    return yv_rt_exit();
}
