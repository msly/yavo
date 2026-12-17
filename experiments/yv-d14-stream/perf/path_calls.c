/* Linux/glibc, test only. Count public libc calls in the single-threaded CLI,
 * not hidden libc/loader activity. Never loaded during timing or proc counts. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int input = -1, overlaps, opens, closes, stats, seeks;
static long reads, preads, eof, short_reads, bytes, max_request, writes, written;
static int watched(int fd) { return fd >= 0 && (fd == 0 || fd == input); }
static int opened(const char *path, int fd) {
    if (fd >= 0 && strcmp(path, "input.csv") == 0) {
        if (input != -1) overlaps++;
        input = fd;
        opens++;
    }
    return fd;
}
/* Resolve all functions via the normal libc implementation and forward flags. */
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
    REAL(fn); if (watched(fd)) stats++; return real(fd, p); \
}
#define SEEK(fn, type) type fn(int fd, type offset, int whence) { \
    REAL(fn); if (watched(fd)) seeks++; return real(fd, offset, whence); \
}
#define PREAD(fn, type) ssize_t fn(int fd, void *p, size_t n, type offset) { \
    REAL(fn); if (watched(fd)) preads++; return real(fd, p, n, offset); \
}

OPEN(open)
OPEN(open64)
OPENAT(openat)
OPENAT(openat64)
STAT(fstat, stat)
STAT(fstat64, stat64)
SEEK(lseek, off_t)
SEEK(lseek64, off64_t)
PREAD(pread, off_t)
PREAD(pread64, off64_t)
int close(int fd) {
    REAL(close);
    int result = real(fd);
    if (watched(fd) && result == 0) {
        closes++;
        if (fd == input) input = -1;
    }
    return result;
}
ssize_t read(int fd, void *p, size_t n) {
    REAL(read);
    ssize_t got = real(fd, p, n);
    if (watched(fd)) {
        reads++;
        if ((long)n > max_request) max_request = (long)n;
        if (got > 0) {
            bytes += got;
            if ((size_t)got < n) short_reads++;
        } else if (got == 0) eof++;
    }
    return got;
}
ssize_t write(int fd, const void *p, size_t n) {
    REAL(write);
    ssize_t got = real(fd, p, n);
    if (fd == 1) { writes++; if (got > 0) written += got; }
    return got;
}
__attribute__((destructor)) static void report(void) {
    const char *side = getenv("YV_D14_SIDE_FD");
    if (!side) return;
    dprintf(atoi(side),
        "{\"open\":%d,\"fstat\":%d,\"lseek\":%d,\"read\":%ld,\"pread\":%ld,"
        "\"eof\":%ld,\"short_reads\":%ld,\"read_bytes\":%ld,\"max_request\":%ld,"
        "\"close\":%d,\"overlaps\":%d,\"outstanding\":%d,\"write\":%ld,\"write_bytes\":%ld}\n",
        opens, stats, seeks, reads, preads, eof, short_reads, bytes, max_request,
        closes, overlaps, input != -1, writes, written);
}
