/* Linux only; run from the repository root:
 * d=$(mktemp -d)
 * gcc -std=c17 -DYV_ALLOC_CHECK -Icompiler/runtime -pthread -O1 -g \
 *     -fno-omit-frame-pointer -fno-pie -no-pie -fsanitize=address,undefined \
 *     experiments/abstractions-2026-12-14/bounded-read01/runtime_probe.c -lm -o "$d/probe"
 * ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 UBSAN_OPTIONS=halt_on_error=1 timeout 20 "$d/probe"
 */
#include "yavo_rt.h"
#include <assert.h>
#include <dirent.h>

#if defined(NDEBUG) || !defined(YV_ALLOC_CHECK)
#error "runtime_probe needs assertions and -DYV_ALLOC_CHECK"
#endif

#define STR(s) ((yv_str){(s), sizeof(s) - 1})
#define ARGS &code, 7, 19
#define COUNT(v) (sizeof(v) / sizeof((v)[0]))

static int64_t code;
static FILE *fixture;
static yv_str path;

static void write_fixture(const char *p, size_t n) {
    rewind(fixture);
    assert(ftruncate(fileno(fixture), 0) == 0);
    assert(fwrite(p, 1, n, fixture) == n);
    assert(fflush(fixture) == 0);
}

static void reset_stdin(int fd) {
    assert(fd >= 0 && dup2(fd, 0) == 0);
    if (fd != 0) assert(close(fd) == 0);
    yv_in_pos = yv_in_len = 0;
    yv_in_eof = false;
}

static int fd_count(void) {
    DIR *d = opendir("/proc/self/fd");
    int count = 0;
    assert(d);
    while (readdir(d)) count++;
    assert(closedir(d) == 0);
    return count;
}

/* Verify the independent OS offset too: at most one probe byte, not a full
 * scratch-buffer read followed by discarding or retaining the excess. */
static void check(const char *p, int64_t n, int64_t max, int64_t bad) {
    write_fixture(p, (size_t)n);
    yv_string s = {0};
    yv_vec v = {0};
    int text = max < 0 ? 5 : n > max ? 4 : bad >= 0 ? 1 : 0;
    int bytes = text == 1 ? 0 : text;
    int input = text >= 4 ? text - 1 : text;
    code = -1;
    assert(yv_fs_read_text_limited(path, max, &s, ARGS) == text);
    if (text == 1) assert(code == bad);
    if (text >= 4) assert(!s.len && !s.ptr && !s.cap);
    if (!text) assert(s.cap <= max && s.len == n && (!n || !memcmp(p, s.ptr, (size_t)n)));
    yv_string_drop(&s);

    assert(yv_fs_read_bytes_limited(path, max, &v, ARGS) == bytes);
    if (!bytes) assert(v.cap <= max && v.len == n && (!n || !memcmp(p, v.ptr, (size_t)n)));
    else assert(!v.ptr && !v.len && !v.cap);
    yv_vec_free(&v);

    reset_stdin(open(path.ptr, O_RDONLY));
    code = -1;
    assert(yv_io_read_all_limited(max, &s, ARGS) == input);
    if (input == 1) assert(code == bad);
    if (input >= 3) assert(!s.len && !s.ptr && !s.cap);
    if (!input) assert(s.cap <= max && s.len == n && (!n || !memcmp(p, s.ptr, (size_t)n)));
    yv_string_drop(&s);
    int64_t used = max < 0 ? 0 : n > max ? max : n;
    assert(lseek(0, 0, SEEK_CUR) == (input == 3 ? used + 1 : used));
    /* A retained suffix may begin mid-codepoint; check text only at a boundary. */
    if (bad < 0 && (used == n || ((unsigned char)p[used] & 0xc0) != 0x80)) {
        assert(yv_io_read_all(&s, ARGS) == 0);
        assert(s.len == n - used && (!s.len || !memcmp(s.ptr, p + used, (size_t)s.len)));
        yv_string_drop(&s);
    }
    assert(yv_live_blocks == 0);
}

static void check_matrix(void) {
    static char p[200000];
    memset(p, 'q', sizeof p);
    int64_t sizes[] = {0, 1, 2, 3, 4, 7, 8, 9, 1023, 4096, 65534, 65535, 65536, 65537,
                       65538, 131071, 131072, 131073, 199999};
    int loops = 0;
    for (size_t i = 0; i < COUNT(sizes); i++) {
        int64_t n = sizes[i];
        int64_t limits[] = {INT64_MIN, -1, 0, 1, 2, n - 1, n, n + 1, 65535, 65536, 65537, INT64_MAX};
        for (size_t j = 0; j < COUNT(limits); j++) {
            check(p, n, limits[j], -1);
            loops++;
        }
    }
    printf("%d length/limit cases x 3 APIs: content, capacity, fd offset, lookahead OK\n", loops);

    const char utf8[] = "\xe4\xb8\xad\0\x1a\r\n";
    check(utf8, 7, 7, -1);
    check(utf8, 7, 2, -1);
    memcpy(p + 65535, utf8, 7);
    p[65542] = (char)0xff;
    check(p, 65542, 65542, -1);
    check(p, 65543, 65543, 65542);
    check(p, 65543, 65542, 65542);
    check(p, 65536, 65536, 65535);
    check("\xffxy", 3, 1, 0);
    check("\xffz", 2, 2, 0);
    puts("split UTF-8, NUL, Ctrl-Z, CRLF, invalid offset and TooLarge before Utf8 OK");
}

