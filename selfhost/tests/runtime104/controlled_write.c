
#define _DEFAULT_SOURCE 1
#define _XOPEN_SOURCE 700
#if defined(__APPLE__) && !defined(_DARWIN_C_SOURCE)
#define _DARWIN_C_SOURCE 1
#endif
#include <unistd.h>
#include <errno.h>
#include <stdlib.h>
static int mode = 1;
static int calls = 0;
static ssize_t controlled_write(int fd, const void *buf, size_t n) {
    if (fd == 1) {
        if (mode == 2) return 0;
        if (calls++ == 0) { errno = EINTR; return -1; }
        if (n > 1) n = 1;
    }
    return write(fd, buf, n);
}
#define write controlled_write
#include "yavo_rt.h"
#undef write
int main(int argc, char **argv) {
    mode = argc > 1 ? atoi(argv[1]) : 1;
    yv_rt_init("runtime_io_probe.yv");
    yv_write(1, "ok\n", 3);
    return yv_rt_exit();
}
