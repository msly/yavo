/* White-box Linux audit. Only this translation unit wraps runtime calls.
 * Track raw libc allocation balance in addition to YV_ALLOC_CHECK, and
 * simulate a failing post-launch read after a partial successful capture. */
#define _DEFAULT_SOURCE 1
#define _XOPEN_SOURCE 700
#include <assert.h>
#include <dirent.h>
#include <errno.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <sys/prctl.h>
#include <unistd.h>

static atomic_long live, allocations, captures;
static _Thread_local int break_read;
static void *track(void *ptr) {
    if (ptr) { live++; allocations++; }
    return ptr;
}
static void *resize(void *ptr, size_t n) {
    assert(n != 0);
    if (!ptr) return track(malloc(n));
    return realloc(ptr, n);
}
static void release(void *ptr) {
    if (ptr) live--;
    free(ptr);
}
static ssize_t watched_read(int fd, void *data, size_t n) {
    if (break_read == 2) { errno = EIO; return -1; }
    ssize_t got = read(fd, data, n);
    if (break_read && got > 0) break_read = 2;
    return got;
}
#define malloc(n) track(malloc(n))
#define calloc(n,s) track(calloc(n,s))
#define free release
#define realloc resize
#define read watched_read
#include "../../compiler/runtime/yavo_rt.h"
#undef read
#undef malloc
#undef calloc
#undef free
#undef realloc

static yv_str program;
static yv_str str(const char *s) { return (yv_str){s, strlen(s)}; }
static yv_string string(char *s) { return (yv_string){s, (int64_t)strlen(s), 0}; }

typedef struct {
    yv_vec out, err;
    bool out_cut, err_cut, timed;
    int64_t exit_code, signal, elapsed, os;
} result;

static int run(result *r, char *mode, int64_t deadline, int64_t cap) {
    yv_string args[] = {string(mode), string("literal ;|$ & \"\\")};
    yv_string env[] = {string("YV_CASE=raw")};
    if (!strcmp(mode, "nul")) args[0] = (yv_string){"a\0b", 3, 0};
    if (!strcmp(mode, "bad-env")) env[0] = string("=bad");
    yv_str exe = !strcmp(mode, "missing") ? str("./no-such-yavo-child") : program;
    captures++;
    int status = yv_process_run_capture(exe, (yv_vec){args,2,2}, (yv_vec){env,1,1},
        deadline, cap, &r->out, &r->err, &r->out_cut, &r->err_cut, &r->exit_code,
        &r->signal, &r->timed, &r->elapsed, &r->os, 1, 1);
    if (status) {
        assert(!r->out.len && !r->err.len && !r->out_cut && !r->err_cut);
    }
    return status;
}

static void drop(result *r) { yv_vec_free(&r->out); yv_vec_free(&r->err); }

static void check_data(result *r, int64_t n) {
    assert(r->out.len == n && r->err.len == n);
    for (int64_t i = 0; i < n; i++) {
        assert(((unsigned char *)r->out.ptr)[i] == (unsigned char)(i + 1));
        assert(((unsigned char *)r->err.ptr)[i] == (unsigned char)(i + 2));
    }
}

static int descriptors(void) {
    DIR *dir = opendir("/proc/self/fd");
    assert(dir);
    int total = 0;
    while (readdir(dir)) total++;
    assert(!closedir(dir));
    return total - 3; /* subtract '.', '..' and the directory itself */
}

static void clean(int initial) {
    int status;
    assert(waitpid(-1, &status, WNOHANG) == -1 && errno == ECHILD);
    assert(descriptors() == initial);
    assert(live == 0 && yv_live_blocks == 0);
}

static void tree(char *mode, bool timeout) {
    result r = {0};
    assert(run(&r, mode, timeout ? 250 : 4000, 128) == 0);
    assert(r.timed == timeout && r.exit_code == (timeout ? -1 : 0) && !r.signal);
    assert(r.out.len > 1 && r.out.len < 128 && !r.out_cut && !r.err.len && !r.err_cut);
    char id[128] = {0};
    memcpy(id, r.out.ptr, (size_t)r.out.len);
    pid_t grandchild = (pid_t)strtol(id, NULL, 10);
    int status;
    assert(grandchild > 0 && waitpid(grandchild, &status, 0) == grandchild);
    assert(WIFSIGNALED(status) && WTERMSIG(status) == SIGKILL);
    drop(&r);
}

