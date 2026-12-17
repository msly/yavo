// Linux-only wrapper for failures.yv; never linked into application code.
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>

ssize_t __real_read(int fd, void *ptr, size_t len);
int __real_close(int fd);
static int reuse = -1, reads_failed, closed_a, closed_b;

static int matches(int fd, const char *name) {
    struct stat actual, expected;
    assert(fstat(fd, &actual) == 0);
    assert(stat(name, &expected) == 0);
    return actual.st_dev == expected.st_dev && actual.st_ino == expected.st_ino;
}

static void release_guard(void) {
    if (reuse == -1) return;
    assert(matches(reuse, "/dev/null"));
    assert(__real_close(reuse) == 0);
    reuse = -1;
}

ssize_t __wrap_read(int fd, void *ptr, size_t len) {
    if (fd > 2 && matches(fd, "a.txt")) {
        release_guard();
        off_t at = lseek(fd, 0, SEEK_CUR);
        // For readBlock, leave a short prefix in the same call before EIO.
        if (at == 4 && getenv("TEST_INPUT_BLOCK")) {
            assert(len == 3);
            return __real_read(fd, ptr, 2);
        }
        if (at == (getenv("TEST_INPUT_BLOCK") ? 6 : 4)) {
            ++reads_failed;
            errno = EIO;
            return -1;
        }
    }
    return __real_read(fd, ptr, len);
}

int __wrap_close(int fd) {
    assert(fd != reuse);
    if (fd > 2 && matches(fd, "a.txt")) ++closed_a;
    if (fd > 2 && matches(fd, "b.txt")) {
        ++closed_b;
        assert(reuse == -1 && __real_close(fd) == 0);
        reuse = open("/dev/null", O_RDONLY | O_CLOEXEC);
        assert(reuse == fd);
        errno = EINTR;
        return -1;
    }
    return __real_close(fd);
}

__attribute__((destructor)) static void verify_counts(void) {
    release_guard();
    assert(reads_failed == 300 && closed_a == 300 && closed_b == 300);
}
