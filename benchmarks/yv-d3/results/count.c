/* Dynamic API counters for our own yv-search reproduction; not a syscall or CPU timer. */
#define _GNU_SOURCE
#include <stdarg.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <stdio.h>
#include <dlfcn.h>
#include <dirent.h>
#include <fcntl.h>
#include <pthread.h>
#include <sys/stat.h>
#include <unistd.h>

enum metric { OPEN, FSTAT, LSTAT, SEEK, READ, READ_EOF, READ_BYTES, CLOSE,
    FDOPENDIR, READDIR, CLOSEDIR, WRITE, LOCK, UNLOCK, MUTEX_INIT, COND_INIT, COND_WAIT,
    BROADCAST, CREATE, JOIN, N };
static const char *labels[N] = { "open", "fstat", "lstat", "lseek", "read", "read_eof",
    "read_bytes", "close", "fdopendir", "readdir", "closedir", "write", "mutex_lock",
    "mutex_unlock", "mutex_init", "cond_init", "cond_wait", "cond_broadcast",
    "thread_create", "thread_join" };
struct slot { _Alignas(64) unsigned long count[N]; };
static struct slot slots[32];
static _Atomic unsigned next_slot = 1;
static _Thread_local struct slot *local;
static int fd = -1;

#define FUNCTIONS(X) \
    X(int, fstat, (int fd, struct stat *s), (fd, s), FSTAT) \
    X(int, lstat, (const char *p, struct stat *s), (p, s), LSTAT) \
    X(off_t, lseek, (int fd, off_t n, int w), (fd, n, w), SEEK) \
    X(int, close, (int fd), (fd), CLOSE) \
    X(DIR *, fdopendir, (int fd), (fd), FDOPENDIR) \
    X(struct dirent *, readdir, (DIR *d), (d), READDIR) \
    X(int, closedir, (DIR *d), (d), CLOSEDIR) \
    X(ssize_t, write, (int fd, const void *p, size_t n), (fd, p, n), WRITE) \
    X(int, pthread_mutex_lock, (pthread_mutex_t *m), (m), LOCK) \
    X(int, pthread_mutex_unlock, (pthread_mutex_t *m), (m), UNLOCK) \
    X(int, pthread_mutex_init, (pthread_mutex_t *m, const pthread_mutexattr_t *a), (m, a), MUTEX_INIT) \
    X(int, pthread_cond_init, (pthread_cond_t *c, const pthread_condattr_t *a), (c, a), COND_INIT) \
    X(int, pthread_cond_wait, (pthread_cond_t *c, pthread_mutex_t *m), (c, m), COND_WAIT) \
    X(int, pthread_cond_broadcast, (pthread_cond_t *c), (c), BROADCAST) \
    X(int, pthread_create, (pthread_t *t, const pthread_attr_t *a, void *(*f)(void *), void *p), (t, a, f, p), CREATE) \
    X(int, pthread_join, (pthread_t t, void **p), (t, p), JOIN)
#define DECLARE(t, f, args, pass, metric) static t (*real_##f) args;
FUNCTIONS(DECLARE)
static int (*real_open)(const char *, int, ...);
static ssize_t (*real_read)(int, void *, size_t);

static void *resolve(const char *symbol) {
    void *p = dlsym(RTLD_NEXT, symbol);
    if (!p) _exit(120);
    return p;
}

__attribute__((constructor)) static void setup(void) {
#define RESOLVE(t, f, args, pass, metric) real_##f = resolve(#f);
    FUNCTIONS(RESOLVE)
    real_open = resolve("open");
    real_read = resolve("read");
    local = &slots[0];
    const char *tag = getenv("YV_PROFILE_FD");
    if (tag) fd = atoi(tag);
}

static inline void bump(unsigned key, unsigned long amount) {
    if (!local) {
        unsigned n = atomic_fetch_add_explicit(&next_slot, 1, memory_order_relaxed);
        if (n >= sizeof(slots)/sizeof(*slots)) _exit(121);
        local = &slots[n];
    }
    local->count[key] += amount;
}

#define WRAP(ret, func, args, pass, key) \
    ret func args { bump(key, 1); return real_##func pass; }
FUNCTIONS(WRAP)

int open(const char *path, int flags, ...) {
    bump(OPEN, 1);
    if ((flags & O_CREAT) || (flags & O_TMPFILE) == O_TMPFILE) {
        va_list ap;
        va_start(ap, flags);
        mode_t m = va_arg(ap, mode_t);
        va_end(ap);
        return real_open(path, flags, m);
    }
    return real_open(path, flags);
}

ssize_t read(int fd, void *buf, size_t n) {
    bump(READ, 1);
    ssize_t got = real_read(fd, buf, n);
    if (got == 0) bump(READ_EOF, 1);
    if (got > 0) bump(READ_BYTES, (unsigned long)got);
    return got;
}

/* All workers have joined by normal process exit. No extra writes on stdout/stderr. */
__attribute__((destructor)) static void report(void) {
    if (fd < 3) return;
    unsigned end = atomic_load_explicit(&next_slot, memory_order_relaxed);
    for (unsigned i = 0; i < end; ++i)
        for (unsigned k = 0; k < N; ++k)
            dprintf(fd, "%u\t%s\t%lu\n", i, labels[k], slots[i].count[k]);
}
