/* Linux-only input lifetime regression, no external files:
 * gcc -std=c17 -Wall -Wno-unused-function -Wno-unused-variable -O1 -g \
 *   -Icompiler/runtime -pthread -fsanitize=address,undefined -no-pie \
 *   -Wl,--wrap=close input-owner-probe.c -lm -o input-owner-probe
 * timeout 15s ./input-owner-probe */
#define YV_ALLOC_CHECK
#include "yavo_rt.h"
#include <assert.h>

static int fail_fd = -1, replacement = -1;
int __real_close(int fd);
int __wrap_close(int fd) {
    if (fd != fail_fd) return __real_close(fd);
    fail_fd = -1;
    assert(__real_close(fd) == 0);
    replacement = open("/dev/null", O_RDONLY | O_CLOEXEC);
    assert(replacement == fd);
    errno = EINTR;
    return -1;
}

static int64_t opened(yv_str path) {
    int64_t token = 0, code = 0;
    assert(yv_input_open(path, &token, &code, 0, 0) == 0 && token > 0);
    return token;
}

static void rejected(yv_str path, int status) {
    int64_t token = 0, code = 0, old_code = 0;
    yv_string s = {0};
    assert(yv_input_open(path, &token, &code, 0, 0) == status);
    assert(yv_fs_read_text_chunk(path, 0, 4, &s, &old_code, 0, 0) == status);
    assert(token == 0 && code == old_code && s.ptr == NULL);
}

static void *closer(void *p) {
    int64_t code = 0;
    assert(yv_input_close(*(int64_t *)p, &code, 0, 0) == 0);
    return NULL;
}

int main(void) {
    char dir[] = "/tmp/yavo-owner-XXXXXX";
    assert(mkdtemp(dir) && chdir(dir) == 0);
    const yv_str path = {"data", 4};
    int fd = open("data", O_CREAT | O_EXCL | O_WRONLY, 0600);
    assert(fd >= 0 && write(fd, "abcde\xf0\x9f\x98\x80\xff", 10) == 10 && close(fd) == 0);
    assert(symlink("data", "link") == 0 && mkfifo("pipe", 0600) == 0);
    rejected((yv_str){"link", 4}, 2);
    rejected((yv_str){"pipe", 4}, 2);
    rejected((yv_str){".", 1}, 2);
    rejected((yv_str){"missing", 7}, 2);
    rejected((yv_str){"data\0x", 6}, 3);

    int64_t code = 0;
    yv_string s = {0};
    assert(yv_fs_read_text_chunk(path, 2, 4, &s, &code, 0, 0) == 0
           && s.len == 3 && !memcmp(s.ptr, "cde", 3));
    yv_string_drop(&s);
    assert(yv_fs_read_text_chunk(path, 5, 4, &s, &code, 0, 0) == 0 && s.len == 4);
    yv_string_drop(&s);
    assert(yv_fs_read_text_chunk(path, 9, 4, &s, &code, 0, 0) == 1 && code == 9);
    assert(yv_fs_read_text_chunk(path, 10, 4, &s, &code, 0, 0) == 0 && s.len == 0);
    yv_string_drop(&s);
    assert(yv_fs_read_text_chunk(path, -1, 4, &s, &code, 0, 0) == 5);
    assert(yv_fs_read_text_chunk(path, 0, 3, &s, &code, 0, 0) == 5);
    puts("legacy seek/short scalar/UTF8 offset/EOF/limits OK; identical rejection: link, FIFO, directory, missing, NUL");

    int64_t tokens[YV_INPUT_CAP], extra = 0;
    for (int i = 0; i < YV_INPUT_CAP; ++i) tokens[i] = opened(path);
    assert(yv_input_open(path, &extra, &code, 0, 0) == 2 && code == EMFILE && extra == 0);
    for (int i = 0; i < YV_INPUT_CAP; ++i)
        assert(yv_input_close(tokens[i], &code, 0, 0) == 0);
    int64_t t = opened(path);
    assert(t != tokens[0] && t % YV_INPUT_CAP == tokens[0] % YV_INPUT_CAP);
    assert(yv_input_close(tokens[0], &code, 0, 0) == 2 && code == EBADF);
    assert(yv_input_close(INT64_MIN, &code, 0, 0) == 2 && code == EBADF);
    assert(yv_input_close(INT64_MAX, &code, 0, 0) == 2 && code == EBADF);
    assert(yv_input_close(0, &code, 0, 0) == 0);
    assert(yv_input_acquire(t, &fd));
    assert(fd > 2 && (fcntl(fd, F_GETFD) & FD_CLOEXEC) != 0);
    puts("256 slots, full registry rejection, generation reuse, forged/duplicate token, CLOEXEC OK");

    pthread_t id;
    assert(!pthread_create(&id, NULL, closer, &t));
    for (;;) {
        yv_lock_acq(&yv_input_lock);
        bool invalidated = yv_inputs[t % YV_INPUT_CAP].token == -t;
        yv_lock_rel(&yv_input_lock);
        if (invalidated) break;
        sched_yield();
    }
    int unused;
    assert(!yv_input_acquire(t, &unused));
    assert(yv_input_close(t, &code, 0, 0) == 2 && code == EBADF);
    char c;
    assert(read(fd, &c, 1) == 1 && c == 'a');
    yv_input_release(t);
    assert(!pthread_join(id, NULL));
    assert(fcntl(fd, F_GETFD) < 0 && errno == EBADF);
    puts("close racing active pin: token invalidated first, held descriptor readable, then closed once");

    t = opened(path);
    assert(yv_input_acquire(t, &fail_fd));
    yv_input_release(t);
    assert(yv_input_close(t, &code, 0, 0) == 2 && code == EINTR);
    assert(yv_input_close(t, &code, 0, 0) == 2 && code == EBADF);
    assert(replacement >= 3 && fcntl(replacement, F_GETFD) >= 0);
    assert(!close(replacement));
    assert(!unlink("link") && !unlink("pipe") && !unlink("data"));
    assert(!chdir("/") && !rmdir(dir));
    assert(yv_live_blocks == 0);
    puts("injected close EINTR never retried, reused descriptor survived, 0 live allocations");
    return yv_rt_exit();
}