static void *worker(void *unused) {
    (void)unused;
    result r = {0};
    for (int i = 0; i < 12; i++) {
        assert(!run(&r, "boundary", 4000, 16384));
        assert(!r.out_cut && r.err_cut && !r.exit_code);
        check_data(&r, 16384);
        assert(!run(&r, "signal", 4000, 8));
        assert(!r.timed && r.signal == SIGTERM && r.exit_code == -1);
        assert(!r.out_cut && !r.err_cut && !r.out.len && !r.err.len);
        assert(run(&r, "missing", 4000, 1) == 2 && r.os == ENOENT);
    }
    drop(&r);
    return NULL;
}

int main(int argc, char **argv) {
    assert(argc == 2 && prctl(PR_SET_CHILD_SUBREAPER, 1) == 0);
    program = str(argv[1]);
    int initial = descriptors();
    result r = {0};
    assert(!run(&r, "flood", 8000, 12345));
    check_data(&r, 12345);
    assert(r.out.cap == 12345 && r.err.cap == 12345);
    assert(r.out_cut && r.err_cut && !r.timed && r.exit_code == 23 && !r.signal);
    assert(run(&r, "boundary", 0, 1) == 3); /* prior nonempty output and both flags cleared */
    assert(!run(&r, "boundary", 4000, 0));
    assert(!r.out.len && !r.err.len && r.out_cut && r.err_cut);
    assert(!run(&r, "boundary", 4000, 41));
    assert(r.out.len == 41 && r.err.len == 41 && r.out_cut && r.err_cut);
    assert(run(&r, "missing", 4000, 123) == 2 && r.os == ENOENT);
    assert(run(&r, "nul", 4000, 1) == 3 && run(&r, "bad-env", 4000, 1) == 3);
    assert(run(&r, "boundary", INT64_MAX, 1) == 3);
    assert(run(&r, "boundary", 1, -1) == 3 && run(&r, "boundary", 1, 8388609) == 3);
    assert(!run(&r, "boundary", INT32_MAX, 8388608));
    assert(!r.out_cut && !r.err_cut && r.out.len == 16384 && r.err.len == 16385);
    for (int i = 0; i < 2; i++) {
        assert(!run(&r, i ? "busy" : "closed", 100, 11));
        assert(r.timed && r.exit_code == -1 && !r.signal && r.elapsed >= 100 && r.elapsed < 3000);
        assert(r.out_cut == (bool)i && r.err_cut == (bool)i);
        check_data(&r, i ? 11 : 0);
    }
    break_read = 1;
    assert(run(&r, "busy", 4000, 11) == 2 && r.os == -EIO && break_read == 2);
    break_read = 0;
    drop(&r);
    clean(initial);
    tree("tree", false);
    tree("timeout", true);
    clean(initial);
    /* Even closed standard descriptors cannot steal the launch or capture pipes. */
    int saved[3];
    for (int i = 0; i < 3; i++) { saved[i] = fcntl(i, F_DUPFD_CLOEXEC, 3); assert(saved[i] >= 3); close(i); }
    assert(!run(&r, "boundary", 4000, 100));
    for (int i = 0; i < 3; i++) { assert(dup2(saved[i], i) == i); close(saved[i]); }
    check_data(&r, 100);
    drop(&r);
    clean(initial);
    pthread_t threads[4];
    for (int i = 0; i < 4; i++) assert(!pthread_create(&threads[i], NULL, worker, NULL));
    for (int i = 0; i < 4; i++) assert(!pthread_join(threads[i], NULL));
    clean(initial);
    printf("captures=%ld workers=4 groups=2 fd=%d->%d wait=ECHILD allocs=%ld live=%ld yv=%lld\n",
        (long)captures, initial, descriptors(), (long)allocations, (long)live, (long long)yv_live_blocks);
}
