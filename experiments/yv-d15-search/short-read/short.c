/* Linux test-only link wrapper. One regular input file, one active reader.
 * A separate witness fd keeps stdout and stderr available to the oracle. */
#include <errno.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <unistd.h>

ssize_t __real_read(int, void *, size_t);

static void witness(char action) {
    if (write(atoi(getenv("YV_WITNESS")), &action, 1) != 1) abort();
}

ssize_t __wrap_read(int fd, void *buf, size_t n) {
    static long calls;
    struct stat file, actual;
    if (fd > 2 && stat("input", &file) == 0 && fstat(fd, &actual) == 0 &&
        file.st_dev == actual.st_dev && file.st_ino == actual.st_ino) {
        const long at = atol(getenv("YV_SHORT_AT"));
        const char fault = *getenv("YV_NEXT");
        if (++calls == at) {
            if (n <= 4) abort();
            witness('S');
            n = 4;
        } else if (calls == at + 1 && fault) {
            witness(fault);
            errno = fault == 'E' ? EIO : EINTR;
            return -1;
        }
    }
    return __real_read(fd, buf, n);
}
