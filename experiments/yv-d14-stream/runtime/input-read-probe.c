/* Linux runtime-level regression. Compile from repo root:
 * gcc -std=c17 -O1 -g -pthread -Icompiler/runtime -Wl,--wrap=read \
 *     -fsanitize=address,undefined -fno-omit-frame-pointer -no-pie \
 *     input-read-probe.c -lm -o input-read-probe
 * timeout 10s ./input-read-probe
 * No external fixture required. Linux link wrapping is strictly test-only. */
#define YV_ALLOC_CHECK
#include "yavo_rt.h"
#include <assert.h>

ssize_t __real_read(int, void *, size_t);
static int inject, calls;
static size_t last_request;

ssize_t __wrap_read(int fd, void *buf, size_t len) {
    ++calls;
    last_request = len;
    if (inject) {
        errno = inject;
        inject = 0;
        return -1;
    }
    return __real_read(fd, buf, len);
}

static void rejected(int64_t token, int64_t limit, int status, int64_t expected) {
    int64_t code = -1;
    yv_vec out = {NULL, 17, 17};
    int64_t before = yv_live_blocks;
    assert(yv_input_read(token, limit, &out, &code, 1, 1) == status);
    assert(out.len == 0 && out.ptr == NULL && out.cap == 0 && before == yv_live_blocks);
    if (status == 2) assert(code == expected);
}

static void received(int64_t token, int64_t limit, const char *expected, int64_t len) {
    int64_t code = -1;
    yv_vec out = {NULL, 17, 17};
    int64_t before = yv_live_blocks;
    assert(yv_input_read(token, limit, &out, &code, 1, 1) == 0);
    assert(out.len == len && out.len <= out.cap && out.cap <= limit);
    if (len > 0) assert(!memcmp(out.ptr, expected, (size_t)len));
    else assert(!out.ptr && !out.cap);
    yv_vec_free(&out);
    assert(before == yv_live_blocks);
}

static void limits(int64_t token) {
    int before = calls;
    rejected(token, 0, 5, 0);
    rejected(token, INT64_MIN, 5, 0);
    rejected(token, 65537, 5, 0);
    rejected(token, INT64_MAX, 5, 0);
    assert(before == calls);
}

int main(void) {
    int pipefd[2];
    assert(pipe(pipefd) == 0);
    assert(dup2(pipefd[0], STDIN_FILENO) == STDIN_FILENO);
    if (pipefd[0] != STDIN_FILENO) close(pipefd[0]);
    int w = pipefd[1];
    int64_t code = -1;
    yv_string text = {0};
    bool has = false;
    limits(0);
    assert(yv_input_close(0, &code, 1, 1) == 0);
    int flags = fcntl(0, F_GETFL);
    assert(flags >= 0 && fcntl(0, F_SETFL, flags | O_NONBLOCK) == 0);
    rejected(0, 1, 2, EAGAIN);
    assert(fcntl(0, F_SETFL, flags) == 0);
    inject = EIO;
    rejected(0, 65536, 2, EIO);
    assert(write(w, "A\r\nB\0C", 6) == 6);
    inject = EINTR;
    int start = calls;
    assert(yv_io_read_line(&text, &has, &code, 1, 1) == 0);
    assert(has && text.len == 1 && text.ptr[0] == 'A' && calls == start + 2);
    yv_string_drop(&text);
    start = calls;
    received(0, 1, "B", 1);
    received(0, 65536, "\0C", 2);
    assert(calls == start); /* no read even with pipe open */
    assert(write(w, "ab", 2) == 2);
    assert(yv_io_read_all_limited(1, &text, &code, 1, 1) == 3);
    start = calls;
    received(0, 65536, "b", 1);
    assert(calls == start);
    printf("stdin: invalid limits consume nothing; old readLine/readAllLimited lookahead shared; real EAGAIN and injected EIO surfaced\n");

    assert(write(w, "\xe4\xb8", 2) == 2);
    inject = EINTR;
    received(0, 65536, "\xe4\xb8", 2);
    assert(calls == start + 2 && last_request == 65536);
    assert(write(w, "\xad\xffZ\n", 4) == 4);
    received(0, 2, "\xad\xff", 2);
    assert(last_request == 2);
    assert(yv_io_read_line(&text, &has, &code, 1, 1) == 0 && has);
    assert(text.len == 1 && text.ptr[0] == 'Z');
    yv_string_drop(&text);
    close(w);
    start = calls;
    received(0, 65536, NULL, 0);
    received(0, 1, NULL, 0);
    assert(calls == start + 1);
    assert(fcntl(0, F_GETFD) >= 0);
    printf("stdin: EINTR retried; paused/open pipe returned short split UTF-8 and raw 0xff; legacy interop and sticky EOF passed\n");

    char path[] = "/tmp/yavo-d14-read-probe-XXXXXX";
    int fd = mkstemp(path);
    assert(fd >= 0);
    static char input[65539];
    for (size_t i = 0; i < sizeof input; ++i) input[i] = (char)(i & 255);
    assert(write(fd, input, sizeof input) == (ssize_t)sizeof input);
    assert(close(fd) == 0);
    assert(!close(0));
    int64_t token;
    assert(yv_input_open((yv_str){path, strlen(path)}, &token, &code, 1, 1) == 0);
    assert(token > 0 && unlink(path) == 0);
    assert(fcntl(0, F_GETFD) < 0 && errno == EBADF); /* no stdin hijack */
    limits(token);
    inject = EIO;
    rejected(token, 4, 2, EIO);
    inject = EINTR;
    start = calls;
    received(token, 65536, input, 65536);
    assert(calls == start + 2 && last_request == 65536);
    received(token, 1, input + 65536, 1);
    assert(last_request == 1);
    received(token, 65536, input + 65537, 2);
    assert(calls == start + 4); /* short result, no EOF probe */
    received(token, 65536, NULL, 0);
    received(token, 1, NULL, 0);
    assert(yv_input_close(token, &code, 1, 1) == 0);
    start = calls;
    rejected(token, 65536, 2, EBADF);
    rejected(-1, 1, 2, EBADF);
    rejected(INT64_MAX, 1, 2, EBADF);
    assert(start == calls && yv_live_blocks == 0);
    printf("file: limits, closed stdin stays closed, unlink after open, EINTR/EIO, exact/short/EOF, stale/token errors; 0 live blocks; read calls = %d\n", calls);
    return yv_rt_exit();
}