static void check_files(void) {
    yv_string s = {0};
    yv_vec v = {0};
    yv_str missing = STR("/proc/self/fd/-1");
    assert(yv_fs_read_text_limited(STR("a\0b"), -1, &s, ARGS) == 5);
    assert(yv_fs_read_bytes_limited(STR("a\0b"), -1, &v, ARGS) == 5);
    assert(yv_fs_read_text_limited(STR("a\0b"), 1, &s, ARGS) == 3);
    assert(yv_fs_read_bytes_limited(STR("a\0b"), 1, &v, ARGS) == 3);
    assert(yv_fs_read_text_limited(missing, 2, &s, ARGS) == 2 && code == ENOENT);
    code = -1;
    assert(yv_fs_read_bytes_limited(missing, 2, &v, ARGS) == 2 && code == ENOENT);
    assert(yv_fs_read_text_limited(STR("."), 0, &s, ARGS) == 2 && code == EISDIR);
    code = -1;
    assert(yv_fs_read_bytes_limited(STR("."), 0, &v, ARGS) == 2 && code == EISDIR);
    puts("InvalidLimit before InvalidPath, open/read errno OK");
}

static void check_buffered(void) {
    yv_string s = {0};
    yv_vec v = {0};
    bool has;
    write_fixture("xy\r\nabcdefgh\n", 13);
    reset_stdin(open(path.ptr, O_RDONLY));
    assert(yv_io_read_line(&s, &has, ARGS) == 0 && has && s.len == 2 && !memcmp(s.ptr, "xy", 2));
    yv_string_drop(&s);
    assert(yv_io_read_all_limited(-1, &s, ARGS) == 4);
    assert(yv_io_read_all_limited(0, &s, ARGS) == 3);
    assert(yv_io_read_all_limited(4, &s, ARGS) == 3);
    assert(yv_io_read_line(&s, &has, ARGS) == 0 && has && s.len == 4 && !memcmp(s.ptr, "efgh", 4));
    yv_string_drop(&s);
    assert(yv_io_read_all_limited(0, &s, ARGS) == 0 && !s.len);
    assert(yv_fs_read_text(path, &s, ARGS) == 0 && s.len == 13);
    yv_string_drop(&s);
    assert(yv_fs_read_bytes(path, &v, ARGS) == 0 && v.len == 13);
    yv_vec_free(&v);
    puts("readLine -> InvalidLimit -> TooLarge(0) -> TooLarge(4) -> readLine, legacy APIs OK");
}

static void check_pipe(void) {
    int fds[2];
    yv_string s = {0};
    assert(pipe(fds) == 0);
    reset_stdin(fds[0]);
    assert(write(fds[1], "12345!", 6) == 6);
    assert(yv_io_read_all_limited(4, &s, ARGS) == 3);
    char sentinel;
    assert(read(0, &sentinel, 1) == 1 && sentinel == '!');
    assert(close(fds[1]) == 0);
    assert(yv_io_read_all(&s, ARGS) == 0 && s.len == 1 && s.ptr[0] == '5');
    yv_string_drop(&s);

    /* Exactly at the limit but a nonblocking probe fails: not EOF or excess. */
    assert(pipe(fds) == 0);
    reset_stdin(fds[0]);
    assert(fcntl(0, F_SETFL, O_NONBLOCK) == 0);
    assert(write(fds[1], "abc", 3) == 3);
    code = -1;
    assert(yv_io_read_all_limited(3, &s, ARGS) == 2 && code == EAGAIN);
    yv_string_drop(&s);
    assert(close(fds[1]) == 0);
    assert(yv_io_read_all_limited(0, &s, ARGS) == 0);
    puts("open pipe, one-byte probe, residual sentinel, nonblocking Io(EAGAIN) OK");
}

int main(void) {
    reset_stdin(open("/dev/null", O_RDONLY));
    int before = fd_count();
    fixture = tmpfile();
    assert(fixture);
    char name[64];
    int n = snprintf(name, sizeof name, "/proc/self/fd/%d", fileno(fixture));
    assert(n > 0 && (size_t)n < sizeof name);
    path = (yv_str){name, (size_t)n};
    check_matrix();
    check_files();
    check_buffered();
    check_pipe();
    assert(fclose(fixture) == 0);
    assert(before == fd_count() && yv_live_blocks == 0);
    puts("no live allocations or file descriptor leaks");
    return yv_rt_exit();
}
