/* Linux/glibc test only, adapted from experiments/yv-d14-stream/perf.
 * Observe only the named search inputs, not directory handles or loader I/O.
 * Interpose in a separate untimed child, never in the actual benchmark. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static unsigned char tracked[65536];
static int by_path[4096], active, peak, opens, closes, stats, seeks, reads, eof;
static long bytes, written;

static int identify(const char *p) {
    if (!strcmp(p, "large.log")) return 0;
    unsigned i, j;
    int end = 0;
    if (sscanf(p, "tree/%3u/%2u.log%n", &i, &j, &end) == 2 &&
        end && !p[end] && i < 128 && j < 32) return 32 * i + j;
    if (sscanf(p, "burst/%3u%n", &i, &end) == 1 &&
        end && !p[end] && i < 67) return i;
    return -1;
}

#define LOCK() do { if (pthread_mutex_lock(&lock)) _exit(122); } while (0)
#define UNLOCK() do { if (pthread_mutex_unlock(&lock)) _exit(123); } while (0)
static int watched(int fd) { return (unsigned)fd < sizeof tracked && tracked[fd]; }
static int opened(const char *path, int fd) {
    if (fd < 0) return fd;
    int saved = errno, id = identify(path);
    if (id != -1) {
        LOCK();
        if ((unsigned)fd >= sizeof tracked || tracked[fd]) _exit(124);
        tracked[fd] = 1;
        by_path[id]++;
        opens++;
        if (++active > peak) peak = active;
        UNLOCK();
    }
    errno = saved;
    return fd;
}
#define REAL(fn) \
    int saved = errno; \
    __typeof__(&fn) real = (__typeof__(&fn))dlsym(RTLD_NEXT, #fn); \
    if (!real) _exit(121); \
    errno = saved
#define MODE() \
    mode_t mode = 0; \
    if ((flags & O_CREAT) || (flags & O_TMPFILE) == O_TMPFILE) { \
        va_list ap; va_start(ap, flags); mode = va_arg(ap, mode_t); va_end(ap); \
    }
#define OPEN(fn) int fn(const char *path, int flags, ...) { \
    REAL(fn); MODE(); return opened(path, real(path, flags, mode)); \
}
#define OPENAT(fn) int fn(int dir, const char *path, int flags, ...) { \
    REAL(fn); MODE(); return opened(path, real(dir, path, flags, mode)); \
}
#define STAT(fn, type) int fn(int fd, struct type *p) { \
    REAL(fn); LOCK(); if (watched(fd)) stats++; UNLOCK(); return real(fd, p); \
}
#define SEEK(fn, type) type fn(int fd, type offset, int whence) { \
    REAL(fn); LOCK(); if (watched(fd)) seeks++; UNLOCK(); return real(fd, offset, whence); \
}
OPEN(open)
OPEN(open64)
OPENAT(openat)
OPENAT(openat64)
STAT(fstat, stat)
STAT(fstat64, stat64)
SEEK(lseek, off_t)
SEEK(lseek64, off64_t)

int close(int fd) {
    REAL(close);
    /* A racing open can get the same numeric fd before this call returns.
     * Keep it out of the tracking table until the old owner is removed. */
    LOCK();
    int result = real(fd);
    saved = errno;
    if (watched(fd) && !result) {
        tracked[fd] = 0;
        closes++;
        active--;
    }
    UNLOCK();
    errno = saved;
    return result;
}
ssize_t read(int fd, void *p, size_t n) {
    REAL(read);
    ssize_t got = real(fd, p, n);
    saved = errno;
    LOCK();
    if (watched(fd)) {
        reads++;
        if (got > 0) bytes += got;
        else if (got == 0) eof++;
    }
    UNLOCK();
    errno = saved;
    return got;
}
ssize_t write(int fd, const void *p, size_t n) {
    REAL(write);
    ssize_t got = real(fd, p, n);
    if (fd == 1 && got > 0) { LOCK(); written += got; UNLOCK(); }
    return got;
}
__attribute__((destructor)) static void report(void) {
    const char *side = getenv("YV_D15_SIDE_FD");
    if (!side) return;
    int unique = 0, max = 0;
    for (unsigned i = 0; i < sizeof by_path / sizeof *by_path; ++i) {
        if (by_path[i]) unique++;
        if (by_path[i] > max) max = by_path[i];
    }
    dprintf(atoi(side),
        "{\"open\":%d,\"fstat\":%d,\"lseek\":%d,\"read\":%d,\"close\":%d,"
        "\"unique\":%d,\"max_opens_per_file\":%d,\"peak_active\":%d,"
        "\"outstanding\":%d,\"eof\":%d,\"read_bytes\":%ld,\"write_bytes\":%ld}\n",
        opens, stats, seeks, reads, closes, unique, max, peak, active, eof, bytes, written);
}
